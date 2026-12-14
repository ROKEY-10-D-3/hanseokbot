import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lutlib import depth_for_width, grid_widths, layout, line_widths, make_lut, row_major  # noqa: E402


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


def test_sweep_layout_one_sheet_rows_are_depths_draw_by_column():
    depths = [round(0.2 * i, 1) for i in range(14)]
    (sheet,) = layout(depths, 3, 'h', 50, 8, 10, 210, 148, 20, sweep=True)
    assert len(sheet) == 42
    assert [ln['order'] for ln in sheet] == list(range(1, 43))
    assert [ln['depth'] for ln in sheet[:14]] == depths and all(ln['col'] == 1 for ln in sheet[:14])  # column 1 first
    by_index = sorted(sheet, key=lambda ln: ln['index'])
    assert [ln['depth'] for ln in by_index[:3]] == [0.0] * 3                        # scan row 1 = depth 0 × 3
    for ln in sheet:
        assert ln['index'] == (ln['row'] - 1) * 3 + ln['col']
        for x, y in (ln['start'], ln['end']):
            assert 20 - 1e-9 <= x <= 190 + 1e-9 and 20 - 1e-9 <= y <= 128 + 1e-9
    import pytest
    with pytest.raises(ValueError):
        layout(depths, 3, 'h', 90, 8, 10, 210, 148, 20, sweep=True)                 # 1 per row: does not fit


def test_grid_widths_scale_from_pitch_and_dotted_line():
    ppm, pitch = 10.0, 80                                       # 8 mm rows at 10 px/mm
    mask = np.zeros((6 * pitch, 1800), bool)
    for r in range(5):                                          # rows 1..5, widths 0.5..2.5 mm
        y, half = 60 + r * pitch, int(5 * (r + 1)) // 2
        for c in range(3):
            x0 = 100 + c * 600
            mask[y - half:y + half + 1, x0:x0 + 500] = True
    mask[55:66, 100:600] = False                                # row 1, col 1: dotted
    for x in range(100, 600, 50):
        mask[58:63, x:x + 5] = True
    found = grid_widths(mask, 5, 3, 8.0)
    by = {(m['row'], m['col']): m for m in found}
    assert abs(by[(3, 2)]['px_per_mm'] - ppm) < 0.01
    assert abs(by[(5, 3)]['width_mm'] - 2.5) < 0.11 and abs(by[(2, 1)]['width_mm'] - 1.1) < 0.11
    assert by[(1, 1)]['coverage'] < 0.2 and by[(1, 2)]['coverage'] == 1.0


def test_sweep_cols_reverse_draws_last_column_first():
    (sheet,) = layout([0, 1], 3, 'h', 50, 8, 10, 210, 148, 20, sweep=True, cols_reverse=True)
    assert [ln['col'] for ln in sheet] == [3, 3, 2, 2, 1, 1]
    assert [ln['repeat'] for ln in sheet] == [1, 1, 2, 2, 3, 3]
    assert sorted(ln['index'] for ln in sheet) == list(range(1, 7))
