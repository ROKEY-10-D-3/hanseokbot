"""print_ink.py — 사진을 가는 획과 점으로 쌓아 인쇄물처럼 재현 (12/17 시안, 로봇 제약은 고려하지 않음)

  python3 print_ink.py 사진.jpg --out 폴더 [--crop x0,y0,x1,y1] [--mask 마스크.png] [--wmin 0.12]

윤곽선만 따는 xdog_* 와 달리 명암을 그대로 옮긴다:
  1) 사람만 남기고 진하기 지도(0~1)를 만든다. 머리카락은 어두운 쪽을 펴서 윤기를, 눈은 작은 대비를 살린다.
  2) 구조 텐서로 결 방향을 구하고, 먹이 가장 모자란 곳부터 결을 따라 획을 긋는다 (print_ink.c).
     굵기는 그 자리에서 모자란 먹의 양. 그은 만큼 빼고 반복하므로 같은 곳을 겹쳐 긋지 않는다.
  3) 살의 옅은 음영은 점으로 찍는다 (선으로 하면 주름처럼 보임).
모양을 정해서 그려 넣는 곳은 없다. 특징점은 눈 위치와 자를 범위를 찾는 데만 쓴다.
결과: print.png(16 px/mm), compare.png, strokes.json ([[[x, y, 폭], ...], ...] mm, 왼쪽 위 원점, 그리는 순서)
"""
from __future__ import annotations

import argparse
import ctypes as C
import json
import subprocess
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
R = 16                      # 계산 해상도 [px/mm]
MM_W, MM_H = 98.0, 160.0    # 그림 크기 (A5 세로, 여백 25 mm)
DOT = 0.15                  # 점 지름 [mm]


def blur(a, s):
    return cv2.GaussianBlur(a, (0, 0), s)


def ss(x, a, b):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def engine():
    so = HERE / '__pycache__' / 'print_ink.so'
    c = HERE / 'print_ink.c'
    if not so.exists() or so.stat().st_mtime < c.stat().st_mtime:
        so.parent.mkdir(exist_ok=True)
        subprocess.run(['gcc', '-O3', '-march=native', '-ffast-math', '-shared', '-fPIC', str(c), '-o', str(so), '-lm'], check=True)
    lib = C.CDLL(str(so))
    fp = C.POINTER(C.c_float)
    lib.run.argtypes = [C.c_int, C.c_int] + [fp] * 5 + [C.c_void_p] + [C.c_float] * 4 + [C.c_int, C.c_int, fp, C.c_void_p, C.c_int, C.c_float]
    return lib


def models(bgr):
    """→ 얼굴 특징점(px), 부위 확률 6장 (0 배경 1 머리 2 몸 3 얼굴 4 옷 5 기타)"""
    import mediapipe as mp
    from mediapipe.tasks.python import vision
    from mediapipe.tasks.python.core.base_options import BaseOptions
    h, w = bgr.shape[:2]
    im = mp.Image(mp.ImageFormat.SRGB, cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB).copy())
    base = lambda n: BaseOptions(model_asset_path=str(HERE / 'models' / n))
    with vision.FaceLandmarker.create_from_options(vision.FaceLandmarkerOptions(
            base_options=base('face_landmarker.task'), min_face_detection_confidence=.3)) as f:
        r = f.detect(im).face_landmarks
    if not r:
        raise SystemExit('얼굴을 찾지 못함')
    with vision.ImageSegmenter.create_from_options(vision.ImageSegmenterOptions(
            base_options=base('selfie_multiclass_256x256.tflite'), output_confidence_masks=True)) as s:
        parts = np.stack([cv2.resize(m.numpy_view().squeeze().copy(), (w, h)) for m in s.segment(im).confidence_masks])
    return np.array([(q.x * w, q.y * h) for q in r[0]], np.float32), parts


