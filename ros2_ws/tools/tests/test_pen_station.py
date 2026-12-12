import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pen_station as PS  # noqa: E402

PS_CFG = yaml.safe_load((Path(__file__).resolve().parents[2] / 'config/robot.yaml').read_text())['pen_station']
G = (300.0, 200.0, 150.0)


def test_pick_goes_straight_down_grips_then_lifts():
    steps = PS.plan('pick', G, PS_CFG)
    acts = [s[0] for s in steps]
    assert acts.index('gripper') < acts.index('travel') < acts.index('slow')    # open before approaching
    moves = [s[1] for s in steps if s[0] in ('travel', 'slow', 'line')]
    assert all(m[:2] == G[:2] for m in moves)                                     # x y never change: vertical only
    assert moves[1][2] == G[2]                                                    # down to the grip pose
    assert acts.index('check_grip') == acts.index('gripper', 2) + 1               # check right after closing
    assert moves[2][2] == G[2] + PS_CFG['lift_mm']


def test_place_presses_from_place_start_and_opens_only_after_press():
    steps = PS.plan('place', G, PS_CFG)
    acts = [s[0] for s in steps]
    assert acts.index('line') < acts.index('press') < acts.index('gripper') < acts.index('release')
    line = steps[acts.index('line')][1]
    assert line == (G[0], G[1], G[2] + PS_CFG['place_start_mm'])
    assert steps[acts.index('press')][1] == (G[2],)


def test_settings_are_sane():
    assert PS_CFG['approach_mm'] > PS_CFG['lift_mm'] > PS_CFG['place_start_mm'] > PS_CFG['seat_tol_mm'] > 0
    assert 0 < PS_CFG['place_force_n'] < PS_CFG['force_limit_n']


def test_missing_pose_is_reported():
    with pytest.raises(SystemExit):
        PS.grip_xyz({'poses': {}})
