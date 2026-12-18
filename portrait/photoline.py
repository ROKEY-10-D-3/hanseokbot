"""사진 → 선화 획. 얼굴이 아니어도 된다(동물·물건·풍경). 윤곽을 따서 잇고, 고르고, 붓 굵기를 준다.

순서
  1) 고르기  — 밝기를 펴고 결은 지우고 경계는 남김 (Rolling Guidance Filter, ECCV 2014와 같은 생각: 반복 양방향 필터)
  2) 어두운 선 — 흐름을 따라 모은 DoG (Coherent Line Drawing, NPAR 2007): 눈꺼풀·입·머릿결·안경테
  3) 경계     — 색이 바뀌는 곳(Lab 기울기)의 능선: 얼굴·옷·물건 윤곽. 2)와 겹치는 곳은 버려 이중선을 막음
  4) 획      — 세선화 → 추적 → 방향이 이어지는 끝점 잇기 → 매끈하게
  5) 고르기  — 또렷하고 긴 획부터 정해진 총 길이까지 (로봇이 그리는 시간), 또렷할수록 굵게, 끝은 가늘게
얼굴 모델은 쓰지 않는다. 사람만 남기려면 mask(사람 영역)를 준다.
"""
from __future__ import annotations

import cv2
import numpy as np

from lineart import clean, xdog_response
from vectorize import Stroke, join_paths, simplify, skeletonize, trace_skeleton

N = 768                                     # 계산 해상도 (한 변)
OUT = 384                                   # 획 좌표 해상도 (pipeline.Params.size와 같음, 1 px ≈ 0.25 mm)
DETAIL = {1: 500.0, 2: 850.0, 3: 1250.0}    # 자세함 → 획 길이 합 [mm]
MM = 0.25                                   # 크롭 1 px [mm]
INK = {1: 0.10, 2: 0.15, 3: 0.20}         # 자세함 → 먹 그림(ink)에서 대상 넓이 중 먹의 비율
UNIT = 2 * N / OUT                          # 굵기 1 = 계산 해상도 몇 px
W_MIN, W_MAX = 1.0, 1.8                     # 굵기 (1 = 0.5 mm)


def _blur(a, s):
    return cv2.GaussianBlur(a, (0, 0), s)


