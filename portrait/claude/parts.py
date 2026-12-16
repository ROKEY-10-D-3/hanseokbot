"""부위 구분(머리카락·귀·안경·옷)과 얼굴 랜드마크 → 사람 특징이 보이는 깔끔한 획.

왜: XDoG 선화에는 앞머리·귀·안경테가 잘게 끊긴 조각으로 나와 '짧은 획'으로 버려지고 민머리처럼 보였다(12/15 웹캠).
부위 영역의 경계를 따면 끊기지 않은 획이 된다. 모델이 없으면 부르는 쪽(pipeline)이 예전 방식을 그대로 쓴다.
좌표는 모두 크롭 픽셀. 모델: MediaPipe selfie_multiclass_256x256 (0 배경 1 머리카락 2 몸 피부 3 얼굴 피부 4 옷 5 기타·안경).
"""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from hairflow import hair_lines
from landmarks import PARTS, FaceParts, chain
from vectorize import Stroke, simplify

PARTS_MODEL = Path(__file__).parent / "models" / "selfie_multiclass_256x256.tflite"
BG, HAIR, BODY, FACE, CLOTHES, OTHER = range(6)

# Face Mesh 번호 (그림으로 확인)
LIP_TOP = [61, 185, 40, 39, 37, 0, 267, 269, 270, 409, 291]
LIP_LOW = [61, 146, 91, 181, 84, 17, 314, 405, 321, 375, 291]
LIP_IN_TOP = [78, 191, 80, 81, 82, 13, 312, 311, 310, 415, 308]
LIP_IN_LOW = [78, 95, 88, 178, 87, 14, 317, 402, 318, 324, 308]
# 얼굴 둘레: 이마 꼭대기 → 사진 오른쪽 → 턱 → 왼쪽
OVAL_R = [10, 338, 297, 332, 284, 251, 389, 356, 454, 323, 361, 288, 397, 365, 379, 378, 400, 377, 152]
OVAL_L = [148, 176, 149, 150, 136, 172, 58, 132, 93, 234, 127, 162, 21, 54, 103, 67, 109]
PROFILE = 0.30     # 이보다 돌리면 먼 콧망울이 숨고 콧대가 옆선이 됨
RIM_MIN = 0.42     # 얇은 안경테로 인정하는 점수
TURNED = 0.22      # 고개 돌림이 이보다 크면 먼 쪽 귀는 안 보이는 것으로 봄 (0 정면, 정면 사진 실측 0.10 이하)
NOSE = [49, 129, 98, 97, 2, 326, 327, 358, 279]          # 왼 콧망울 → 코끝 아래 → 오른 콧망울
BROWS = (([70, 63, 105, 66, 107], [46, 53, 52, 65, 55]), ([300, 293, 334, 296, 336], [276, 283, 282, 295, 285]))
EYES = ([33, 246, 161, 160, 159, 158, 157, 173, 133], [33, 7, 163, 144, 145, 153, 154, 155, 133]), \
       ([263, 466, 388, 387, 386, 385, 384, 398, 362], [263, 249, 390, 373, 374, 380, 381, 382, 362])


def curve(pts: np.ndarray, n: int = 3, closed: bool = False) -> np.ndarray:
    """모서리 깎기(Chaikin)로 각진 선을 부드럽게. 열린 선은 양 끝을 지킨다."""
    p = np.asarray(pts, float)
    for _ in range(n):
        q = np.vstack([p, p[:1]]) if closed else p
        a, b = q[:-1], q[1:]
        c = np.stack([0.75 * a + 0.25 * b, 0.25 * a + 0.75 * b], 1).reshape(-1, 2)
        p = c if closed else np.vstack([p[:1], c[1:-1], p[-1:]])
    return np.vstack([p, p[:1]]) if closed else p


def _stroke(pts, width, source, taper=0.0) -> Stroke:
    pts = simplify(np.asarray(pts, float), 0.35)
    t = np.linspace(0, 1, len(pts))
    w = width * (1 - taper * np.abs(2 * t - 1) ** 2)
    return Stroke(pts, w, source=source)


def _smooth(c: np.ndarray, k: int) -> np.ndarray:
    """닫힌 윤곽의 이동평균."""
    if len(c) <= k:
        return c.astype(float)
    ker = np.ones(k) / k
    return np.stack([np.convolve(np.r_[c[-k:, i], c[:, i], c[:k, i]].astype(float), ker, "same")[k:-k]
                     for i in range(2)], 1)


