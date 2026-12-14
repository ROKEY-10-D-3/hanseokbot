"""write_text_vtest.py: vertical-stroke test options (A cap, B smooth, D1 needle, D2 dew, D3 hook back)."""
import math
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import write_text_vtest as V  # noqa: E402

WS = {'workspace': {'origin': [0.0, 0.0], 'x_axis': [1.0, 0.0], 'rotation_deg': 0.0, 'size_mm': [210.0, 148.0],
                    'plane': {'a': 0.0, 'b': 0.0, 'c': 0.0}},
      'pen': {'length_mm': 90.0}}
OFF = -1.1
OPT = SimpleNamespace(cap_hi=1.6, cap_lo=1.2, smooth_mm=5.0, needle_mm=8.0, dew_keep=0.8, back_mm=1.5)


def stem(depths, x=50.0, y0=100.0, step=1.5):
    """A stroke going down the paper (base −y here: paper up = +y) with the given depths below first ink."""
    return [(x, y0 - k * step, 0.0, OFF + d) for k, d in enumerate(depths)]


def depths(st):
    return [round(p[3] - OFF, 3) for p in st]


@pytest.fixture(autouse=True)
def flat_paper(monkeypatch):
    """Paper right = +x, up = +y; pen_z just mirrors press (only z deltas are checked)."""
    monkeypatch.setattr(V.W, 'paper_to_base', lambda ws, u, v: (u, v))
    monkeypatch.setattr(V.W, 'pen_z', lambda ws, x, y, press: -press)


SA = [0.0, 0.77, 1.54, 1.96, 1.94, 1.93, 1.91, 1.9, 1.88, 1.87, 1.85, 1.82, 1.72, 1.45, 0.82, 0.15, 0.0]   # 사 ㅏ


def test_vertical_only_downward_and_straight():
    assert V.is_vertical(stem(SA), WS)
    assert not V.is_vertical([(0, 0, 0, 0), (10, 0, 0, 0)], WS)                 # horizontal
    assert not V.is_vertical(list(reversed(stem(SA))), WS)                      # going up
    assert not V.is_vertical([(0, 0, 0, 0), (5, -6, 0, 0)], WS)                 # diagonal (ㅅ)
    assert not V.is_vertical(stem([1, 1, 1]), WS)                               # 3 mm: too short


def test_downward_includes_the_s_strokes():
    """--scope down (기본): ㅣ 기둥, ㅅ 삐침(−28°), ㅅ 점(+49°)은 적용, ㅏ 곁획·ㅡ(90°)와 위로 가는 획은 제외."""
    assert V.is_downward(stem(SA), WS)
    assert V.is_downward([(0, 0, 0, 0), (-3, -5.5, 0, 0), (-6, -11.3, 0, 0)], WS)      # 삐침 down-left
    assert V.is_downward([(0, 0, 0, 0), (2, -2, 0, 0), (4.5, -3.9, 0, 0)], WS)          # 점 down-right, 6 mm
    assert not V.is_downward([(0, 0, 0, 0), (3.8, 0.3, 0, 0)], WS)                      # ㅏ 곁획
    assert not V.is_downward([(0, 0, 0, 0), (19, 0, 0, 0)], WS)                         # ㅡ
    assert not V.is_downward([(0, 0, 0, 0), (0, 10, 0, 0)], WS)                         # going up
    assert not V.is_downward([(0, 0, 0, 0), (2, -3, 0, 0)], WS)                         # shorter than 5 mm
    assert not V.is_vertical([(0, 0, 0, 0), (-6, -11.3, 0, 0)], WS)                     # scope v leaves ㅅ alone


def test_needle_on_a_short_stroke_uses_half_its_length():
    st = V.needle_end(stem([0.0, 0.75, 1.3, 1.73, 1.93]), OFF, 8.0)                    # 6 mm ㅅ 점
    d = depths(st)
    assert d[-1] == 0.0 and d[:3] == [0.0, 0.75, 1.3]