def _sample(a, x, y):
    return cv2.remap(a, x, y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


def prepare(im: np.ndarray, mask: np.ndarray) -> np.ndarray:
    """→ Lab float (L 0~100). 대상의 밝기를 펴고 질감을 지운다."""
    lab = cv2.cvtColor(im.astype(np.float32) / 255, cv2.COLOR_BGR2Lab)
    L = lab[..., 0]
    lo, hi = np.percentile(L[mask], (1, 99)) if mask.any() else (0, 100)
    L = np.clip((L - lo) / max(hi - lo, 25) * 100, 0, 100)
    lab[..., 0] = 100 * (L / 100) ** 0.75                      # 머리카락 같은 어두운 곳의 차이를 조금 벌림
    for _ in range(2):
        lab = cv2.bilateralFilter(lab, 9, 9, 3.5)
    return lab


def tangent(lab: np.ndarray, s: float) -> tuple[np.ndarray, np.ndarray]:
    """윤곽이 흐르는 방향 (색까지 본 구조 텐서의 약한 고유벡터)."""
    xx = xy = yy = 0
    for c in range(3):
        gx, gy = cv2.Sobel(lab[..., c], cv2.CV_32F, 1, 0), cv2.Sobel(lab[..., c], cv2.CV_32F, 0, 1)
        xx, xy, yy = xx + gx * gx, xy + gx * gy, yy + gy * gy
    a = 0.5 * np.arctan2(2 * _blur(xy, s), _blur(xx, s) - _blur(yy, s)) + np.pi / 2
    return np.cos(a).astype(np.float32), np.sin(a).astype(np.float32)


def along(d: np.ndarray, tx: np.ndarray, ty: np.ndarray, sm: float) -> np.ndarray:
    """흐름을 따라 가우시안 평균: 끊긴 선이 이어지고 얼룩은 사라진다."""
    h, w = d.shape
    yy, xx = np.mgrid[:h, :w].astype(np.float32)
    acc, wt = d.copy(), 1.0
    for sgn in (1, -1):
        px, py, vx, vy = xx.copy(), yy.copy(), sgn * tx, sgn * ty
        for i in range(1, int(2 * sm) + 1):
            px, py = px + vx, py + vy
            nx, ny = _sample(tx, px, py), _sample(ty, px, py)
            f = np.where(nx * vx + ny * vy < 0, -1, 1).astype(np.float32)
            vx, vy = nx * f, ny * f
            c = float(np.exp(-i * i / (2 * sm * sm)))
            acc += c * _sample(d, px, py)
            wt += c
    return acc / wt


def dark_lines(L: np.ndarray, tx, ty, sc: float, sm: float) -> np.ndarray:
    """양옆보다 어두운 정도 [밝기 단위]. sc: 선 반폭 [px]."""
    h, w = L.shape
    yy, xx = np.mgrid[:h, :w].astype(np.float32)
    side = lambda k: _sample(L, xx - k * ty, yy + k * tx)
    mid = (side(0) + side(0.5 * sc) + side(-0.5 * sc)) / 3
    r = 2.6 * sc
    a, b = (side(r) + side(r + 1)) / 2, (side(-r) + side(-r - 1)) / 2
    return along(np.maximum(np.minimum(a, b) - mid, 0), tx, ty, sm)     # 양쪽 다 밝아야 선 (한쪽만이면 경계)


def steps(lab: np.ndarray, tx, ty, sm: float) -> np.ndarray:
    """경계 세기: 흐름에 수직으로 건너갈 때 색이 바뀌는 크기 [Lab 거리]."""
    h, w = tx.shape
    yy, xx = np.mgrid[:h, :w].astype(np.float32)
    q = 0.0
    for c in range(3):
        a = _blur(lab[..., c], 1.0)
        q = q + (_sample(a, xx - 2 * ty, yy + 2 * tx) - _sample(a, xx + 2 * ty, yy - 2 * tx)) ** 2
    return along(np.sqrt(q), tx, ty, sm)


def ridge(v: np.ndarray, tx, ty, lo: float, hi: float, where: np.ndarray) -> np.ndarray:
    """능선만 남기고(수직 방향 최댓값) 이력 임계값: hi를 넘는 곳에서 시작해 lo까지 이어 감."""
    h, w = v.shape
    yy, xx = np.mgrid[:h, :w].astype(np.float32)
    top = (v >= _sample(v, xx - ty, yy + tx)) & (v >= _sample(v, xx + ty, yy - tx))
    m = (top & (v > lo) & where).astype(np.uint8)
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    n, lb = cv2.connectedComponents(m, connectivity=8)
    keep = np.zeros(n, bool)
    keep[np.unique(lb[(v > hi) & (m > 0)])] = True
    keep[0] = False
    return (keep[lb] * 255).astype(np.uint8)


def _smooth(p: np.ndarray, s: float) -> np.ndarray:
    """획을 길이 방향으로 매끈하게. 끝점은 지킨다."""
    closed = len(p) > 20 and np.linalg.norm(p[0] - p[-1]) < 3
    r = min(int(3 * s), len(p) - 1)
    if r < 2:
        return p.astype(float)
    t = np.arange(-r, r + 1)
    k = np.exp(-t ** 2 / (2 * s * s))
    k /= k.sum()
    kw = {"mode": "wrap"} if closed else {"mode": "reflect", "reflect_type": "odd"}
    return np.stack([np.convolve(np.pad(p[:, i].astype(float), r, **kw), k, "valid") for i in range(2)], 1)


def paths(m: np.ndarray, gap: float) -> list[np.ndarray]:
    return [p for p in join_paths(trace_skeleton(skeletonize(m)), gap_px=gap) if len(p) > 3]


def _free(p: np.ndarray, busy: np.ndarray, min_len: float) -> list[np.ndarray]:
    """이미 그린 획과 겹치는 부분을 잘라 낸 나머지."""
    ok = ~busy[p[:, 1].astype(int).clip(0, N - 1), p[:, 0].astype(int).clip(0, N - 1)]
    cut = np.flatnonzero(np.diff(ok.astype(int))) + 1
    return [q for q, o in zip(np.split(p, cut), np.split(ok, cut)) if o[0] and len(q) >= min_len]


def lineart(im: np.ndarray, mask: np.ndarray | None = None, detail: int = 2, focus: np.ndarray | None = None,
            avoid: np.ndarray | None = None, fixed: list[Stroke] = (),
            ban: np.ndarray | None = None) -> list[Stroke]:
    """im: 정사각 BGR(크기 무관). mask: 그릴 대상(없으면 전체), avoid: 선을 내지 않을 곳(사진 끝),
    focus: 먼저 자세히 그릴 곳의 가중치 1~ (예: 얼굴).
    fixed: 이미 정해진 획(예: 눈), ban: 그 획이 맡아 사진선을 내지 않을 곳. → 384 좌표의 획."""
    fit = lambda m, d: np.full((N, N), d) if m is None else cv2.resize(m.astype(np.float32), (N, N), interpolation=cv2.INTER_LINEAR)
    im = cv2.resize(im, (N, N), interpolation=cv2.INTER_AREA if im.shape[0] > N else cv2.INTER_CUBIC)
    body = fit(mask, 1.0) > 0.5
    where = cv2.dilate(body.astype(np.uint8), np.ones((9, 9), np.uint8)) > 0
    if avoid is not None:
        where &= cv2.dilate((fit(avoid, 0.0) > 0.3).astype(np.uint8), np.ones((13, 13), np.uint8)) == 0
    where[:6] = where[-6:] = where[:, :6] = where[:, -6:] = False
    imp = fit(focus, 1.0)
    lab = prepare(im, body)
    tx, ty = tangent(lab, 2.5)
    L = lab[..., 0]
    d = np.maximum(dark_lines(L, tx, ty, 1.6, 5), 0.9 * dark_lines(L, tx, ty, 3.2, 6))
    e = steps(lab, tx, ty, 6)
    cand = []
    for kind, v, lo, hi in (("line", d, 2.2, 6.0), ("edge", e, 5.0, 13.0)):
        m = ridge(v * np.sqrt(imp), tx, ty, lo, hi, where)
        if kind == "line":                                     # 가는 선의 양 가장자리를 경계로 또 따면 한 바퀴 도는 이중선이 됨
            _, lb, st, _ = cv2.connectedComponentsWithStats(m, connectivity=8)
            # 짧은 조각까지 막으면 긴 윤곽이 토막 난다. 중요한 곳(눈·코·입)은 짧아도 선이 먼저
            core = ((m > 0) & (d > hi) & (st[lb, cv2.CC_STAT_AREA] > np.where(imp > 1.3, 25, 90))).astype(np.uint8)
            where = where & (cv2.dilate(core, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (17, 17))) == 0)
        for p in paths(m, 12.0):
            yx = p[:, 1].astype(int), p[:, 0].astype(int)
            cand.append((kind, p, v[yx] / hi, imp[yx].mean()))
    # 또렷함 × 길이. 긴 윤곽이 먼저, 짧은 얼룩은 나중
    cand.sort(key=lambda c: -min(c[2].mean(), 2.5) ** 0.6 * c[3] * len(c[1]) ** 0.7 * (1.25 if c[0] == "line" else 1.0))
    busy = np.zeros((N, N), np.uint8)
    budget, out = DETAIL[detail] / MM * N / OUT, list(fixed)
    if ban is not None:
        busy[fit(ban, 0.0) > 0.5] = 255
    for kind, p, s, w0 in cand:
        short = 14.0 if w0 > 1.3 else 26.0                     # 중요한 곳은 3.5/2 mm 조각도, 나머지는 6.5/2 mm부터
        for q in _free(p, busy > 0, short):
            if budget <= 0:
                break
            i0 = int(np.flatnonzero((p == q[0]).all(1))[0])
            c = float(np.clip(np.median(s[i0:i0 + len(q)]), 0.4, 2.2))
            f = _smooth(q, 2.0 if w0 > 1.3 else 4.0)
            g = simplify(f, 0.6)
            u = np.array([np.linalg.norm(f - a, axis=1).argmin() for a in g]) / max(len(f) - 1, 1)
            big = np.interp(len(q), [30, 220], [0.0, 1.0])      # 짧은 선은 또렷해도 가늘게: 눈·코가 뭉치지 않음
            wd = (W_MIN + (W_MAX - W_MIN) * np.interp(c, [0.4, 2.2], [0, 1]) * big) * (1 - 0.45 * np.abs(2 * u - 1) ** 3)
            out.append(Stroke(g * OUT / N, np.clip(wd, W_MIN, W_MAX), kind))
            cv2.polylines(busy, [q.astype(np.int32)], False, 255, 11 if w0 > 1.3 else 15)
            budget -= len(q)
    return out


