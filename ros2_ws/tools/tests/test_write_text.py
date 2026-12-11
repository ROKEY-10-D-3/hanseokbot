import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import workspace_lib as W  # noqa: E402
import write_text as T  # noqa: E402


def ws():
    f = W.frame_from_anchor((420.0, 108.0), [210, 148], 20, '+x', '-y')
    return {'workspace': {**f, 'plane': {'a': 0.0, 'b': 0.0, 'c': 30.0}}}


GLYPHS = {'ㅡ': {'s': [{'p': [[0, -880, 0], [500, -880, 55], [1000, -880, 110]]}]}}


def test_layout_top_left_and_press_mapping():
    st = T.plan_text(ws(), GLYPHS, 'ㅡㅡ', 40, 2.0, 3.6)
    assert len(st) == 2
    (x0, y0, z0, p0), _, (x2, y2, z2, p2) = st[0]
    assert (x0, y0) == pytest.approx((420.0, 108.0))          # em top-left = writing-area top-left (anchor)
    assert x2 - x0 == pytest.approx(40.0)
    assert (p0, p2) == (2.0, 3.6) and z0 == pytest.approx(28.0) and z2 == pytest.approx(26.4)
    assert st[1][0][0] == pytest.approx(460.0)                # second cell


def test_too_wide_or_unknown_char_is_rejected():
    with pytest.raises(ValueError):
        T.plan_text(ws(), GLYPHS, 'ㅡ' * 5, 40, 2.0, 3.6)
    with pytest.raises(KeyError):
        T.plan_text(ws(), GLYPHS, '가', 40, 2.0, 3.6)
