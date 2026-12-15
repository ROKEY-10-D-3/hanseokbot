"""표정 주름: 찡그림(미간 세로줄)·눈썹 올림(이마 가로줄)·웃음(눈가). 팔자 주름은 안 그린다.

두 조건이 다 맞을 때만 그린다 — 나이·조명 때문에 생긴 줄을 표정으로 잘못 그리지 않게.
  1) 그 표정을 짓고 있음 (MediaPipe blendshape 값)   2) 그 자리에 어두운 골이 사진에 보임
"""
from __future__ import annotations

import cv2
import numpy as np

from vectorize import join_paths, skeletonize, trace_skeleton

ON = {"frown": 0.35, "raise": 0.35, "smile": 0.50}             # 표정으로 보는 값 (실제 얼굴로 조정 필요)


def expression(shapes: dict) -> dict:
    """blendshape → 세 표정의 세기 0~1."""
    g = lambda *k: float(np.mean([shapes.get(x, 0.0) for x in k]))
    return {"frown": g("browDownLeft", "browDownRight"),
            "raise": max(g("browInnerUp"), g("browOuterUpLeft", "browOuterUpRight")),
            "smile": g("mouthSmileLeft", "mouthSmileRight")}


def _lines(gray, region, axis, fw, tol, min_len, n_max) -> list[np.ndarray]:
    """region 안에서 axis(단위벡터) 방향에 가까운 어두운 골을 긴 순으로."""
    if region.sum() < 30:
        return []
    k = max(5, int(0.045 * fw)) | 1
    sig = max(0.8, 0.004 * fw)
    ys, xs = np.nonzero(region)                                # 찾을 자리 둘레만 잘라 계산 (결과는 같고 훨씬 빠름)
    pad = k + int(4 * sig) + 2
    y0, x0 = max(0, ys.min() - pad), max(0, xs.min() - pad)
    win = np.s_[y0:ys.max() + pad + 1, x0:xs.max() + pad + 1]
    gray, region = gray[win], region[win]
    g = cv2.GaussianBlur(gray, (0, 0), sig)
    pit = cv2.morphologyEx(g, cv2.MORPH_BLACKHAT, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))).astype(np.float32)
    th = max(4.0, 0.045 * float(np.median(g[region])))
    m = ((pit > th) & region).astype(np.uint8) * 255
    out = []
    for p in join_paths(trace_skeleton(skeletonize(m)), gap_px=0.02 * fw):
        p = np.asarray(p, float)
        if len(p) < 5:
            continue
        d = p[-1] - p[0]
        span = np.linalg.norm(d)
        if span < min_len or span < 0.8 * np.linalg.norm(np.diff(p, axis=0), axis=1).sum():
            continue                                           # 짧거나 구불구불함 → 피부 결·머리카락
        if np.degrees(np.arccos(min(1.0, abs(d @ axis) / span))) > tol:
            continue
        w = min(9, len(p) // 2 * 2 - 1)
        p = np.stack([np.convolve(np.pad(p[:, i], w // 2, "edge"), np.ones(w) / w, "valid") for i in range(2)], 1)
        out.append(p + [x0, y0])
    out.sort(key=lambda p: -np.linalg.norm(p[-1] - p[0]))
    keep = []
    for p in out:                                              # 붙은 두 줄은 먹이 뭉치므로 하나만
        if all(np.min(np.linalg.norm(p[:, None] - q[None], axis=2)) > 0.035 * fw for q in keep):
            keep.append(p)
    return keep[:n_max]


def wrinkles(gray: np.ndarray, skin: np.ndarray, lm: np.ndarray, shapes: dict) -> list[np.ndarray]:
    """gray·skin(피부만 참)·lm: 같은 해상도. → 주름 선들."""
    ex = expression(shapes)
    fw = float(np.linalg.norm(lm[454] - lm[234]))
    right = (lm[454] - lm[234]) / (fw + 1e-6)
    up = np.array([right[1], -right[0]])

    def area(pts):
        m = np.zeros(gray.shape, np.uint8)
        cv2.fillConvexPoly(m, cv2.convexHull(np.array(pts).round().astype(np.int32)), 1)
        return (m > 0) & skin
    out = []
    if ex["frown"] >= ON["frown"]:
        a, b = lm[55] + 0.01 * fw * right, lm[285] - 0.01 * fw * right
        r = area([a - 0.03 * fw * up, b - 0.03 * fw * up, lm[107] + 0.10 * fw * up, lm[336] + 0.10 * fw * up])
        out += _lines(gray, r, up, fw, 35, 0.05 * fw, 2)
    if ex["raise"] >= ON["raise"]:
        r = area([lm[i] + 0.05 * fw * up for i in (70, 105, 107, 336, 334, 300)] + [lm[i] for i in (54, 103, 67, 109, 10, 338, 297, 332, 284)])
        out += _lines(gray, r, right, fw, 25, 0.16 * fw, 3)
    if ex["smile"] >= ON["smile"]:
        for c, s in ((lm[33], -1.0), (lm[263], 1.0)):
            o = c + s * 0.035 * fw * right
            r = area([o + 0.07 * fw * up, o - 0.07 * fw * up, o + s * 0.15 * fw * right + 0.09 * fw * up,
                      o + s * 0.15 * fw * right - 0.09 * fw * up])
            out += _lines(gray, r, right, fw, 45, 0.05 * fw, 2)
    return out