# ---------------------------------------------------------------- 먹 그림: 사진선 마스크를 굵기까지 그대로 획으로
def _where(body: np.ndarray, avoid: np.ndarray | None) -> np.ndarray:
    w = cv2.dilate(body.astype(np.uint8), np.ones((9, 9), np.uint8)) > 0
    if avoid is not None:
        a = cv2.resize(avoid.astype(np.uint8), (N, N), interpolation=cv2.INTER_NEAREST)
        w &= cv2.dilate(a, np.ones((13, 13), np.uint8)) == 0
    w[:6] = w[-6:] = w[:, :6] = w[:, -6:] = False
    return w


def ink_mask(im: np.ndarray, body: np.ndarray, where: np.ndarray, detail: int = 2) -> np.ndarray:
    """XDoG 먹 마스크(N 해상도). 흐름을 따라 평균해 톱니와 얼룩을 없앤다."""
    lab = prepare(im, body)
    tx, ty = tangent(lab, 2.5)
    g = np.clip(lab[..., 0] * 2.55, 0, 255).astype(np.uint8)
    x = along(xdog_response(cv2.cvtColor(g, cv2.COLOR_GRAY2BGR), sigma=1.5), tx, ty, 4)
    x = _blur(x, 1.0)
    sel = body & where
    t = float(np.clip(np.quantile(x[sel], INK[detail]), 0.3, 0.93)) if sel.any() else 0.3
    return clean(((x < t) & where).astype(np.uint8) * 255, 90)