def test_cap_and_z_follow():
    st = V.cap_depth(stem(SA), OFF, 1.6)
    assert max(depths(st)) == 1.6 and depths(st)[:3] == SA[:3]
    # z moves up by exactly what the press lost
    a, b = stem(SA)[3], st[3]
    assert math.isclose(b[2] - a[2], a[3] - b[3])


def test_smooth_keeps_length_and_softens_the_tail():
    st = V.smooth_depth(stem(SA), OFF, 5.0)
    assert len(st) == len(SA) and [p[:2] for p in st] == [p[:2] for p in stem(SA)]
    assert depths(st)[-2] > SA[-2]                                             # tail less abrupt


def test_needle_tapers_linearly_to_zero():
    st = V.needle_end(stem(SA), OFF, 8.0)
    d = depths(st)
    assert d[-1] == 0.0 and d[:10] == SA[:10]
    tail = d[-6:]
    assert all(x >= y for x, y in zip(tail, tail[1:]))                          # never presses deeper again
    steps = [x - y for x, y in zip(tail, tail[1:])]
    assert max(steps) - min(steps) < 1e-2                                       # straight line


def test_dew_holds_depth_to_the_end():
    d = depths(V.hold_end(stem(SA), OFF, 0.8))
    assert min(d[-4:]) >= 0.8 * max(SA[10:]) - 1e-9
    assert d[:13] == SA[:13]


def test_hook_back_adds_one_point_back_up():
    st = V.hook_back(stem(SA), WS, OFF, 1.5)
    assert len(st) == len(SA) + 1
    end, back = st[-2], st[-1]
    assert back[1] > end[1]                                                     # went back up the paper
    assert math.hypot(back[0] - end[0], back[1] - end[1]) >= V.MIN_SEG_MM       # long enough for constant speed
    assert 0 < back[3] - OFF < end[3] - OFF                                     # lighter than the held end


def test_cut_end_only_for_strokes_that_end_shallow():
    """C<깊이>: 끝이 얕게 끝나는 획(ㅏ 기둥 꼬리, ㅅ 삐침)은 문턱에서 자르고 바로 위로, 깊게 끝나는 획(ㅅ 점)은 그대로."""
    st, ex = V.cut_end(stem(SA), OFF, 0.8)
    d = depths(st)
    assert ex == 0.0 and math.isclose(d[-1], 0.8, abs_tol=1e-6)
    assert d[:13] == SA[:13] and min(d) >= 0.0 and all(x >= 0.8 for x in d[3:])
    assert all(math.hypot(b[0] - a[0], b[1] - a[1]) >= V.MIN_SEG_MM - 1e-9 for a, b in zip(st[1:], st[2:]))
    dot = stem([0.0, 0.75, 1.3, 1.73, 1.93])                                           # ㅅ 점: ends deep
    assert V.cut_end(dot, OFF, 0.8) == (dot, None)
    assert V.cut_end(stem([0.0, 0.3, 0.2]), OFF, 0.8)[1] is None                       # never that deep
    assert V.cut_threshold('C0.8') == 0.8 and V.cut_threshold('C') is None and V.cut_threshold('C9') is None
    st2, ex2 = V.apply_variant(stem(SA), 'C1.2', WS, OFF, OPT)
    assert ex2 == 0.0 and len(st2) < len(SA)
    assert V.CUT_SET[:2] == ['기준', 'D2'] and len(V.CUT_SET) == 8


def test_variants_dispatch():
    for name in V.VARIANTS:
        st, ex = V.apply_variant(stem(SA), name, WS, OFF, OPT)
        assert st and (ex is None or ex == 0.0)
    assert V.apply_variant(stem(SA), 'D2', WS, OFF, OPT)[1] == 0.0
    assert depths(V.apply_variant(stem(SA), '기준', WS, OFF, OPT)[0]) == SA
    with pytest.raises(ValueError):
        V.apply_variant(stem(SA), 'X', WS, OFF, OPT)
    assert len(V.VARIANTS) == 8
