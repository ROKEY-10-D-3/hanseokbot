"""얼굴 점(갈색·검은 점)만 찾기. 여드름(붉음)·흉터(길쭉하거나 옅음)·그늘(흐릿한 경계)은 뺀다.

기준 (주변 피부와의 차이, Lab 색):
  어두움 dL  — 충분히 어두움            붉음 da — dL에 비해 붉어지면 여드름으로 보고 뺌
  둥긂       — 길쭉하면 흉터·머리카락    또렷함 — 가장자리가 흐리면 그늘
관람객 얼굴에 없는 점을 그리는 쪽이 더 나쁘므로, 애매하면 안 그린다.
"""
from __future__ import annotations

import cv2
import numpy as np


MIN_FACE_PX = 170      # 원본에서 얼굴 폭이 이보다 작으면 점(지름 2~3 px)과 얼룩을 구분할 수 없음


def find_moles(bgr: np.ndarray, skin: np.ndarray, fw: float, n_max: int = 3, debug: list | None = None) -> list[tuple]:
    """bgr: 얼굴 크롭(원본 화질), skin: 점을 찾아도 되는 피부 영역, fw: 얼굴 폭(px). → [(x, y, 지름)] 진한 순."""
    if skin.sum() < 0.05 * fw * fw:
        return []
    lab = cv2.cvtColor(bgr.astype(np.float32) / 255, cv2.COLOR_BGR2Lab)
    lab = cv2.GaussianBlur(lab, (0, 0), max(0.6, 0.0025 * fw))
    L, a = lab[..., 0], lab[..., 1]
    k = int(0.09 * fw) | 1
    base = cv2.medianBlur(np.clip(L * 2.55, 0, 255).astype(np.uint8), min(k, 255)).astype(np.float32) / 2.55
    dL = base - L
    noise = 1.4826 * np.median(np.abs(dL[skin] - np.median(dL[skin])))
    th = max(5.0, 0.14 * np.median(L[skin]), 4.5 * noise)      # 어두운 사진은 비율, 거친 사진은 잡음 기준
    n, lb, st, ct = cv2.connectedComponentsWithStats(((dL > 0.5 * th) & skin).astype(np.uint8), connectivity=8)
    out = []
    for i in range(1, n):
        x, y, w, h, area = st[i]
        d = 2 * np.sqrt(area / np.pi)
        if not 0.018 * fw < d < 0.055 * fw:                    # 얼굴 폭 14 cm면 약 2.5~8 mm (잔주근깨 제외)
            continue
        m = lb[y:y + h, x:x + w] == i
        peak = dL[y:y + h, x:x + w][m].max()
        cx, cy = ct[i]
        r = int(round(1.6 * d))
        x0, y0, x1, y1 = int(cx) - r, int(cy) - r, int(cx) + r + 1, int(cy) + r + 1
        if x0 < 0 or y0 < 0 or x1 > L.shape[1] or y1 > L.shape[0]:
            continue
        yy, xx = np.mgrid[y0:y1, x0:x1]
        dist = np.hypot(xx - cx, yy - cy)
        ring = (dist > 1.1 * d) & (dist < 1.6 * d)
        clean_skin = skin[y0:y1, x0:x1][ring].mean()
        around = dL[y0:y1, x0:x1][ring].mean() / peak          # 주변도 어두우면 그늘
        red = a[y:y + h, x:x + w][m].mean() - a[y0:y1, x0:x1][ring].mean()
        ys, xs = np.nonzero(m)
        ev = np.linalg.eigvalsh(np.cov(np.stack([xs, ys])) + 0.08 * np.eye(2)) if len(xs) > 3 else (1, 1)
        long = float(np.sqrt(ev[1] / max(ev[0], 1e-6)))
        fill = area / (w * h)
        ok = peak > th and red < 0.35 * peak and long < 1.7 and fill > 0.55 and around < 0.25 and clean_skin > 0.97
        if debug is not None and peak > 0.7 * th:
            debug.append((round(cx), round(cy), f"d={d / fw:.3f} peak={peak:.1f}/{th:.1f} red={red:.1f} long={long:.2f} "
                          f"around={around:.2f} skin={clean_skin:.2f}", bool(ok)))
        if ok:
            out.append((float(cx), float(cy), float(d), float(peak)))
    return [o[:3] for o in sorted(out, key=lambda o: -o[3])[:n_max]]


def search_area(cat: np.ndarray, lm: np.ndarray, face_id: int, oval: list[int], ban: list[list[int]]) -> np.ndarray:
    """점을 찾아도 되는 피부: 얼굴 피부 영역 안쪽에서 눈·눈썹·코·입 둘레를 뺀 곳. cat·lm은 같은 해상도."""
    fw = float(np.linalg.norm(lm[454] - lm[234]))
    sk = (cat == face_id).astype(np.uint8)
    o = np.zeros_like(sk)
    cv2.fillPoly(o, [lm[oval].astype(np.int32)], 1)
    sk = cv2.erode(sk & o, np.ones((max(3, int(0.04 * fw)),) * 2, np.uint8))
    no = np.zeros_like(sk)
    for ids in ban:
        cv2.fillConvexPoly(no, cv2.convexHull(lm[ids].astype(np.int32)), 1)
    no = cv2.dilate(no, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (int(0.05 * fw) | 1,) * 2))
    return (sk > 0) & (no == 0)