def _outline(mask: np.ndarray, min_area: float, smooth: int = 9) -> list[np.ndarray]:
    """영역의 바깥 윤곽들(닫힌 곡선)."""
    m = cv2.morphologyEx(mask.astype(np.uint8) * 255, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    cs, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    return [_smooth(c.reshape(-1, 2), smooth) for c in cs if cv2.contourArea(c) >= min_area]


def _runs(c: np.ndarray, ok: np.ndarray, min_len: float, closed: bool = True) -> list[np.ndarray]:
    """닫힌 윤곽에서 ok인 구간만 이어진 선으로."""
    if ok.all():
        return [np.vstack([c, c[:1]])] if closed else [c]
    if not ok.any():
        return []
    s = int(np.argmin(ok)) if closed else 0         # 끊긴 곳에서 시작하면 처음·끝이 갈라지지 않음
    c, ok = np.roll(c, -s, 0), np.roll(ok, -s)
    out, seg = [], []
    for p, g in zip(c, ok):
        if g:
            seg.append(p)
        elif seg:
            out.append(np.array(seg)); seg = []
    if seg:
        out.append(np.array(seg))
    return [r for r in out if len(r) > 1 and np.linalg.norm(np.diff(r, axis=0), axis=1).sum() >= min_len]


def _at(m: np.ndarray, pts: np.ndarray) -> np.ndarray:
    h, w = m.shape[:2]
    return m[np.clip(pts[:, 1].round().astype(int), 0, h - 1), np.clip(pts[:, 0].round().astype(int), 0, w - 1)]


def _near(shape, strokes: list[Stroke], px: int) -> np.ndarray:
    m = np.zeros(shape[:2], np.uint8)
    for s in strokes:
        cv2.polylines(m, [s.pts.round().astype(np.int32)], False, 255, px)
    return m > 0


# 눈 크기 단계 → (가로, 세로) 배율. 1 = 사진의 눈꺼풀 그대로. 굵은 붓선이 안쪽을 먹어 1은 실제보다 작아 보이므로 기본 2.
EYE_SIZE = {1: (1.0, 1.0), 2: (1.12, 1.28), 3: (1.25, 1.55)}


def scale_eyes(lm: np.ndarray, size: int) -> np.ndarray:
    """눈꺼풀·홍채 점만 눈 중심에서 키운 사본. 눈 기울기는 지킨다(눈꼬리를 잇는 방향 기준)."""
    sx, sy = EYE_SIZE[size]
    if sx == sy == 1.0:
        return lm
    out = lm.copy()
    for up, low in EYES:
        ids = sorted(set(up + low))
        c = lm[ids].mean(0)
        ax = lm[up[-1]] - lm[up[0]]
        ax = ax / (np.linalg.norm(ax) + 1e-6)
        ay = np.array([-ax[1], ax[0]])
        d = lm[ids] - c
        out[ids] = c + sx * (d @ ax)[:, None] * ax + sy * (d @ ay)[:, None] * ay
        if len(lm) >= 478:                                     # 홍채는 찌그러지지 않게 같은 배율로
            ring = min((list(range(468, 473)), list(range(473, 478))), key=lambda r: np.linalg.norm(lm[r].mean(0) - c))
            q = c + sx * ((lm[ring].mean(0) - c) @ ax) * ax + sy * ((lm[ring].mean(0) - c) @ ay) * ay
            out[ring] = q + np.sqrt(sx * sy) * (lm[ring] - lm[ring].mean(0))
    return out


IRIS_HOLE = 2.2    # 눈동자 가운데 흰 점의 반지름 [크롭 px] (1 px ≈ 0.25 mm → 지름 약 1.1 mm)
IRIS_OVER = 0.5    # 눈동자 먹이 눈꺼풀 선의 중심을 넘어도 되는 정도 [크롭 px] (눈꺼풀 선 굵기 안에 가려짐)
IRIS_MIN = 5.7     # 흰 점을 남길 수 있는 가장 작은 눈동자 반지름 [크롭 px]. 더 좁으면 채운 눈동자


def _eye_depth(up: np.ndarray, low: np.ndarray, k: int = 4):
    """눈꺼풀 선 안쪽 점들(크롭 좌표)과 각 점에서 눈꺼풀 선까지의 거리. 먹이 눈 밖으로 나가는지 이 거리로 본다."""
    eye = np.vstack([curve(up), curve(low)[::-1]])
    org = np.floor(eye.min(0)) - 2
    w, h = (np.ceil(np.ptp(eye, axis=0)).astype(int) + 5) * k
    m = np.zeros((h, w), np.uint8)
    cv2.fillPoly(m, [np.round((eye - org) * k).astype(np.int32)], 1)
    d = cv2.distanceTransform(m, cv2.DIST_L2, 5) / k
    ys, xs = np.nonzero(m)
    return np.stack([xs, ys], 1) / k + org, d[ys, xs]


def irises(lm: np.ndarray) -> list[Stroke]:
    """눈동자: 가운데 흰 점(지름 약 1.1 mm)을 남긴 검은 고리. 동그라미에 가까운 다각형.
    로봇은 1.05 mm보다 짧은 변을 못 그리므로 변이 1.1 mm 이상인 만큼만 잘게 — 크면 팔각형, 작으면 육각형.
    붓 굵기까지 합친 바깥 원이 눈꺼풀 안에 들어가게 자리를 옮기고, 그래도 안 들어가면 줄인다(12/16: 눈 밖으로 튀어나옴).
    가늘게 뜬 눈은 흰 점이 들어갈 자리가 없어 눈 높이만 한 짧은 선으로 채운다.
    종이에서 먹이 번져 흰 점이 메워지는지는 실기 확인 필요."""
    if len(lm) < 478:
        return []
    out = []
    for ring in (lm[469:473], lm[474:478]):                    # 홍채 둘레 4점 (468·473은 중심)
        c = ring.mean(0)
        up, low = min(EYES, key=lambda e: np.linalg.norm(lm[e[0] + e[1]].mean(0) - c))
        rad = np.linalg.norm(ring - c, axis=1).mean()
        q, depth = _eye_depth(lm[up], lm[low])
        if not len(q):
            continue                                           # 감은 눈
        far = np.linalg.norm(q - c, axis=1)
        size = max(rad, IRIS_MIN)
        while size >= IRIS_MIN:                                # 사진 크기부터: 홍채 반지름 절반까지만 옮겨서 들어가는 가장 큰 원
            ok = (depth >= size - IRIS_OVER) & (far <= 0.5 * rad)
            if ok.any():
                break
            size -= 0.2
        if size >= IRIS_MIN:
            c = q[ok][far[ok].argmin()]
            hole = min(max(IRIS_HOLE, 0.25 * size), 0.4 * size)
            for n in (8, 6):                                   # 흰 점 자리: 고리 안쪽 변까지 거리(r·cos) - 반폭 = hole
                cos = np.cos(np.pi / n)
                r = max((size + hole) / (1 + cos), 4.5)        # r + 반폭 = size
                if 2 * r * np.sin(np.pi / n) >= 4.4:
                    break
            wd = float(np.clip(size - r, 1.1, 4.0))            # 굵기 1 px = 0.5 mm = 크롭 2 px → 반폭 = wd
            ang = np.pi + 2 * np.pi * np.arange(n + n // 2 + 1) / n     # 한 바퀴 반 (첫 바퀴는 눌리는 중)
            p = c + r * np.stack([np.cos(ang), np.sin(ang)], 1)
        else:
            ax = lm[up[-1]] - lm[up[0]]
            ax = 2.2 * ax / (np.linalg.norm(ax) + 1e-6)        # 눈 기울기를 따라 1.1 mm 선을 왕복
            near = far <= max(rad, far.min() + 0.5)
            at = lambda v: depth[np.linalg.norm(q[None] - (q[near] + v)[:, None], axis=2).argmin(1)]
            room = np.minimum(at(ax), at(-ax))                 # 선의 양 끝이 눈꺼풀까지 남는 거리
            best = np.flatnonzero(room >= room.max() - 0.2)
            best = best[far[near][best].argmin()]
            c, wd = q[near][best], float(np.clip(room[best] + IRIS_OVER, 1.0, 4.0))
            p = c + np.array([-ax, ax, -ax, ax])
        out.append(Stroke(p, np.full(len(p), wd), "lm:iris"))
    return out


def nostrils(lm: np.ndarray, hi: np.ndarray | None, k: int) -> list[np.ndarray]:
    """또렷이 보이는 콧구멍의 중심 2개(크롭 좌표). 둘 다 어둡고, 코 밑선과 먹이 안 뭉칠 만큼 떨어져 있을 때만."""
    if hi is None:
        return []
    nw = float(np.linalg.norm(lm[358] - lm[129]))
    tip = np.median(_at(hi, lm[[4, 5, 195]] * k))
    out = []
    for ids, floor in (([79, 238, 20], 97), ([309, 458, 250], 326)):
        c = lm[ids].mean(0)
        r = 0.16 * nw
        g = np.arange(-r, r + 0.1, 0.34)
        q = c + np.stack(np.meshgrid(g, g), -1).reshape(-1, 2)
        dark = _at(hi, q * k) < 0.5 * tip
        if dark.mean() < 0.15:
            return []
        m = q[dark].mean(0)
        if np.linalg.norm(m - lm[floor]) < 2.5:                # 코 밑선 바로 위라 겹침
            return []
        out.append(m)
    return out


def nose(lm: np.ndarray, gray: np.ndarray | None = None, hi: np.ndarray | None = None, k: int = 1) -> list[Stroke]:
    """코 윤곽. 정면: 콧망울~코끝 아래 한 획 + 그늘진 쪽 콧대. 비스듬: 먼 쪽 콧대가 코끝까지 옆선이 되고 먼 콧망울은 숨는다.
    콧구멍은 또렷이 보일 때만, 그때는 코끝 아래 가로선 대신 그린다."""
    up = lm[6] - lm[2]
    up /= np.linalg.norm(up) + 1e-6
    nw = float(np.linalg.norm(lm[358] - lm[129]))
    yaw = turn(lm)
    wing = {-1: [49, 129, 98], 1: [279, 358, 327]}             # 콧망울: 사진 왼쪽·오른쪽
    puff = lambda ids: np.array([lm[ids[0]], lm[ids[1]] + 0.10 * (lm[ids[1]] - lm[2]), lm[ids[2]]])

    def ridge(side_id):
        mid, side = lm[[6, 197, 195, 5]], lm[side_id] - lm[4]
        side = side / (np.linalg.norm(side) + 1e-6)
        return curve(mid + np.array([0.20, 0.17, 0.19, 0.30])[:, None] * nw * side)

    if abs(yaw) >= PROFILE:
        far = 1 if yaw > 0 else -1
        out_dir = lm[wing[far][1]] - lm[wing[-far][1]]
        out_dir = out_dir / (np.linalg.norm(out_dir) + 1e-6)
        line = lm[[6, 197, 195, 5, 4, 1, 2]] + np.array([0.06, 0.05, 0.05, 0.07, 0.10, 0.06, 0.0])[:, None] * nw * out_dir
        near = np.vstack([puff(wing[-far]), lm[[97 if far > 0 else 326]]])
        return [_stroke(curve(line), 1.8, "lm:nose", 0.5), _stroke(curve(near), 2.0, "lm:nose", 0.4)]

    holes = nostrils(lm, hi, k)
    if holes:
        out = [_stroke(curve(puff(w)), 2.0, "lm:nose", 0.4) for w in wing.values()]
        ax = (lm[358] - lm[129]) / (nw + 1e-6)
        for c in holes:                                        # 짧은 가로 점 (로봇 최소 길이 때문에 두 번 왕복)
            p = c + np.array([-2.2, 2.2, -2.2, 2.2, -2.2])[:, None] * ax
            out.append(Stroke(p, np.full(5, 1.6), "img:nostril"))
        a, b = sorted(holes, key=lambda c: c[0])               # 두 콧구멍 사이 코끝 밑선: 없으면 코가 흩어져 보임
        m, gap = (a + b) / 2 - 0.10 * nw * up, np.linalg.norm(b - a)
        tip = np.array([m - 0.36 * gap * ax + 0.05 * nw * up, m, m + 0.36 * gap * ax + 0.05 * nw * up])
        if 0.72 * gap >= 12:                                   # 3 mm보다 짧으면 로봇이 못 그림
            out.append(_stroke(curve(tip), 1.6, "lm:nose", 0.5))
    else:
        p = lm[NOSE].copy()
        for i in (1, 7):                                       # 콧망울 옆점을 조금 밖으로 밀어 둥글게
            p[i] += 0.10 * (p[i] - lm[2])
        p[4] -= 0.04 * nw * up                                 # 코끝은 내려오고 콧망울 안쪽은 올라간 물결
        for i in (3, 5):
            p[i] += 0.03 * nw * up
        out = [_stroke(curve(p), 2.0, "lm:nose", 0.4)]
    a, b = ridge(129), ridge(358)
    use = a
    if abs(yaw) > 0.12:
        use = b if yaw > 0 else a                              # 고개를 돌리면 먼 쪽(좁은 쪽) 콧대가 보임
    elif gray is not None and _at(gray, b).mean() < 0.94 * _at(gray, a).mean():
        use = b
    return out + [_stroke(use[len(use) // 6:], 1.5, "lm:nose", 0.5)]


def mouth(lm: np.ndarray) -> list[Stroke]:
    """입. 표정은 입꼬리에서 읽히므로 갈라지는 선을 바깥 입꼬리까지 잇고 끝을 또렷하게, 나머지 입술선은 입꼬리 전에 멈춘다
    (여러 선이 한 점에 모이면 먹이 뭉쳐 입꼬리 방향이 안 보임). 로봇은 획 시작이 가늘어 가운데에서 양쪽으로 나눠 긋는다."""
    fw = np.linalg.norm(lm[454] - lm[234])
    cut = lambda p, a, b: (lambda c: c[int(a * len(c)):int(np.ceil(b * len(c)))])(curve(p))
    is_open = np.linalg.norm(lm[13] - lm[14]) >= 0.025 * fw
    part = (lm[LIP_IN_TOP] if is_open else (lm[LIP_IN_TOP] + lm[LIP_IN_LOW]) / 2).copy()
    top = lm[LIP_TOP].copy()
    if not is_open:                                            # 작은 크기에서는 입술산이 뭉개져 일자로 보이므로 조금 살린다
        down = (lm[17] - lm[0]) / (np.linalg.norm(lm[17] - lm[0]) + 1e-6)
        top[5] += 0.014 * fw * down
        top[[4, 6]] -= 0.008 * fw * down
        part[5] += 0.012 * fw * down
        part[[3, 7]] -= 0.004 * fw * down
    ends = []
    for e, i in ((61, 0), (291, -1)):                          # 입꼬리: 실제 휘는 방향으로 살짝 더 나감
        d = lm[e] - part[2 if i == 0 else -3]
        ends.append(lm[e] + 0.02 * fw * d / (np.linalg.norm(d) + 1e-6))
    line = curve(np.vstack([ends[0], part[1:-1], ends[1]]))
    n = len(line)
    out = []
    for half in (line[:int(0.56 * n)][::-1], line[int(0.44 * n):]):
        q = simplify(half, 0.35)
        out.append(Stroke(q, np.linspace(1.7, 2.4, len(q)), "lm:lips"))
    out.append(_stroke(cut(top, 0.16, 0.84), 1.4, "lm:lips", 0.5))
    if is_open:
        out += [_stroke(cut(lm[LIP_LOW], 0.10, 0.90), 1.4, "lm:lips", 0.5),
                _stroke(curve(np.vstack([lm[61], lm[LIP_IN_LOW][1:-1], lm[291]])), 1.7, "lm:lips", 0.6)]   # 벌린 입은 입꼬리에서 닫힘
    else:
        out.append(_stroke(cut(lm[LIP_LOW], 0.25, 0.75), 1.4, "lm:lips", 0.5))
    return out


def features(lm: np.ndarray, gray: np.ndarray | None = None, eye: int = 2, hi: np.ndarray | None = None, k: int = 1) -> list[Stroke]:
    """눈(위 눈꺼풀 굵게)·눈썹(굵은 한 획)·코·입."""
    out = []
    big = scale_eyes(lm, eye)
    for up, low in EYES:
        out += [_stroke(curve(big[up]), 2.6, "lm:eye", 0.4), _stroke(curve(big[low]), 1.2, "lm:eye", 0.2)]
    for top, bot in BROWS:
        out.append(_stroke(curve((lm[top] + lm[bot]) / 2), 4.0, "lm:brow", 0.6))
    out += nose(lm, gray, hi, k)
    out += mouth(lm)
    return out + irises(big)


def _rim_shape(hit: np.ndarray, lm: np.ndarray, eye, ref: float) -> np.ndarray | None:
    """눈 중심에서 방사 방향으로 안경 영역을 찾아 테 모양 그대로(네모·둥근 테). 둘레의 절반 넘게 보여야 한다."""
    c = lm[sorted(set(eye[0] + eye[1]))].mean(0)
    ang = np.linspace(0, 2 * np.pi, 48, endpoint=False)
    rad = np.arange(0.07 * ref, 0.27 * ref, 0.5)
    r = np.full(len(ang), np.nan)
    for i, a in enumerate(ang):
        h = _at(hit, c + rad[:, None] * [np.cos(a), np.sin(a)])
        if h.any():
            j = int(np.argmax(h))                              # 안쪽에서 처음 만나는 테의 두께 가운데
            e = j + int(np.argmin(np.r_[h[j:], False]))
            r[i] = rad[min((j + min(e, j + 10)) // 2, len(rad) - 1)]
    ok = ~np.isnan(r)
    if ok.mean() < 0.55:
        return None
    med = np.median(r[ok])
    ok &= np.abs(r - med) < 0.3 * med                          # 다리·머리카락에 걸린 값 버림
    r = np.interp(np.arange(len(ang)), np.flatnonzero(ok), r[ok], period=len(ang))
    f = lambda v: np.fft.irfft(np.r_[np.fft.rfft(v)[:5], np.zeros(len(v) // 2 - 4)], len(v))     # 네모 테까지는 4차면 충분
    s = f(r)
    for _ in range(3):                                         # 눈썹·안경다리를 테로 잘못 집은 곳은 매끈한 모양으로 대체
        s = f(np.where(np.abs(r - s) > 0.06 * med, s, r))
    r = s
    return c + r[:, None] * np.stack([np.cos(ang), np.sin(ang)], 1)


def _rim_turned(hit: np.ndarray, lm: np.ndarray, eye, ref: float) -> np.ndarray | None:
    """돌린 얼굴의 테: 눈이 알 가운데에 있지 않고 콧등·볼 경계가 섞이므로, 안경 픽셀에 가장 많이 걸치는 타원을 고른다(RANSAC)."""
    c = lm[sorted(set(eye[0] + eye[1]))].mean(0)
    ax = lm[263] - lm[33]
    ax = ax / (np.linalg.norm(ax) + 1e-6)
    R = np.array([ax, [-ax[1], ax[0]]])
    h, w = hit.shape
    ys, xs = np.nonzero(hit)
    q = (np.stack([xs, ys], 1) - c) @ R.T                      # 눈 중심 기준, 눈선 방향 좌표
    q = q[(np.abs(q[:, 0]) < 0.30 * ref) & (q[:, 1] > -0.17 * ref) & (q[:, 1] < 0.27 * ref)]
    if len(q) < 30:
        return None
    rng = np.random.default_rng(0)                             # 같은 사진이면 같은 그림
    q = q[rng.permutation(len(q))[:500]]
    ang = np.linspace(0, 2 * np.pi, 48, endpoint=False)
    cs = np.stack([np.cos(ang), np.sin(ang)], 1)
    near = cv2.distanceTransform((~hit).astype(np.uint8), cv2.DIST_L2, 3)
    best, rim = 0.0, None
    M = np.stack([q[:, 0] ** 2, q[:, 1] ** 2, q[:, 0], q[:, 1]], 1)
    for idx in rng.integers(0, len(q), (500, 4)):              # 축이 눈선과 나란한 타원은 점 4개로 정해짐
        try:
            a, b, d, e = np.linalg.solve(M[idx], np.ones(4))
        except np.linalg.LinAlgError:
            continue
        if a <= 0 or b <= 0:
            continue
        x0, y0 = -d / (2 * a), -e / (2 * b)
        f = 1 + a * x0 ** 2 + b * y0 ** 2
        rx, ry = np.sqrt(f / a), np.sqrt(f / b)
        if not (0.10 * ref < ry < 0.20 * ref and 0.40 * ry < rx < 1.35 * ry and abs(x0) < 0.09 * ref and -0.03 * ref < y0 < 0.10 * ref):
            continue
        p = c + (np.array([x0, y0]) + cs * [rx, ry]) @ R
        v = float((_at(near, p) < 1.5).mean())                 # 둘레 중 안경 위에 놓인 비율
        if v > best:
            best, rim = v, p
    return rim if best >= 0.55 else None


def _rim_fit(ev: np.ndarray, lm: np.ndarray, eye, ref: float, squeeze: tuple, ry_near: float | None = None):
    """얇은 테: 선이 보이는 정도(ev 0~1)가 둘레를 따라 가장 높은 타원. → (점수, 둘레점, 세로 반지름).
    squeeze: 가로 반지름을 세로의 몇 배까지 좁힐지 — 고개를 돌리면 먼 쪽 알이 좁아진다."""
    c = lm[sorted(set(eye[0] + eye[1]))].mean(0)
    ax = lm[263] - lm[33]
    ax = ax / (np.linalg.norm(ax) + 1e-6)
    ay = np.array([-ax[1], ax[0]])
    ang = np.linspace(0, 2 * np.pi, 48, endpoint=False)
    wt = np.where(np.sin(ang) > -0.2, 1.0, 0.35)               # 위쪽은 눈썹·쌍꺼풀과 헷갈리므로 아래·옆을 믿음
    rys = np.arange(0.10, 0.185, 0.0085) * ref if ry_near is None else ry_near * np.array([0.9, 1.0, 1.08])
    best = (0.0, None, 0.0)
    for ry in rys:
        for q in np.linspace(*squeeze, 7):
            e = ry * (q * np.cos(ang)[:, None] * ax + np.sin(ang)[:, None] * ay)
            for dx in np.arange(-0.05, 0.051, 0.0125) * ref:
                for dy in np.arange(-0.01, 0.07, 0.0125) * ref:
                    p = c + dx * ax + dy * ay + e
                    v = float((_at(ev, p) * wt).sum() / wt.sum())
                    if v > best[0]:
                        best = (v, p, ry)
    return best


def glasses(cat: np.ndarray, conf: np.ndarray, lm: np.ndarray, gray: np.ndarray | None = None, ref: float | None = None) -> list[Stroke]:
    """안경. 테가 굵으면 보이는 모양 그대로, 얇으면 타원을 맞춘다. 알마다 따로 찾아 고개 각도에 따라 크기가 달라진다.
    두 알을 다 찾았을 때만 그린다(한쪽만 그리면 어색함)."""
    ref = ref or float(np.linalg.norm(lm[454] - lm[234]))
    hit = (cat == OTHER) | (conf > 0.3)
    find = _rim_turned if abs(turn(lm)) >= TURNED else _rim_shape
    rims = [find(hit, lm, e, ref) for e in EYES]
    if any(r is None for r in rims):
        # 부위 모델이 눈 둘레에서 안경을 조금이라도 봤을 때만 얇은 테를 찾는다 (없는 안경을 그리지 않게)
        c = [lm[sorted(set(e[0] + e[1]))].mean(0) for e in EYES]
        yy, xx = np.mgrid[:cat.shape[0], :cat.shape[1]]
        band = (np.minimum(*[np.hypot(xx - x, yy - y) for x, y in c]) < 0.24 * ref) & (yy > min(c[0][1], c[1][1]) - 0.12 * ref)
        if gray is None or (hit & band).sum() < 0.0022 * ref * ref:
            return []
        g = cv2.GaussianBlur(gray, (0, 0), 0.7)
        ker = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
        line = np.maximum(cv2.morphologyEx(g, cv2.MORPH_BLACKHAT, ker), cv2.morphologyEx(g, cv2.MORPH_TOPHAT, ker)).astype(np.float32)
        line = np.clip(line / (0.16 * np.median(g[band]) + 1e-6), 0, 1)
        ev = cv2.GaussianBlur(np.maximum(line, hit.astype(np.float32)), (0, 0), 0.8)
        yaw = turn(lm)
        near = 0 if yaw > 0 else 1                             # 카메라에 가까운 쪽 알을 먼저 맞추고 먼 쪽은 같은 높이로
        sq = max(0.45, 1.0 - 0.75 * abs(yaw))
        s1, r1, ry = _rim_fit(ev, lm, EYES[near], ref, (0.95, 1.35))
        s2, r2, _ = _rim_fit(ev, lm, EYES[1 - near], ref, (0.95 * sq, 1.35 * min(1.0, sq + 0.15)), ry)
        if r1 is None or r2 is None or min(s1, s2) < RIM_MIN:
            return []
        rims = [r1, r2]
    out = [_stroke(curve(rim, 1, closed=True), 1.5, "seg:glasses") for rim in rims]
    a, b = rims if rims[0][:, 0].mean() < rims[1][:, 0].mean() else rims[::-1]
    p, q = a[np.argmax(a[:, 0])], b[np.argmin(b[:, 0])]
    if q[0] - p[0] > 4:
        out.append(_stroke(curve([p, (p + q) / 2 - [0, 2.5], q]), 1.5, "seg:glasses"))
    return out


def ear(pts: np.ndarray, cx: float, fw: float) -> list[Stroke]:
    """귀: 위치·크기만 사진에서, 모양은 정해 둔 귀 모양(바깥 귓바퀴 + 안쪽 한 획). 이어폰·머리카락에 가려도 귀로 보이게."""
    side = 1.0 if pts[:, 0].mean() > cx else -1.0
    y0, y1 = pts[:, 1].min(), pts[:, 1].max()
    ht = float(np.clip(y1 - y0, 0.28 * fw, 0.50 * fw))
    yc = (y0 + y1) / 2
    xin = pts[:, 0].min() if side > 0 else pts[:, 0].max()     # 얼굴에 붙은 쪽
    wd = float(np.clip(np.ptp(pts[:, 0]), 0.10 * fw, 0.20 * fw))
    outer = np.array([[0.0, -0.36], [0.25, -0.50], [0.75, -0.50], [1.05, -0.28], [0.95, 0.05], [0.65, 0.30],
                      [0.45, 0.50], [0.10, 0.48], [0.0, 0.34]])
    inner = np.array([[0.30, -0.26], [0.62, -0.30], [0.70, -0.08], [0.42, 0.08], [0.40, 0.22]])
    to = lambda a: np.array([xin, yc]) + a * [side * wd, ht]
    return [_stroke(curve(to(outer)), 2.2, "seg:ear", 0.2), _stroke(curve(to(inner)), 1.4, "seg:ear", 0.4)]


def turn(lm: np.ndarray) -> float:
    """고개 돌림: 코끝이 얼굴 양옆 중 어디에 가까운지. + 사진 오른쪽을 봄(오른쪽 볼이 먼 쪽), − 왼쪽, 0 정면."""
    d = lambda a, b: np.linalg.norm(lm[a] - lm[b])
    return float((d(4, 234) - d(4, 454)) / (d(234, 454) + 1e-6))


def face_line(lm: np.ndarray, skin: np.ndarray, skip: list[tuple[bool, float, float]], fw: float,
              far: int = 0) -> np.ndarray:
    """턱선을 사진의 실제 얼굴 경계에 맞춘다. 랜드마크만 쓰면 누구나 비슷한 타원이 됨(각진 턱·볼살이 사라짐).
    랜드마크 턱선의 각 점에서 바깥 방향으로 얼굴 피부 확률(skin)이 0.5가 되는 곳을 찾아 옮긴다.
    skip: 귀 구간 (오른쪽인지, y0, y1) — 귀 바깥으로 끌려가지 않게 앞뒤 값으로 잇는다.
    far: 비스듬한 얼굴에서 먼 쪽 (+1 사진 오른쪽, −1 왼쪽, 0 정면). 그쪽은 광대·볼이 랜드마크보다 많이 튀어나오므로
    이마부터 넓게 찾는다."""
    eye_y = lm[sum((a + b for a, b in EYES), []), 1].mean()
    ring = [(i, 1) for i in OVAL_R] + [(i, -1) for i in OVAL_L]
    ids = [i for i, s in ring if lm[i, 1] > eye_y or s == far]
    p = curve(lm[ids], 2)
    t = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]
    d = np.arange(0, t[-1], 3.0)
    p = np.stack([np.interp(d, t, p[:, i]) for i in range(2)], 1)
    tan = np.gradient(p, axis=0)
    nrm = np.stack([-tan[:, 1], tan[:, 0]], 1) / (np.linalg.norm(tan, axis=1, keepdims=True) + 1e-6)
    nrm *= np.sign(((p - p.mean(0)) * nrm).sum(1, keepdims=True) + 1e-9)
    near_off, far_off = np.arange(-0.10 * fw, 0.12 * fw, 0.5), np.arange(-0.10 * fw, 0.35 * fw, 0.5)
    chin = lm[152, 0]
    move = np.full(len(p), np.nan)
    for i in range(len(p)):
        off = far_off if far and (p[i, 0] - chin) * far > 0 else near_off
        if any((p[i, 0] > lm[2, 0]) == right and y0 <= p[i, 1] <= y1 for right, y0, y1 in skip):
            continue
        v = _at(skin, p[i] + off[:, None] * nrm[i]) > 0.5
        j = np.flatnonzero(v[:-1] & ~v[1:])                    # 안(피부) → 밖
        if len(j):
            move[i] = off[j[np.argmin(np.abs(off[j]))]]
    ok = ~np.isnan(move)
    if ok.mean() < 0.3:                                        # 손·마스크 등으로 경계가 안 보임 → 랜드마크 그대로
        return p
    move = np.interp(np.arange(len(p)), np.flatnonzero(ok), move[ok])
    move = np.convolve(np.pad(move, 2, "edge"), np.ones(5) / 5, "valid")
    return p + move[:, None] * nrm


def part_strokes(conf: np.ndarray, lm: np.ndarray, edge: np.ndarray | None = None,
                 outline: list[Stroke] = (), gray: np.ndarray | None = None, eye: int = 2,
                 hi: np.ndarray | None = None) -> list[Stroke]:
    """conf: (6, H, W) 부위 확률. 사람 전체를 부위 경계 획으로.
    outline: 사람 전체 실루엣 획 — 부위 획이 없는 곳(민머리·모자 등)만 채우는 데 쓴다.
    gray: 크롭 흑백 — 머릿결 방향과 콧대 그늘을 재는 데 쓴다. 없으면 머릿결은 그리지 않는다. eye: 눈 크기 1~3.
    hi: 원본 화질 흑백(크롭의 정수배) — 콧구멍용."""
    h, w = conf.shape[1:]
    cat = conf.argmax(0)
    fw = float(np.linalg.norm(lm[454] - lm[234]))
    frame = np.zeros((h, w), bool)                             # 크롭 테두리·사진 끝: 윤곽이 아님
    frame[:6] = frame[-6:] = True
    frame[:, :6] = frame[:, -6:] = True
    if edge is not None:
        frame |= edge

    out = features(lm, gray, eye, hi, 1 if hi is None else hi.shape[0] // h)
    yaw = turn(lm)
    far = 0 if abs(yaw) < TURNED else (1 if yaw > 0 else -1)
    ref = fw * (1 + 0.35 * abs(yaw)) if far else fw            # 정면이었다면의 얼굴 폭 (돌리면 폭이 좁게 찍힘)
    specs = glasses(cat, conf[OTHER], lm, gray, ref)

    hair = []
    hm = (cat == HAIR).astype(np.uint8)
    n = int(0.09 * fw) | 1
    body = cv2.morphologyEx(hm, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (n, n)))
    yy, xx = np.mgrid[:h, :w]
    crown = np.where(body.any(0), body.argmax(0), 0)           # 열마다 머리 덩어리의 맨 위. 그보다 위로 삐져나온 잔머리만 정리
    hm[(body == 0) & (yy < crown[None]) & (yy < lm[10, 1] - 0.12 * fw) & (xx > lm[234, 0]) & (xx < lm[454, 0])] = 0
    for c in _outline(hm > 0, 0.02 * fw * fw):
        hair += [_stroke(r, 2.6, "seg:hair") for r in _runs(c, ~_at(frame, c), 0.15 * fw)]

    # 앞머리·안경테에 가린 눈썹 부분은 뺀다 (겹치면 먹이 뭉침)
    cover = (cat == HAIR) | _near((h, w), specs + hair, 7)
    brows = [s for s in out if s.source == "lm:brow"]
    out = [s for s in out if s.source != "lm:brow"]
    for s in brows:
        d = np.linspace(0, 1, 40)
        u = np.r_[0, np.cumsum(np.linalg.norm(np.diff(s.pts, axis=0), axis=1))] / max(s.length(), 1e-6)
        q = np.stack([np.interp(d, u, s.pts[:, i]) for i in range(2)], 1)
        out += [_stroke(r, 3.6, "lm:brow", 0.6) for r in _runs(q, ~_at(cover, q), 0.15 * fw, closed=False)]

    # 귀: 얼굴 피부 윤곽 중 얼굴 타원 밖으로 나온 곳 (눈썹~입 높이)
    oval = max(chain(PARTS["face_oval"]), key=len)
    fo = np.zeros((h, w), np.uint8)
    cv2.fillPoly(fo, [lm[oval].round().astype(np.int32)], 255)
    fo = cv2.dilate(fo, np.ones((5, 5), np.uint8)) > 0
    y0, y1 = lm[BROWS[0][0], 1].min(), lm[13, 1]
    by_hair = _near((h, w), hair, 9)
    ears, ear_rows = [], []
    side_ok = lambda c: np.minimum(*[np.linalg.norm(c - lm[i], axis=1) for i in (234, 454)]) < 0.45 * ref     # 손·손가락은 귀가 아님
    for c in _outline((cat == FACE) | (cat == OTHER), 0.05 * fw * fw, 5):
        ok = ~_at(fo, c) & (c[:, 1] > y0) & (c[:, 1] < y1) & ~_at(by_hair, c) & ~_at(frame, c) & side_ok(c)
        runs = _runs(c, ok, 0.12 * fw)
        for right in (False, True):                            # 이어폰 때문에 둘로 끊겨도 한쪽에 귀 하나
            q = [r for r in runs if (r[:, 0].mean() > lm[2, 0]) == right]
            if q and far != (1 if right else -1):              # 돌아서 안 보이는 쪽에 나온 것은 귀가 아니라 광대·볼
                q = np.vstack(q)
                ears += ear(q, lm[2, 0], fw)
                ear_rows.append((right, q[:, 1].min() - 0.05 * fw, q[:, 1].max() + 0.05 * fw))
    line = curve(face_line(lm, conf[FACE] + conf[OTHER], ear_rows, fw, far), 1)
    ok = ~_at(by_hair, line) | (line[:, 1] > lm[13, 1])        # 이마 쪽에서 머리카락 윤곽과 겹치는 부분은 뺌
    jaw = max((_stroke(r, 2.5, "seg:jaw") for r in _runs(line, ok if far else ok | True, 1.0, closed=False)), key=Stroke.length)

    clothes = []
    for c in _outline(cat == CLOTHES, 0.03 * fw * fw):
        ok = ~_at(frame, c) & ~_at(by_hair, c)
        clothes += [_stroke(r, 2.4, "seg:clothes") for r in _runs(c, ok, 0.2 * fw)]

    # 목: 몸 피부와 배경·머리카락의 경계 중 턱선·옷과 겹치지 않는 곳
    used = _near((h, w), [jaw] + clothes + hair + ears, 11)
    neck = []
    for c in _outline(cat == BODY, 0.06 * fw * fw):
        neck += [_stroke(r, 2.0, "seg:neck") for r in _runs(c, ~_at(used, c) & ~_at(frame, c), 0.22 * fw)]
    flow = [_stroke(p, 2.0, "seg:hair_flow", 0.6) for p in hair_lines(gray, cat == HAIR, fw)] if gray is not None else []
    out += specs + [jaw] + hair + flow + ears + clothes + neck
    used = _near((h, w), out, 25)
    for s in outline:
        t = np.r_[0, np.cumsum(np.linalg.norm(np.diff(s.pts, axis=0), axis=1))]
        d = np.arange(0, t[-1], 1.0)
        q = np.stack([np.interp(d, t, s.pts[:, i]) for i in range(2)], 1)
        out += [_stroke(r, 2.4, "silhouette") for r in _runs(q, ~_at(used, q), 0.25 * fw, closed=False)]
    return [s for s in out if len(s.pts) > 1 and s.length() > 1]   # 점 하나로 뭉친 획은 로봇이 그릴 수 없음
