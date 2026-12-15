import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import score_photo as S  # noqa: E402
import write_text_tilt as T  # noqa: E402


def test_paper_transform_maps_points_to_canvas():
    pairs = [((100.0, 50.0), (0.0, 148.0)), ((310.0, 50.0), (210.0, 148.0)), ((310.0, 198.0), (210.0, 0.0)),
             ((100.0, 198.0), (0.0, 0.0))]
    M = S.paper_transform(pairs, (210.0, 148.0), 10.0)
    p = M @ np.array([310.0, 198.0, 1.0])
    assert p[:2] / p[2] == pytest.approx((2100.0, 1480.0), abs=1e-6)
    Ms = S.paper_transform(pairs[:2], (210.0, 148.0), 10.0, similar=True)    # two points on one line are enough
    q = Ms @ np.array([100.0, 198.0, 1.0])
    assert q[:2] == pytest.approx((0.0, 1480.0), abs=1e-3)


def test_best_shift_finds_offset_and_full_overlap():
    ink = np.zeros((200, 200), bool)
    ink[80:120, 60:140] = True
    fm = np.zeros_like(ink)
    fm[83:123, 58:138] = True                                   # font drawn 3 px lower, 2 px left of the ink
    dy, dx, iou = S.best_shift(ink, fm, (70, 130, 50, 150), 6)
    assert (dy, dx) == (-3, 2) and iou == pytest.approx(1.0)


def test_font_mask_contains_glyph_centreline():
    g = T.load_glyphs()
    ppm, cell, u0, vtop, ph = 10.0, 25.0, 20.0, 128.0, 148.0
    fm = S.font_mask('가', (1480, 2100), u0, vtop, cell, ph, ppm)
    s = cell / T.EM
    pts = [(int(round((u0 + x * s) * ppm)), int(round((ph - vtop + (y - T.EM_TOP) * s) * ppm)))
           for st in g['가']['s'] for x, y, _ in st['p']]
    assert np.mean([fm[v, u] for u, v in pts]) > 0.95
