"""No models, camera or robot required."""
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fidelity import _follow, lineart, mask_from_art, trace


def test_off_center_canvas_keeps_short_lines_gaps_and_width_floor():
    im = np.full((320, 640, 3), 255, np.uint8)
    for left, right in [(25, 110), (118, 240), (320, 334)]:
        cv2.line(im, (left, 140), (right, 140), (0, 0, 0), 1)
    mask, strokes, mm = lineart(im, 96, (.77, 2.))
    assert mask.shape == (720, 1440)
    assert len(strokes) == 3
    assert min(p[:, 0].min() * mm for p, _, _ in strokes) == pytest.approx(25 * .15, abs=.2)
    for p, widths, _ in strokes:
        assert len(p) == len(widths) and np.allclose(widths * mm, .77)
        assert np.max(np.abs(p[:, 1] * mm - 21)) < .2


@pytest.mark.parametrize("gray", [0, 255])
def test_solid_canvas_rejected(gray):
    with pytest.raises(ValueError):
        mask_from_art(np.full((100, 200, 3), gray, np.uint8))


def test_fill_preserves_hole_and_separate_dot():
    mask = np.zeros((300, 400), np.uint8)
    cv2.circle(mask, (150, 150), 90, 1, -1)
    cv2.circle(mask, (150, 150), 18, 0, -1)
    cv2.circle(mask, (340, 150), 4, 1, -1)
    raster = np.zeros_like(mask)
    for p, v, _ in trace(mask, .1, (.77, 2.)):
        for a, b, width in zip(p, p[1:], v):
            cv2.line(raster, tuple(np.rint(a).astype(int)), tuple(np.rint(b).astype(int)), 1, round(width))
    assert not raster[150, 150] and raster[150, 340]
    assert (mask & raster).sum() / (mask | raster).sum() > .90


def test_feature_tracks_dark_line_with_bounded_displacement():
    gray = np.full((100, 200), 230, np.uint8)
    gray[53:55] = 40
    points = np.array([[10, 50], [100, 50], [190, 50]], float)
    fitted = _follow(gray, points, 5.)
    assert np.all((fitted[:, 1] >= 52) & (fitted[:, 1] <= 55))
    assert np.all(np.diff(fitted[:, 0]) > 0)
