"""머릿결: 사진에서 결 방향을 재고, 그 방향을 따라 고른 간격의 긴 획 몇 개를 긋는다.

참고한 방법
  1) 방향 재기 — 각도별 Gabor 필터에서 가장 센 각도 + 확실한 곳만 씀
     (Single-View Hair Modeling for Portrait Manipulation, SIGGRAPH 2012)
  2) 방향장 고르기 — 믿을 만한 방향을 주변으로 부드럽게 퍼뜨림 (Coherent Line Drawing, NPAR 2007의 흐름장과 같은 생각)
  3) 선 긋기 — 서로 일정 거리보다 가까워지지 않게 (Jobard & Lefer 1997, evenly-spaced streamlines)
어두운 머리·낮은 화질에서는 1)이 거의 안 잡히므로, 정수리에서 흘러내리고 바깥 윤곽을 따르는 기본 방향을 약하게 섞는다.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import cv2
import numpy as np

N_ANGLE = 16
_pool = ThreadPoolExecutor(4, thread_name_prefix="hair")     # 각도별 필터를 나눠 돌림 (OpenCV는 계산 중 GIL을 놓음)


def orientation(gray: np.ndarray, hair: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """→ (결 방향 각도 [rad, 0~π], 믿음 0~1). 좌표는 y 아래."""
    g = gray.astype(np.float32)
    m = hair.astype(np.float32)
    k = lambda a, s: cv2.GaussianBlur(a, (0, 0), s)
    w = k(m, 6) + 1e-3
    mu = k(g * m, 6) / w                                       # 머리카락 안에서만 평균 → 얼굴·배경 경계가 결로 잡히지 않게
    sd = np.sqrt(np.maximum(k((g - mu) ** 2 * m, 6) / w, 0))
    d = (g - mu) * m / (sd + 4.0)
    th = np.arange(N_ANGLE) * np.pi / N_ANGLE

    def respond(t):                                            # 물결은 결에 수직(t+90°)
        ker = cv2.getGaborKernel((17, 17), 2.6, t + np.pi / 2, 5.5, 0.45, 0, cv2.CV_32F)
        return k(np.abs(cv2.filter2D(d, -1, ker - ker.mean())), 1.5)
    res = np.stack(list(_pool.map(respond, th)))
    best = res.argmax(0)
    peak, avg = res.max(0), res.mean(0)
    conf = np.clip((peak - avg) / (peak + avg + 1e-6), 0, 1) * np.clip(sd / 6.0, 0, 1)
    inner = cv2.erode(hair.astype(np.uint8), np.ones((9, 9), np.uint8)) > 0
    return th[best], conf * inner


def field(gray: np.ndarray, hair: np.ndarray, fw: float, prior: float = 0.10) -> tuple[np.ndarray, np.ndarray]:
    """→ (방향 단위벡터 (H,W,2), 사진에서 온 믿음). 각도 두 배 벡터로 평균(0°와 180°가 같은 방향)."""
    th, conf = orientation(gray, hair)
    h, w = hair.shape
    ys, xs = np.nonzero(hair)
    top, ht = ys.min(), np.ptp(ys)
    crown = np.array([np.median(xs[ys < top + 0.2 * ht]), top + 0.05 * ht])
    yy, xx = np.mgrid[:h, :w].astype(np.float32)
    dx, dy = xx - crown[0], yy - crown[1]
    flow = np.arctan2(np.abs(dy) + 0.35 * np.abs(dx) + 1, 0.8 * dx)      # 정수리에서 바깥·아래로
    dist = cv2.distanceTransform(hair.astype(np.uint8), cv2.DIST_L2, 5)
    gx, gy = cv2.Sobel(cv2.GaussianBlur(dist, (0, 0), 3), cv2.CV_32F, 1, 0), \
        cv2.Sobel(cv2.GaussianBlur(dist, (0, 0), 3), cv2.CV_32F, 0, 1)
    along = np.arctan2(gx, -gy)                                # 윤곽과 나란한 방향
    side = np.exp(-dist / (0.10 * fw)) * (np.abs(dx) > 0.30 * np.ptp(xs))
    vec = np.zeros((h, w, 2), np.float32)
    for a, wt in ((th, conf), (flow, prior * np.ones_like(conf)), (along, 2 * prior * side)):
        vec += (wt * hair)[..., None] * np.stack([np.cos(2 * a), np.sin(2 * a)], -1)
    vec = cv2.GaussianBlur(vec, (0, 0), 0.055 * fw)
    a = 0.5 * np.arctan2(vec[..., 1], vec[..., 0])
    return np.stack([np.cos(a), np.sin(a)], -1), cv2.GaussianBlur(conf.astype(np.float32), (0, 0), 0.04 * fw)


def streamlines(dirs: np.ndarray, hair: np.ndarray, rank: np.ndarray, sep: float, max_len: float,
                min_len: float, n_max: int) -> list[np.ndarray]:
    """rank가 높은 곳부터 씨앗을 놓고 양쪽으로 따라간다. 이미 그은 선에서 sep보다 가까우면 씨앗을 안 놓고, 0.6·sep이면 멈춘다."""
    h, w = hair.shape
    occupied = np.full((h, w), 1e6, np.float32)
    ys, xs = np.nonzero(hair)
    order = np.argsort(-rank[ys, xs])
    out = []

    def walk(p, sgn):
        pts, prev = [p], None
        while len(pts) < max_len / 2:
            x, y = pts[-1]
            v = dirs[int(round(y)), int(round(x))]
            if prev is None:
                v = v * sgn
            elif v @ prev < 0:
                v = -v
            if prev is not None and v @ prev < 0.9:
                break
            q = pts[-1] + v
            i, j = int(round(q[1])), int(round(q[0]))
            if not (0 <= i < h and 0 <= j < w) or not hair[i, j] or occupied[i, j] < 0.6 * sep:
                break
            pts.append(q)
            prev = v
        return pts

    for o in order[::7]:
        if len(out) >= n_max:
            break
        y, x = ys[o], xs[o]
        if occupied[y, x] < sep:
            continue
        p = np.array([x, y], float)
        line = np.array(walk(p, 1.0)[::-1] + walk(p, -1.0)[1:])
        if len(line) < min_len:
            continue
        out.append(line if line[0, 1] <= line[-1, 1] else line[::-1])     # 위(정수리)에서 아래로
        r = int(sep) + 4                                                 # sep보다 먼 곳은 안 쓰므로 선 둘레만 계산
        a, b = np.maximum(line.min(0).astype(int) - r, 0), line.max(0).astype(int) + r + 1
        near = occupied[a[1]:b[1], a[0]:b[0]]
        m = np.full(near.shape, 255, np.uint8)
        cv2.polylines(m, [line.round().astype(np.int32) - a.astype(np.int32)], False, 0, 1)
        near[:] = np.minimum(near, cv2.distanceTransform(m, cv2.DIST_L2, 5))
    return out


def hair_lines(gray: np.ndarray, hair: np.ndarray, fw: float, n_max: int | None = None) -> list[np.ndarray]:
    """머릿결 획. n_max를 안 주면 머리 면적에 맞춘다: 짧은 머리 10개, 긴 머리는 최대 18개에 길이도 길게."""
    if hair.sum() < 0.05 * fw * fw:
        return []
    big = hair.sum() / (fw * fw)                               # 짧은 머리 0.5~1.3, 긴 머리 2 안팎
    if n_max is None:
        n_max = int(np.clip(round(8 * big / 0.9), 10, 18))
    max_len = float(np.clip(0.75 * big / 0.9, 0.75, 1.3)) * fw
    ys, xs = np.nonzero(hair)                                  # 머리카락 둘레만 잘라 계산 (결과는 같고 빠름)
    pad = int(0.25 * fw) + 24                                  # 흐리게 하기·필터가 닿는 거리보다 넓게
    y0, x0 = max(0, ys.min() - pad), max(0, xs.min() - pad)
    win = np.s_[y0:ys.max() + pad + 1, x0:xs.max() + pad + 1]
    gray, hair = gray[win], hair[win]
    dirs, conf = field(gray, hair, fw)
    k = max(3, int(0.07 * fw)) | 1
    inner = cv2.erode(hair.astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)),
                      borderValue=0) > 0                        # 윤곽선과 붙지 않게
    dist = cv2.distanceTransform(inner.astype(np.uint8), cv2.DIST_L2, 5)
    rank = conf / (conf.max() + 1e-6) + 0.5 * dist / (dist.max() + 1e-6)
    return [p + [x0, y0] for p in streamlines(dirs, inner, rank, (0.15 if big > 1.6 else 0.12) * fw, max_len, (0.28 if big > 1.6 else 0.16) * fw, n_max)]
