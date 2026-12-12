import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import workspace_lib as W  # noqa: E402
import write_text as T  # noqa: E402


def ws():
    f = W.frame_from_anchor((420.0, 108.0), [210, 148], 20, '+x', '-y')
    return {'workspace': {**f, 'plane': {'a': 0.0, 'b': 0.0, 'c': 30.0}}, 'pen': {'length_mm': 95.0}}


GLYPHS = {'ㅡ': {'s': [{'p': [[0, -880, 0], [500, -880, 55], [1000, -880, 110]]}]}}


def test_layout_top_left_and_press_mapping():
    st = T.plan_text(ws(), GLYPHS, 'ㅡㅡ', 40, 2.0, 3.6)
    assert len(st) == 2
    (x0, y0, z0, p0), _, (x2, y2, z2, p2) = st[0]
    assert (x0, y0) == pytest.approx((420.0, 108.0))          # em top-left = writing-area top-left (anchor)
    assert x2 - x0 == pytest.approx(40.0)
    assert (p0, p2) == (2.0, 3.6) and z0 == pytest.approx(28.0 + 95) and z2 == pytest.approx(26.4 + 95)   # TCP = fingertips, pen 95 mm below
    assert st[1][0][0] == pytest.approx(460.0)                # second cell


def test_row_col_wrap_and_space():
    cells = T.layout(ws(), 6, 40, row=1, col=3)              # 170 mm wide → 4 columns, line 46 mm
    assert [(r, c) for r, c, _, _ in cells] == [(1, 3), (1, 4), (2, 1), (2, 2), (2, 3), (2, 4)]
    assert cells[2][2:] == pytest.approx((20.0, 128.0 - 46.0))
    st = T.plan_text(ws(), GLYPHS, 'ㅡ ㅡ', 40, 2.0, 3.6, row=2, col=2)
    assert len(st) == 2                                         # the space leaves its cell empty
    assert st[0][0][:2] == pytest.approx((460.0, 108.0 - 46.0))
    assert st[1][0][0] == pytest.approx(540.0)


def test_too_wide_or_unknown_char_is_rejected():
    with pytest.raises(ValueError):
        T.plan_text(ws(), GLYPHS, 'ㅡ' * 9, 40, 2.0, 3.6)        # 2 rows × 4 columns fit in 108 mm
    with pytest.raises(ValueError):
        T.layout(ws(), 1, 40, col=5)
    with pytest.raises(KeyError):
        T.plan_text(ws(), GLYPHS, '가', 40, 2.0, 3.6)


def test_stroke_path_enters_and_leaves_in_the_air():
    st = [(100.0, 50.0, 20.0, 2.4), (100.2, 50.0, 19.8, 2.6), (110.0, 50.0, 19.5, 3.0), (110.0, 60.0, 19.6, 2.8)]
    entry, pts, exit_ = T.stroke_path(st, lead=3.0, lift=2.0)
    assert entry == pytest.approx((97.0, 50.0, 22.0))          # behind the start (first direction +x), above it
    assert exit_ == pytest.approx((110.0, 63.0, 21.6))         # past the end (last direction +y), above it
    assert pts == [p[:3] for p in st]