def person(bgr, parts, lm):
    """사람 마스크(0~1): 부위 모델을 씨앗으로 GrabCut, 얼굴이 든 덩어리만"""
    h, w = bgr.shape[:2]
    k = 700 / max(h, w)
    s = (int(w * k), int(h * k))
    im, fg = cv2.resize(bgr, s, interpolation=cv2.INTER_AREA), cv2.resize(1 - parts[0], s)
    gc = np.where(fg > .5, cv2.GC_PR_FGD, cv2.GC_PR_BGD).astype(np.uint8)
    e = lambda a, n: cv2.morphologyEx(a.astype(np.uint8), cv2.MORPH_ERODE, np.ones((n, n), np.uint8), borderValue=1) > 0
    gc[e(fg > .6, 9)] = cv2.GC_FGD
    gc[e(fg < .4, 13) | (fg < .12)] = cv2.GC_BGD
    cv2.setRNGSeed(0)
    cv2.grabCut(im, gc, None, np.zeros((1, 65)), np.zeros((1, 65)), 3, cv2.GC_INIT_WITH_MASK)
    m = cv2.morphologyEx(((gc == 1) | (gc == 3)).astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    _, lb = cv2.connectedComponents(m)
    x, y = (lm.mean(0) * k).astype(int)
    m = (lb == lb[y, x]).astype(np.uint8)
    inv = cv2.connectedComponentsWithStats(1 - m)                   # 작은 구멍 메우기
    for i in range(1, inv[0]):
        if inv[2][i, 4] < 120:
            m[inv[1] == i] = 1
    return cv2.resize(m.astype(np.float32), (w, h), interpolation=cv2.INTER_CUBIC)


def tensor(a, scales, w=1.0, floor=.06):
    J3 = np.zeros(a.shape + (3,), np.float32)
    for s1, s2, wt in scales:
        b = blur(a, s1)
        gx, gy = (cv2.Sobel(b, cv2.CV_32F, i, 1 - i) * s1 * w for i in (1, 0))
        J = blur(np.dstack([gx * gx, gx * gy, gy * gy]), s2)
        n = J[..., 0] + J[..., 2]
        J3 += wt * J / (n + 1e-5 + floor * blur(n, 50))[..., None]
    return J3


def stipple(D):
    """진하기에 맞는 간격으로 점 뿌리기 (서로 너무 가깝지 않게)"""
    rng = np.random.default_rng(1)
    rad = np.sqrt(np.pi * (DOT * R / 2) ** 2 / np.maximum(D, .012)) * .86
    ys, xs = np.nonzero(D > .03)
    grid, cell, pts = {}, 12., []
    for i in rng.permutation(len(ys))[:900000]:
        y, x = int(ys[i]), int(xs[i])
        q = float(rad[y, x])
        a, b, n, q2 = int(y // cell), int(x // cell), int(q // cell) + 1, q * q
        if any((py - y) ** 2 + (px - x) ** 2 < q2 for u in range(a - n, a + n + 1) for v in range(b - n, b + n + 1)
               for py, px in grid.get((u, v), ())):
            continue
        grid.setdefault((a, b), []).append((y, x))
        pts.append((x, y))
    return pts


def tone(bgr, m, parts, lm):
    """→ 진하기 T, 머리·검은 옷 h, 살 skin"""
    H, W = m.shape
    yy, xx = np.mgrid[:H, :W].astype(np.float32)
    g = bgr @ np.float32([.12, .38, .50])
    sk = ss(blur(parts[2] + parts[3], 3), .4, .7)
    face = (parts[3] > .7) & m
    g = np.clip(g * (.94 / max(.5, np.percentile(g[face], 80))), 0, 1)      # 얼굴 밝기를 종이 흰색 쪽으로 맞춤
    loc = np.maximum(.9 * (blur(g, .5 * R) - g) + .5 * (blur(g, .15 * R) - g), -.10)
    T = np.clip((1 - g - .10) / .72, 0, 1) ** 1.05 + loc * 1.1
    dark = ss(blur(1 - bgr.max(2), 2), .5, .68) * (1 - sk)
    hp = ss(blur(parts[1], 4), .3, .7)
    h = np.maximum(dark, hp * (1 - sk) * ss(blur(1 - g, 2), .35, .55))
    gh = blur(g, 1.5)
    for sel in (hp, 1 - hp):                                                # 머리와 옷은 따로 펴기
        q = (h > .9) & m & (sel > .5)
        if q.sum() < 2000:
            continue
        lo, hi = np.percentile(gh[q], [8, 98.5])
        hi = max(hi, lo + (.10 if sel is hp else .30))                      # 검은 옷은 거의 먹으로 채움
        Th = 1 - .85 * np.clip((gh - lo) / (hi - lo), 0, 1) ** .85 + .45 * (blur(gh, .35 * R) - gh) / (hi - lo)
        a = h * sel
        T = T * (1 - a) + np.clip(Th, .02, 1) * a
    bl = bgr[..., 0]                                                        # 살은 흰 옷보다 파랑이 어두움 → 손·옷 경계
    T = T + (1 - h) * ss(g, .6, .8) * 1.5 * np.clip(blur(bl, .35 * R) - bl - .015, 0, .3)
    cloth = ss(blur(parts[4], 3), .4, .7) * (1 - h) * (1 - sk)               # 흰 옷 주름
    T = T + cloth * (3.2 * np.maximum(blur(g, 1.2 * R) - g - .004, 0) + 3.0 * np.maximum(blur(g, .3 * R) - g - .004, 0))
    skin = sk * (1 - h)
    T = T * (1 - skin) + T * (.55 + .45 * ss(T, .12, .45)) * skin
    eye = np.zeros((H, W), np.float32)
    for ids in ([33, 133, 159, 145], [362, 263, 386, 374]):
        c, r = lm[ids].mean(0), np.linalg.norm(lm[ids[0]] - lm[ids[1]])
        eye = np.maximum(eye, np.exp(-(((xx - c[0]) / (.85 * r)) ** 2 + ((yy - c[1]) / (.55 * r)) ** 2) ** 2))
    Te = np.clip(T + 1.0 * np.maximum(blur(g, .30 * R) - g, -.1) + .8 * (blur(g, .10 * R) - g), 0, 1)
    T = np.clip(T * (1 - eye) + Te * eye, 0, 1)
    T[T < .035] = 0
    # 흰 옷·흰 털은 흰 종이에서 사라지므로 사람 경계에 가는 선
    e = cv2.morphologyEx(m.astype(np.uint8), cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8)).astype(np.float32)
    e[:8] = e[-8:] = 0
    e[:, :8] = e[:, -8:] = 0
    e = np.clip(blur(e, 1.1) * 1.6, 0, 1)
    return np.maximum(T * m, e * .62 * (1 - ss(blur(T * m, 4), .35, .7))), h * m, skin, eye


def strokes(bgr, m, parts, lm, wmin):
    H, W = m.shape
    T, h, skin, eye = tone(bgr, m, parts, lm)
    zone = cv2.dilate(m.astype(np.uint8), np.ones((5, 5), np.uint8))
    zone[:4] = zone[-4:] = 0
    zone[:, :4] = zone[:, -4:] = 0
    T *= zone
    Tx = tensor(T, ((1.2, 3, 1.), (2.5, 9, .8), (5, 30, .5)))
    hw = blur(h, 4)[..., None]
    Tx = Tx * (1 - hw) + hw * tensor(blur(bgr.mean(2), 3), ((3, 12, 1.), (7, 45, .6), (10, 110, .25)), h, .15)
    Tx[..., 0] += .12 * hw[..., 0]                                          # 무늬가 없는 검은 곳은 세로로
    Tx = .75 * Tx + .25 * blur(Tx, 5)
    th = .5 * np.arctan2(2 * Tx[..., 1], Tx[..., 0] - Tx[..., 2]) + np.pi / 2
    w = wmin * R
    Ts = blur(T, 2.5)
    gm = np.hypot(*(cv2.Sobel(blur(T, 1.2), cv2.CV_32F, i, 1 - i) for i in (1, 0)))
    det = ss(blur(gm, 2), .08, .35)
    sg = np.clip(.40 * w / np.maximum(Ts, .02), 1.5, .62 * R) * (1 - det) + 1.5 * det
    sg = np.maximum(np.minimum(sg, blur(sg, 4)), 1.4)
    wm = (.30 + .45 * h * (1 - eye)) * R
    dw = skin * (1 - ss(Ts, .42, .62)) * (1 - ss(blur(gm, 2), .07, .20))
    dots = stipple(blur(T * dw, 3) * zone)
    f = lambda a: np.ascontiguousarray(a, np.float32)
    arrs = [f(a) for a in (blur(T, 1.0) * (1 - dw), sg, np.cos(th), np.sin(th), wm)]
    fp = C.POINTER(C.c_float)
    ms, mp_ = 60000, 6000000
    out, ln, z = np.zeros(3 * mp_, np.float32), np.zeros(ms, np.int32), np.ascontiguousarray(zone)
    n = engine().run(W, H, *(a.ctypes.data_as(fp) for a in arrs), z.ctypes.data, w, .62, 1.5, .45 * R, ms, mp_,
                     out.ctypes.data_as(fp), ln.ctypes.data, 60, 60 * R)
    p = out[:3 * ln[:n].sum()].reshape(-1, 3)
    sts = [thin(q) / R for q in np.split(p, np.cumsum(ln[:n])[:-1])]
    return sts, [np.array([[x / R, y / R, DOT], [x / R + .01, y / R, DOT]]) for x, y in dots], T


def lashes(src, k, m, lm, drawn):
    """속눈썹·눈썹 털: 눈 둘레를 원본에서 4배로 다시 보고, 둘레보다 어두운 가는 선만 골라 한 올씩 딴다.
    src: 자른 원본(uint8), k: 원본 → 계산 px 배율, drawn: 지금까지 그린 획 (이미 먹이 있는 곳은 뺌)"""
    import vectorize as V
    U, out = 3, []                                                          # 계산 px의 3배 = 48 px/mm
    for ids in ([33, 133, 159, 145, 70, 105, 107], [362, 263, 386, 374, 300, 334, 336]):
        c, r = lm[ids[:4]].mean(0), np.linalg.norm(lm[ids[0]] - lm[ids[1]])
        x0, x1 = int(c[0] - 1.0 * r), int(c[0] + 1.0 * r)
        y0, y1 = int(min(lm[ids[4:], 1].min() - .12 * r, c[1] - .6 * r)), int(c[1] + .5 * r)
        w, h = (x1 - x0) * U, (y1 - y0) * U
        M = np.float32([[U * k, 0, -x0 * U], [0, U * k, -y0 * U]])
        g = cv2.warpAffine(src, M, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE).astype(np.float32) / 255 @ np.float32([.12, .38, .50])
        g = blur(g, 1.6)
        hat = cv2.morphologyEx(g, cv2.MORPH_BLACKHAT, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15, 15)))
        hat = hat / np.maximum(blur(g, 12), .25)
        hi, lo = hat > .085, hat > .045
        _, lb = cv2.connectedComponents(lo.astype(np.uint8), connectivity=8)
        ridge = np.isin(lb, np.setdiff1d(np.unique(lb[hi]), [0]))
        ink = np.zeros((h, w), np.uint8)                                    # 이미 그은 먹
        for q in drawn:
            z = (q[:, :2] * R - [x0, y0]) * U
            if z[:, 0].max() < 0 or z[:, 1].max() < 0 or z[:, 0].min() > w or z[:, 1].min() > h:
                continue
            for a, b, wd in zip(z, z[1:], q[1:, 2]):
                cv2.line(ink, tuple(int(v) for v in a), tuple(int(v) for v in b), 1, max(1, int(wd * R * U)))
        for p in V.trace_skeleton(V.skeletonize(ridge)):
            p = np.array(p, float)
            if len(p) < 4:
                continue
            xi, yi = np.clip(p[:, 0].astype(int), 0, w - 1), np.clip(p[:, 1].astype(int), 0, h - 1)
            free = ink[yi, xi] == 0
            if free.sum() < 12:                                             # 0.25 mm보다 짧게 남는 것은 뺌
                continue
            i = np.flatnonzero(free)
            a, b = max(0, i[0] - 5), min(len(p), i[-1] + 6)                  # 뿌리는 눈꺼풀 선에 살짝 물림
            p, v = p[a:b], hat[yi, xi][a:b]
            L = np.hypot(*np.diff(p, axis=0).T).sum() / U / R
            if L < .28 or free[a:b].mean() < .55 or v.mean() < .06:
                continue
            n = max(4, int(L / .12))
            kk = np.ones(5) / 5
            e = np.pad(p, ((2, 2), (0, 0)), 'edge')
            p = np.c_[np.convolve(e[:, 0], kk, 'valid'), np.convolve(e[:, 1], kk, 'valid')]
            d = np.r_[0, np.cumsum(np.hypot(*np.diff(p, axis=0).T))]
            s = np.linspace(0, d[-1], n)
            p = np.c_[np.interp(s, d, p[:, 0]), np.interp(s, d, p[:, 1])]
            q = (p / U + [x0, y0]) / R
            near = [ink[max(0, int(y) - 8):int(y) + 9, max(0, int(x) - 8):int(x) + 9].any() for x, y in (p[0], p[-1])]
            if near[1] and not near[0]:
                q = q[::-1]                                                 # 뿌리 → 끝
            u = np.linspace(0, 1, n)
            wd = np.clip(.07 + .35 * v.mean(), .09, .15) * (1 - .5 * u ** 2)
            j, i2 = np.clip((q * R).astype(int), 0, np.array(m.shape[::-1]) - 1).T
            if m[i2, j].all():
                out.append(np.c_[q, wd])
    return out


