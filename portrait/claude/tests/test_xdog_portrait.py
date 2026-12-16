"""xdog_portrait: 먹 모양 → 붓 굵기 획 (모델·사진 없이)."""
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import xdog_portrait as X  # noqa: E402


def test_ink_strokes_cover_shape_within_brush_width():
    m = np.zeros((600, 600), np.uint8)
    cv2.line(m, (60, 80), (520, 120), 1, 12)
    cv2.circle(m, (300, 330), 45, 1, -1)                          # 가장 굵은 획보다 넓은 덩어리 → 덧칠
    m = m > 0
    st = X.ink_strokes(m, 1.6, 8.5, 29.0)
    w = np.concatenate([s[1] for s in st])
    assert len(st) >= 3 and w.min() >= 8.5 - 1e-6 and w.max() <= 29 + 1e-6
    a = X.paint(st, m.shape).mean(2) < 140
    assert (a & m).sum() / (a | m).sum() > .85


def test_ink_strokes_empty():
    assert X.ink_strokes(np.zeros((100, 100), bool), 1.6, 8.5, 29.0) == []


def line(a, b, t='line', n=20):
    return np.linspace(a, b, n).astype(float), np.full(n, 10.), t


def test_join_only_near_and_smooth():
    a = line((0, 0), (100, 0))
    assert len(X.join([a, line((110, 0), (200, 10))], 15)) == 1           # 가깝고 곧게 이어짐
    assert len(X.join([a, line((130, 0), (200, 10))], 15)) == 2           # 멂
    assert len(X.join([a, line((105, 5), (10, 20))], 15)) == 2            # 되돌아가는 꺾임은 잇지 않음 (로봇 스플라인이 튐)
    assert len(X.join([a, line((110, 0), (200, 10), 'hair')], 15)) == 2   # 얼굴 선과 머릿결은 따로
    q, w, _ = X.join([a, line((100, 0), (200, 0))], 15)[0]
    assert len(q) == len(w) and np.linalg.norm(np.diff(q, axis=0), axis=1).min() > 0


def test_fit_time_drops_clothes_before_face():
    W = np.full((1000, 1000), .5, np.float32); W[:500] = 20               # 위 = 얼굴, 아래 = 옷
    face = [line((100 + 60 * i, 100), (130 + 60 * i, 140)) for i in range(8)]
    cloth = [line((50, 600 + 30 * i), (900, 610 + 30 * i)) for i in range(12)]
    out = X.fit_time(face + cloth, 25, .07, W, 5)
    assert sum(s[0][0, 1] < 500 for s in out) == 8 and len(out) < 20
