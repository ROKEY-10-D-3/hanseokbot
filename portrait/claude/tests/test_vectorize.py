import sys
import time
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from vectorize import RobotModel, Stroke, join_paths, mask_to_strokes, order_strokes, stats  # noqa: E402


def blank(h=200, w=200):
    return np.zeros((h, w), np.uint8)


def test_single_line_is_one_stroke_with_width():
    m = blank()
    cv2.line(m, (20, 100), (180, 100), 255, 5)
    s = mask_to_strokes(m)
    assert len(s) == 1
    assert s[0].length() > 140
    assert 3 <= np.median(s[0].width) <= 7


def test_circle_is_one_closed_stroke():
    m = blank()
    cv2.circle(m, (100, 100), 60, 255, 3)
    s = mask_to_strokes(m)
    assert len(s) == 1
    assert s[0].length() > 0.9 * 2 * np.pi * 60


def test_cross_joins_straight_through():
    m = blank()
    cv2.line(m, (20, 100), (180, 100), 255, 3)
    cv2.line(m, (100, 20), (100, 180), 255, 3)
    s = mask_to_strokes(m, gap_px=4)
    assert len(s) == 2  # 가로 1 + 세로 1 (분기점에서 직진으로 이어짐)
    for st in s:
        assert st.length() > 140


def test_short_specks_removed():
    m = blank()
    cv2.line(m, (20, 100), (180, 100), 255, 3)
    for x in range(30, 170, 20):
        cv2.circle(m, (x, 40), 1, 255, -1)
    assert len(mask_to_strokes(m, min_len_px=12)) == 1


def test_join_does_not_make_sharp_turns():
    a = np.array([[0, 0], [10, 0]], float)
    b = np.array([[10, 1], [10, 20]], float)  # 90도 꺾임
    assert len(join_paths([a, b], gap_px=3, max_turn_deg=50)) == 2
    c = np.array([[11, 0], [30, 0]], float)  # 직진
    assert len(join_paths([a, c], gap_px=3)) == 1


def test_order_reduces_travel_and_stats():
    s = [Stroke(np.array([[100, 0], [110, 0]], float)), Stroke(np.array([[12, 0], [0, 0]], float))]
    o = order_strokes(s)
    assert o[0].pts[0][0] == 0  # 가까운 획을 뒤집어 먼저
    st = stats(o, RobotModel(mm_per_px=1.0))
    assert st["strokes"] == 2 and st["draw_mm"] == 22.0 and st["travel_mm"] == 88.0


def test_realtime_budget_on_busy_mask():
    rng = np.random.default_rng(0)
    m = blank(384, 384)
    for _ in range(120):
        p = rng.integers(0, 384, 4)
        cv2.line(m, (int(p[0]), int(p[1])), (int(p[2]), int(p[3])), 255, 2)
    t = time.perf_counter()
    mask_to_strokes(m)
    assert time.perf_counter() - t < 1.0


def test_hybrid_runs_on_synthetic_landmarks():
    from pipeline import make_strokes
    rng = np.random.default_rng(1)
    lm = rng.uniform(100, 280, (478, 2))
    m = blank(384, 384)
    cv2.circle(m, (192, 192), 150, 255, 3)
    for mode in ("lines", "hybrid", "landmarks"):
        s = make_strokes(mode, m, lm)
        assert s and all(len(x.pts) >= 2 for x in s)
