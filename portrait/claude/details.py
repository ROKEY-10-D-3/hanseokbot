"""사진에서 다시 확인해 덧붙이는 작은 특징: 점·표정 주름·아랫입술 그늘·옷 안쪽 선.

모두 '사진에 실제로 보일 때만' 그린다. 원본 화질로 다시 자른 크롭(hi, 크롭의 HI_K배)에서 찾고 크롭 좌표로 돌려준다.
"""
from __future__ import annotations

import cv2
import numpy as np

from landmarks import PARTS, chain
from moles import MIN_FACE_PX, find_moles, search_area
from parts import BROWS, CLOTHES, EYES, FACE, NOSE, OTHER, _at, _near, _stroke, curve
from vectorize import Stroke, mask_to_strokes
from wrinkles import wrinkles

HI_K = 3


def dot(x: float, y: float, d: float) -> Stroke:
    """점 하나: 긋지 않고 그 자리에서 눌렀다 든다 = 같은 점 두 개짜리 길이 0 획 (로봇: draw_portrait.py가 점으로 알아봄).
    굵기 0.7~0.9 mm — 측정표의 가장 얕은 0.52 mm는 종이에 겨우 닿는 높이라 안 찍힐 수 있다."""
    return Stroke(np.array([[x, y], [x, y]], float), np.full(2, float(np.clip(0.3 * d, 1.4, 1.8))), "img:mole")


def clothes_lines(mask: np.ndarray, cat: np.ndarray, edge: np.ndarray, drawn: list[Stroke], fw: float, n_max: int = 4) -> list[Stroke]:
    """옷 안의 긴 선(넥타이·지퍼·후드 끈). 짧은 무늬·주름은 지저분해서 버린다."""
    cl = cv2.erode((cat == CLOTHES).astype(np.uint8), np.ones((7, 7), np.uint8)) > 0
    end = cv2.dilate(edge.astype(np.uint8), np.ones((13, 13), np.uint8)) > 0     # 사진 끝·크롭 끝을 따라 생긴 선 제외
    end[-8:] = end[:, :8] = end[:, -8:] = True
    m = np.where(cl & ~end, mask, 0).astype(np.uint8)
    far = ~_near(mask.shape, drawn, 13)
    out = []
    for s in mask_to_strokes(m, min_len_px=0.22 * fw):
        span = np.linalg.norm(s.pts[-1] - s.pts[0])
        if span > 0.7 * s.length() and _at(far, s.pts).mean() > 0.7:
            out.append(_stroke(curve(s.pts, 2), 1.6, "img:clothes", 0.4))
    return sorted(out, key=lambda s: -s.length())[:n_max]


def small_marks(r: dict, lm: np.ndarray) -> list[Stroke]:
    """원본 화질에서 찾는 것: 아랫입술 그늘·점·표정 주름. 이미 그린 획과 상관없어 다른 단계와 동시에 돌릴 수 있다."""
    hi = r.get("hi")
    if hi is None:
        return []
    k = HI_K
    fw = float(np.linalg.norm(lm[454] - lm[234]))
    oval = max(chain(PARTS["face_oval"]), key=len)
    L = lm * k
    pad = 0.3 * fw * k                                         # 얼굴 둘레만 잘라 계산
    x0, y0 = np.maximum(0, L[oval].min(0) - pad).astype(int)
    x1, y1 = (L[oval].max(0) + pad).astype(int)
    org = np.array([x0, y0], float)
    hi = hi[y0:y1, x0:x1]
    L = L - org
    back = lambda p: (np.asarray(p, float) + org) / k
    gray = cv2.cvtColor(hi, cv2.COLOR_BGR2GRAY)
    out = []

    # 아랫입술 그늘: 입을 벌렸고 턱보다 어두울 때만 (다문 입은 아랫입술 가운데 선이 같은 역할)
    if np.linalg.norm(lm[13] - lm[14]) >= 0.025 * fw:
        g = cv2.GaussianBlur(gray, (0, 0), 0.01 * fw * k)
        if _at(g, L[[83, 18, 313]]).mean() < 0.95 * _at(g, L[[199, 200, 175]]).mean():
            out.append(_stroke(curve(lm[[83, 18, 313]]), 1.8, "img:lip_shadow", 0.5))

    if r.get("face_px", 0) < MIN_FACE_PX:                      # 얼굴이 작게 찍히면 잔특징은 얼룩과 구분 안 됨
        return out
    big = cv2.resize(r["parts"].argmax(0).astype(np.uint8), r["hi"].shape[1::-1], interpolation=cv2.INTER_NEAREST)[y0:y1, x0:x1]
    lips = sorted({c.start for c in PARTS["lips"]} | {c.end for c in PARTS["lips"]})
    ban = [a + b for a, b in EYES + BROWS] + [lips, NOSE + [4, 1]]
    skin = search_area(big, L, FACE, oval, ban)
    eyes = [L[a + b].mean(0) for a, b in EYES]
    yy, xx = np.mgrid[:skin.shape[0], :skin.shape[1]]
    near_eye = np.minimum(*[np.hypot(xx - x, yy - y) for x, y in eyes]) < 0.24 * fw * k
    if ((big == OTHER) & near_eye).sum() > 0.002 * (fw * k) ** 2:
        skin &= ~near_eye                                      # 안경 쓴 얼굴: 테·그림자가 점처럼 보임
    for x, y in L[[61, 291]]:
        skin &= np.hypot(xx - x, yy - y) > 0.13 * fw * k       # 입꼬리 그늘
    for x, y, d in find_moles(hi, skin, fw * k):
        out.append(dot(*back([x, y]), d / k))
    bare = cv2.erode((big == FACE).astype(np.uint8), np.ones((int(0.02 * fw * k) | 1,) * 2, np.uint8)) > 0
    out += [_stroke(back(p), 1.5, "img:wrinkle", 0.6) for p in wrinkles(gray, bare, L, r.get("shapes") or {})]
    return out
