"""Tilted grip, the only grip (2026-12-15 default, straight grip option removed 12/18): robot.yaml tilt_grip + workspace_lib grip helpers."""
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import workspace_lib as W  # noqa: E402
import write_text_tilt as T  # noqa: E402

CFG = yaml.safe_load((Path(__file__).resolve().parents[2] / 'config/robot.yaml').read_text())


def ws(**pen):
    return {'pen': {'length_mm': 89.7, **pen}, 'poses': {'pen_holder': {'posx': [271.0, 228.2, 158.37, 0, 180, 0]}},
            'pen_zero': {'offset_mm': -1.1}}


def test_tilt_is_the_only_grip():
    g = W.grip(CFG)
    assert g['mode'] == 'tilt' and g['ori'] == [90.0, 150.0, 90.0] and g['grip_z'] == pytest.approx(105.87)
    assert W.grip(CFG, tilt=20)['ori'] == [90.0, 160.0, 90.0]
    assert W.grip({**CFG, 'tilt_grip': {**CFG['tilt_grip'], 'default': False}})['mode'] == 'tilt'   # old key ignored
    for bad in (0, 60):                                                                 # no straight-down fallback
        with pytest.raises(ValueError):
            W.grip(CFG, tilt=bad)
    with pytest.raises(TypeError):
        W.grip(CFG, vertical=True)


def test_length_computed_until_measured_with_the_same_grip():
    g = W.grip(CFG)
    L, src = W.grip_length(ws(), g)
    assert src == 'computed' and L == pytest.approx(105.87 - (158.37 - 89.7))           # 37.2: holder tip 68.67
    m = ws(tilt={'length_mm': 36.4, 'tilt_deg': 30.0, 'grip_z_mm': 105.87})
    assert W.grip_length(m, g) == (36.4, 'measured')
    assert W.grip_length(m, W.grip(CFG, grip_z=110.0))[1] == 'computed'                # other grip z → not that one
    with pytest.raises(ValueError):
        W.grip_length(ws(), W.grip(CFG, grip_z=80.0))                                   # 11 mm below the fingers


def test_setup_grip_swaps_only_the_length_and_warns():
    w2, g, L, msg = W.setup_grip(ws(), CFG)
    assert w2['pen']['length_mm'] == pytest.approx(L) and ws()['pen']['length_mm'] == 89.7   # original untouched
    assert any('아직 안 잼' in m for m in msg) and any('0점' in m for m in msg)            # computed + vertical zero
    z = {**ws(tilt={'length_mm': 37.0, 'tilt_deg': 30.0, 'grip_z_mm': 105.87}), 'pen_zero': {'offset_mm': -1, 'grip': 'tilt'}}
    assert not any('경고' in m for m in W.setup_grip(z, CFG)[3])
    # fingertip z uses the tilted length, not the raw pen.length_mm (12/18: draw_portrait moved with the raw one)
    plane = {'workspace': {'plane': {'a': 0.0, 'b': 0.0, 'c': 30.0}}}
    assert W.pen_z({**w2, **plane, 'pen_zero': None}, 0, 0, 0.0) == pytest.approx(30.0 + L)
    old = {**ws(tilt={'length_mm': 37.0, 'tilt_deg': 30.0, 'grip_z_mm': 105.87}), 'pen_zero': {'offset_mm': -1, 'grip': 'vertical'}}
    assert any('예전 방식' in m for m in W.setup_grip(old, CFG)[3])                       # old straight-grip zero → warn


def test_write_text_needle_and_reverse_back_from_the_tilt_script():
    st = [(0.0, -1.5 * k, 0.0, -1.1 + d) for k, d in enumerate([0, 0.8, 1.5, 1.9, 1.9, 1.9, 1.9, 1.9, 1.8, 1.4, 0.8, 0.1])]
    n = T.needle_end(st, -1.1, 8.0)
    assert round(n[-1][3] + 1.1, 6) == 0.0 and len(n) == len(st)
    out, d = T.reverse_back(st, {'workspace': {'plane': {'a': 0, 'b': 0, 'c': 0}}, 'pen': {'length_mm': 37.2}},
                            -1.1, width=1.6)
    assert d == pytest.approx(0.8) and out[1][1] > st[0][1]                             # B is behind the start