def thin(q, tol=.35):
    """곧은 부분의 점을 줄임 (모양 차이 0.02 mm 안쪽)"""
    keep, i = [0], 0
    while i < len(q) - 1:
        j = min(i + 12, len(q) - 1)
        while j > i + 1:
            a, d = q[i, :2], q[j, :2] - q[i, :2]
            v = q[i:j + 1, :2] - a
            off = np.abs(v[:, 0] * d[1] - v[:, 1] * d[0]).max() / (np.hypot(*d) + 1e-6)
            if off < tol and np.abs(np.interp(np.arange(i, j + 1), [i, j], q[[i, j], 2]) - q[i:j + 1, 2]).max() < .3:
                break
            j -= 1
        keep.append(j)
        i = j
    return q[keep]


def route(sts, band_mm=8.0):
    """동선: 위에서 아래로 8 mm 띠씩, 띠 안에서는 가장 가까운 끝으로"""
    band = np.array([q[:, 1].mean() // band_mm for q in sts], int)
    out, cur = [], np.zeros(2)
    for b in np.unique(band):
        idx = np.flatnonzero(band == b)
        ends = np.array([[sts[i][0, :2], sts[i][-1, :2]] for i in idx])
        alive = np.ones(len(idx), bool)
        for _ in idx:
            d = np.hypot(ends[..., 0] - cur[0], ends[..., 1] - cur[1])
            d[~alive] = 1e9
            i, e = np.unravel_index(d.argmin(), d.shape)
            alive[i] = False
            out.append(sts[idx[i]][::-1] if e else sts[idx[i]])
            cur = out[-1][-1, :2]
    return out


def render(sts, w_mm, h_mm, K=32):
    """획을 실제 폭 그대로 그림 (붓 번짐·종이 결은 없음)"""
    im = np.full((int(h_mm * K), int(w_mm * K)), 255, np.uint8)
    for q in sts:
        z = np.rint(q[:, :2] * K * 16).astype(int)
        for a, b, w in zip(z, z[1:], (q[:-1, 2] + q[1:, 2]) / 2 * K):
            d = (b - a).astype(float)
            L = np.hypot(*d)
            if L >= 6:
                nn = np.array([-d[1], d[0]]) / L * w * 8
                cv2.fillConvexPoly(im, np.rint([a + nn, b + nn, b - nn, a - nn]).astype(np.int32), 20, cv2.LINE_AA, 4)
            cv2.circle(im, tuple(int(v) for v in b), max(1, int(w * 8)), 20, -1, cv2.LINE_AA, 4)
    return cv2.resize(im, None, fx=.5, fy=.5, interpolation=cv2.INTER_AREA)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('photo')
    ap.add_argument('--out', required=True)
    ap.add_argument('--crop', help='x0,y0,x1,y1 (0~1 비율)')
    ap.add_argument('--mask', help='사람 마스크 png (사진과 같은 비율). 없으면 자동')
    ap.add_argument('--erase', help='배경으로 뺄 다각형 "x,y x,y ..." (자른 뒤 0~1 비율)')
    ap.add_argument('--denoise', type=float, default=0, help='노이즈 줄이기 세기 (어두운 무대 사진 8쯤)')
    ap.add_argument('--wmin', type=float, default=.12, help='가장 가는 획 [mm]')
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    im = cv2.imdecode(np.fromfile(a.photo, np.uint8), cv2.IMREAD_COLOR)
    h, w = im.shape[:2]
    x0, y0, x1, y1 = [float(v) for v in a.crop.split(',')] if a.crop else (0, 0, 1, 1)
    im = im[int(y0 * h):int(y1 * h), int(x0 * w):int(x1 * w)]
    if a.denoise:                                                           # 무대 사진의 노이즈를 털·주름으로 잘못 따지 않게
        im = cv2.fastNlMeansDenoisingColored(im, None, a.denoise, a.denoise, 5, 15)
    src = im
    k = min(MM_W / im.shape[1], MM_H / im.shape[0]) * R
    W, H = int(im.shape[1] * k), int(im.shape[0] * k)
    im = cv2.resize(im, (W, H), interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_CUBIC)
    lm, parts = models(im)
    if a.mask:
        mk = cv2.resize(cv2.imread(a.mask, 0).astype(np.float32) / 255, (W, H), interpolation=cv2.INTER_CUBIC)
    else:
        mk = person(im, parts, lm)
    if a.erase:
        p = np.array([[float(v) for v in q.split(',')] for q in a.erase.split()]) * [W, H]
        mk = np.ascontiguousarray(mk)
        cv2.fillPoly(mk, [p.astype(np.int32)], 0.)
    m = blur(mk, 5) > .5
    lines, dots, T = strokes(im.astype(np.float32) / 255, m, parts, lm, a.wmin)
    hairs = lashes(src, k, m, lm, lines)
    sts = route(lines + hairs + dots)
    pic = render(sts, W / R, H / R)
    cv2.imwrite(str(out / 'print.png'), pic)
    sz = pic.shape[::-1]
    cv2.imwrite(str(out / 'compare.png'), np.hstack([cv2.resize(im, sz), cv2.cvtColor(pic, cv2.COLOR_GRAY2BGR)]))
    (out / 'strokes.json').write_text(json.dumps([[[round(float(v), 3) for v in p] for p in q] for q in sts]))
    ink = blur(1 - cv2.resize(pic, (W, H), interpolation=cv2.INTER_AREA).astype(np.float32) / 255, .3 * R)[m]
    tt = blur(T, .3 * R)[m]
    length = sum(np.hypot(*np.diff(q[:, :2], axis=0).T).sum() for q in lines) / 1000
    info = dict(photo=Path(a.photo).name, size_mm=[round(W / R, 1), round(H / R, 1)], wmin_mm=a.wmin, strokes=len(lines), lashes=len(hairs), dots=len(dots),
                draw_m=round(float(length), 1), tone_corr=round(float(np.corrcoef(ink, tt)[0, 1]), 3), tone_mae=round(float(np.abs(ink - tt).mean()), 3))
    (out / 'RUN.json').write_text(json.dumps(info, ensure_ascii=False, indent=1))
    print(info)


if __name__ == '__main__':
    main()
