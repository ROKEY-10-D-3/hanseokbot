"""머리띠·토끼 귀처럼 머리 위로 솟은 장식 찾기.

부위 모델은 머리띠까지만 '기타'로 보고 그 위 장식은 배경으로 친다(12/16 토끼 귀 머리띠 사진).
그래서 머리띠가 보일 때만, 그 위에서 배경과 색이 다른 덩어리를 GrabCut으로 떼어 낸다.
배경에 있는 물건을 장식으로 그리는 쪽이 더 나쁘므로 애매하면(너무 크거나 옆 끝까지 이어지면) 안 그린다.
"""
from __future__ import annotations

import cv2
import numpy as np

WORK_FW = 130      # 계산할 때의 얼굴 폭 [px]


def find(bgr: np.ndarray, lm: np.ndarray, band: np.ndarray, hair: np.ndarray, person: np.ndarray) -> np.ndarray | None:
    """모두 원본 사진 좌표. band: 머리띠로 본 곳, hair: 머리카락, person: 사람 확률. → 장식 마스크(원본 크기) 또는 None."""
    h, w = bgr.shape[:2]
    fw = float(np.linalg.norm(lm[454] - lm[234]))
    if band.sum() < 0.012 * fw * fw:
        return None
    cx, top = lm[:, 0].mean(), lm[:, 1].min()
    x0, x1 = int(max(0, cx - 1.3 * fw)), int(min(w, cx + 1.3 * fw))
    y0, y1 = int(max(0, top - 1.9 * fw)), int(min(h, top + 0.35 * fw))
    if y1 - y0 < 0.3 * fw or x1 - x0 < fw:
        return None
    s = min(1.0, WORK_FW / fw)
    size = (max(8, int((x1 - x0) * s)), max(8, int((y1 - y0) * s)))
    cut = lambda m, f=cv2.INTER_NEAREST: cv2.resize(m[y0:y1, x0:x1], size, interpolation=f)
    im = cut(bgr, cv2.INTER_AREA)
    bd, hr, pm = cut(band.astype(np.uint8)) > 0, cut(hair.astype(np.uint8)) > 0, cut(person.astype(np.float32), cv2.INTER_LINEAR)
    f = fw * s
    H, W = bd.shape
    e = max(2, int(0.03 * f))
    ring = np.zeros((H, W), bool)                              # 위·양옆 끝: 배경
    ring[:e] = ring[:, :e] = ring[:, -e:] = True
    ring &= (pm < 0.3) & ~hr & ~bd
    if ring.sum() < 50:
        return None
    lab = cv2.cvtColor(im.astype(np.float32) / 255, cv2.COLOR_BGR2Lab)
    cv2.setRNGSeed(0)                                          # 같은 사진이면 같은 결과
    _, _, cen = cv2.kmeans(lab[ring].reshape(-1, 3), 5, None, (3, 20, 1.0), 2, cv2.KMEANS_PP_CENTERS)
    far = np.min([np.linalg.norm(lab - c, axis=2) for c in cen], axis=0) > 28
    above = ~hr & ~bd & (pm < 0.5)
    if (far & above).sum() > 0.35 * above.sum():               # 배경이 어수선해 장식과 구분이 안 됨
        return None
    gc = np.full((H, W), cv2.GC_PR_BGD, np.uint8)
    gc[far] = cv2.GC_PR_FGD
    gc[ring] = cv2.GC_BGD
    gc[hr | bd | (pm > 0.7)] = cv2.GC_FGD
    cv2.grabCut(im, gc, None, np.zeros((1, 65)), np.zeros((1, 65)), 3, cv2.GC_INIT_WITH_MASK)
    m = (gc == cv2.GC_FGD) | (gc == cv2.GC_PR_FGD)
    core = cv2.morphologyEx(m.astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    # 흰 털 테두리는 밝은 배경과 비슷해 빠지므로, 장식에 붙은 가장 밝은 무채색 띠를 더한다
    k = 2 * int(0.10 * f) + 1
    white = (lab[..., 0] > 91) & (np.hypot(lab[..., 1], lab[..., 2]) < 11)
    solo = (core > 0) & ~hr & (pm < 0.5)
    trim = white & (cv2.dilate(solo.astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))) > 0)
    allm = ((solo | bd | trim) & ~hr).astype(np.uint8)
    allm |= _rims(im, allm > 0, f)
    c = 2 * int(0.035 * f) + 1
    allm = cv2.morphologyEx(allm, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (c, c)))
    allm = cv2.morphologyEx(allm, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (c, c)))
    n, lb, st, _ = cv2.connectedComponentsWithStats(allm, connectivity=8)
    touch = cv2.dilate(bd.astype(np.uint8), np.ones((c + 2, c + 2), np.uint8)) > 0
    out = np.zeros((H, W), np.uint8)
    for i in range(1, n):
        x, y, bw, bh, area = st[i]
        b = lb == i
        if area < 0.04 * f * f or area > 1.6 * f * f or not (b & touch).any() or x <= e or x + bw >= W - e:
            continue
        out[b] = 255
    if not out.any() or np.nonzero(out.any(1))[0][0] > np.nonzero((hr | bd).any(1))[0][0] - 0.12 * f:
        return None                                            # 머리 위로 솟은 것이 없음
    full = np.zeros((h, w), np.uint8)
    full[y0:y1, x0:x1] = cv2.resize(out, (x1 - x0, y1 - y0), interpolation=cv2.INTER_LINEAR)
    return full > 127


def _rims(im: np.ndarray, m: np.ndarray, f: float) -> np.ndarray:
    """색 있는 속(토끼 귀)의 둘레 일부에서 흰 테두리가 보이면 한 바퀴 다 있는 것으로 본다 (밝은 배경 쪽은 안 보임)."""
    lab = cv2.cvtColor(im.astype(np.float32) / 255, cv2.COLOR_BGR2Lab)
    pale = (lab[..., 0] > 88) & (np.hypot(lab[..., 1], lab[..., 2]) < 14)
    el = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * int(0.07 * f) + 1,) * 2)
    out = np.zeros(m.shape, np.uint8)
    n, lb, st, _ = cv2.connectedComponentsWithStats(inner(im, m, f).astype(np.uint8), connectivity=8)
    for i in range(1, n):
        if st[i][4] < 0.04 * f * f:
            continue
        big = cv2.dilate((lb == i).astype(np.uint8), el)
        if pale[(big > 0) & (lb != i)].mean() > 0.15:
            out |= big
    return out


def inner(crop: np.ndarray, hat: np.ndarray, fw: float) -> np.ndarray:
    """장식 안쪽의 색 있는 부분(토끼 귀 속). 흰 테두리와 나뉘는 선을 그리는 데 쓴다."""
    lab = cv2.cvtColor(cv2.GaussianBlur(crop, (0, 0), 1.0).astype(np.float32) / 255, cv2.COLOR_BGR2Lab)
    m = hat & (np.hypot(lab[..., 1], lab[..., 2]) > 35)
    k = 2 * int(0.03 * fw) + 1
    el = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))
    return cv2.morphologyEx(cv2.morphologyEx(m.astype(np.uint8), cv2.MORPH_CLOSE, el), cv2.MORPH_OPEN, el) > 0
