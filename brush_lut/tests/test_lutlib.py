import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lutlib import depth_for_width, layout, line_widths, make_lut, row_major  # noqa: E402


def test_layout_fits_paper_and_counts():
    depths, reps = [0, .5, 1, 1.5, 2, 2.5, 3, 3.5, 4], 3
    for d in ('h', 'v'):
        sheets = layout(depths, reps, d, 100, 15, 20, 297, 210, 15)
        lines = [ln for s in sheets for ln in s]
        assert len(lines) == len(depths) * reps
        for ln in lines:
            for x, y in (ln['start'], ln['end']):
                assert 15 - 1e-9 <= x <= 297 - 15 + 1e-9 and 15 - 1e-9 <= y <= 210 - 15 + 1e-9
            length = np.hypot(ln['end'][0] - ln['start'][0], ln['end'][1] - ln['start'][1])
            assert abs(length - 100) < 1e-9
        if d == 'v':
            assert all(ln['end'][1] < ln['start'][1] for ln in lines)  # top to bottom


def test_line_widths_on_synthetic_scan():
    ppm = 10.0  # 10 px per mm
    mask = np.zeros((400, 1200), bool)
    for row, w_px in enumerate([11, 21, 31]):  # 1.1, 2.1, 3.1 mm
        y = 60 + row * 140
        mask[y - w_px // 2:y + w_px // 2 + 1, 100:1100] = True
    found = row_major(line_widths(mask, ppm), row_tol_px=50)
    assert [round(m['width_mm'], 1) for m in found] == [1.1, 2.1, 3.1]
    assert all(abs(m['length_mm'] - 100) < 1 for m in found)


def test_lut_inverse_lookup():
    rows = [{'dir': 'h', 'depth': d, 'width_mm': w} for d, w in [(0, 1.0), (1, 2.0), (1, 2.2), (2, 4.0)]]
    lut = make_lut(rows)
    assert lut['h'][1] == (1, 2.1, 0.10000000000000009, 2) or abs(lut['h'][1][1] - 2.1) < 1e-9
    assert abs(depth_for_width(lut['h'], 3.05) - 1.5) < 1e-9
    assert depth_for_width(lut['h'], 10) == 2  # clamped


def test_layout_reverse_directions_same_places_backwards():
    for d in ('h', 'v'):
        fwd = [ln for s in layout([0, 1], 2, d, 90, 10, 20, 210, 148, 20) for ln in s]
        rev = [ln for s in layout([0, 1], 2, d + 'r', 90, 10, 20, 210, 148, 20) for ln in s]
        assert [(ln['start'], ln['end']) for ln in rev] == [(ln['end'], ln['start']) for ln in fwd]
        assert all(ln['dir'] == d + 'r' for ln in rev)