def paint(strokes: list[Stroke]) -> np.ndarray:
    """획이 종이에 남길 먹 (N 해상도)."""
    c = np.zeros((N, N), np.uint8)
    for s in strokes:
        p = np.round(s.pts * N / OUT).astype(int)
        for a, b, w in zip(p[:-1], p[1:], (s.width[:-1] + s.width[1:]) / 2):
            cv2.line(c, tuple(a.tolist()), tuple(b.tolist()), 255, max(1, int(round(UNIT * w))))
    return c


def _ink_trace(m: np.ndarray, imp: np.ndarray, w_out: float, w_max: float = 3.0) -> list[Stroke]:
    dist = cv2.distanceTransform(m, cv2.DIST_L2, 5)
    out = []
    for p in paths(m, 10.0):
        yx = p[:, 1].astype(int).clip(0, N - 1), p[:, 0].astype(int).clip(0, N - 1)
        w = np.maximum(2 * dist[yx] - 1, 1) / UNIT             # 마스크의 실제 폭
        n = len(p) + UNIT * w.max()
        if n < 14 or (imp[yx].mean() < 1.3 and (n < 44 or n < 3.5 * UNIT * np.median(w))):
            continue                                           # 얼굴 밖의 짧거나 뭉툭한 조각은 얼룩으로 보임
        k = min(9, len(p) // 2 * 2 - 1)
        if k >= 3:
            w = np.convolve(np.pad(w, k // 2, mode="edge"), np.ones(k) / k, "valid")
        f = _smooth(p, 3.0)
        g = simplify(f, 0.5)
        j = np.array([np.linalg.norm(f - a, axis=1).argmin() for a in g])
        top = w_max if imp[yx].mean() > 1.3 else w_out         # 얼굴 밖의 굵은 먹은 얼룩처럼 보여 눌러 둔다
        out.append(Stroke(g * OUT / N, np.clip(w[j], W_MIN, top), "ink"))
    return out


def ink(im: np.ndarray, mask: np.ndarray | None = None, detail: int = 2, focus: np.ndarray | None = None,
        avoid: np.ndarray | None = None, ban: np.ndarray | None = None, line: np.ndarray | None = None) -> list[Stroke]:
    """사진선 마스크 → 굵기가 살아 있는 획. 검은 면은 남은 곳을 다시 획으로 메운다.
    마스크에 안 나온 윤곽은 lineart의 선을 가늘게 보충한다(ban: 보충하지 않을 곳).
    line: 먹 대신 선화로만 그릴 곳(예: 입). 나머지 인자는 lineart와 같다."""
    im = cv2.resize(im, (N, N), interpolation=cv2.INTER_AREA if im.shape[0] > N else cv2.INTER_CUBIC)
    up = lambda a, d: np.full((N, N), d, np.float32) if a is None else cv2.resize(a.astype(np.float32), (N, N))
    body, imp = up(mask, 1.0) > 0.5, up(focus, 1.0)
    m = ink_mask(im, body, _where(body, avoid), detail)
    only = up(line, 0.0) > 0.5
    m[only] = 0
    w_out = 3.0 if focus is None else W_MAX
    out = _ink_trace(m, imp, w_out)
    for _ in range(2):
        rest = cv2.morphologyEx(m & ~paint(out), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        if focus is not None:
            rest[imp < 1.3] = 0                                # 검은 면 메우기는 얼굴(눈동자·콧구멍)만
        more = _ink_trace(clean(rest, 40), imp, w_out)
        if not more:
            break
        out += more
    busy = cv2.dilate(paint(out), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (13, 13))) > 0
    stop = (busy | (up(ban, 0.0) > 0.5)) & ~only
    look = None if line is None else 1 + _blur(only.astype(np.float32), 4)          # 선화로 그릴 곳은 자세히
    for s in lineart(im, mask, detail, look, avoid, ban=cv2.resize(stop.astype(np.uint8), (OUT, OUT)) > 0):
        x, y = (s.pts.mean(0) * N / OUT).astype(int).clip(0, N - 1)
        if only[y, x]:
            out.append(s)
        elif s.length() > 18:
            out.append(Stroke(s.pts, np.clip(0.8 * s.width, W_MIN, 1.4), "edge"))
    # 로봇 시간: 얼굴 → 길고 굵은 획 순으로 정해진 총 길이까지
    at = lambda s: imp[tuple((s.pts.mean(0)[::-1] * N / OUT).astype(int).clip(0, N - 1))]
    out.sort(key=lambda s: (at(s) <= 1.3, -s.length() * float(s.width.mean()) ** 0.5))
    left, keep = DETAIL[detail] / MM, []
    for s in out:
        if s.length() <= left:
            keep.append(s)
            left -= s.length()
    return keep
