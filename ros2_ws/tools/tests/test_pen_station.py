import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pen_station as PS  # noqa: E402

PS_CFG = yaml.safe_load((Path(__file__).resolve().parents[2] / 'config/robot.yaml').read_text())['pen_station']
G = (300.0, 200.0, 150.0)


def moves(steps):
    return [s[1][0] for s in steps if s[0] == 'move']


def test_pick_goes_straight_down_grips_then_lifts():
    steps = PS.plan('pick', G, PS_CFG)
    acts = [s[0] for s in steps]
    assert acts.index('open') < acts.index('move') < acts.index('close')
    m = moves(steps)
    assert all(p[:2] == G[:2] for p in m)                                     # x y never change: vertical only
    assert [p[2] for p in m] == [G[2] + PS_CFG['approach_mm'], G[2], G[2] + PS_CFG['lift_mm'],
                                 G[2] + PS_CFG['approach_mm']]
    close_i = acts.index('close')
    assert moves(steps[:close_i])[-1] == G                                    # gripper closes only at the grip pose


def test_place_inserts_from_place_start():
    steps = PS.plan('place', G, PS_CFG)
    acts = [s[0] for s in steps]
    i = acts.index('insert')
    assert moves(steps[:i])[-1] == (G[0], G[1], G[2] + PS_CFG['place_start_mm'])
    assert steps[i][1] == G[2]


def test_insert_steps_go_down_to_target_without_overshoot():
    zs = PS.insert_steps(180.0, 151.0, 0.5)
    assert zs[0] == 179.5 and zs[-1] == 151.0 and min(zs) == 151.0
    assert PS.insert_steps(151.2, 151.0, 0.5) == [151.0]


def test_settings_are_sane():
    assert PS_CFG['approach_mm'] > PS_CFG['lift_mm'] > PS_CFG['place_start_mm'] > PS_CFG['seat_tol_mm'] > 0
    assert 0 < PS_CFG['place_force_n'] < PS_CFG['force_limit_n']
    assert 0 < PS_CFG['step_mm'] <= 1.0


def test_missing_pose_is_reported():
    with pytest.raises(SystemExit):
        PS.grip_xyz({'poses': {}})


def test_other_tcp_than_taught_is_refused():
    with pytest.raises(SystemExit):
        PS.check_tcp('GripperDA_v1', 'BrushPen')
    PS.check_tcp('GripperDA_v1', 'GripperDA_v1')
