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


def test_place_goes_fast_to_cap_mouth_then_pushes_to_grip_z():
    steps = PS.plan('place', G, PS_CFG)
    acts = [s[0] for s in steps]
    i = acts.index('insert')
    start = PS.place_start(PS_CFG)
    assert start == PS_CFG['cap_depth_mm'] + PS_CFG['place_clear_mm'] == 18      # cap 15 mm (measured) + 3 mm
    assert moves(steps[:i])[-1] == (G[0], G[1], G[2] + start)
    assert steps[i][1] == G[2]                                                  # pushed down to the grip z


def test_insert_state_bottom_force_rule():
    ps, seat = PS_CFG, 150.0
    moving = [(0.0, 165.0), (0.2, 160.0), (0.4, 155.0)]
    assert PS.insert_state(moving, 2.0, seat, ps, 0.4) == 'moving'
    # reached the grip z but the force has not risen yet → keep pushing (the old rule released here)
    passing = [(0.0, 152.0), (0.2, 150.6), (0.4, 150.2)]
    assert PS.insert_state(passing, 4.0, seat, ps, 0.4) == 'moving'
    still = lambda z: [(0.0, z + 0.04), (0.2, z + 0.02), (0.4, z)]          # noqa: E731
    assert PS.insert_state(still(149.2), 15.0, seat, ps, 0.4) == 'seated'    # bottomed a bit below: pen sits lower
    # 12/14 real robot: fully seated 2.07 mm below the grip z (pen pressed up in the gripper while writing),
    # force +12.1 N → was too_deep with ±2.0; bottom force is judged first and the window below is wider
    assert PS.insert_state(still(seat - 2.07), 12.1, seat, ps, 0.4) == 'seated'
    assert PS.insert_state(still(155.0), 15.0, seat, ps, 0.4) == 'blocked'   # force up 5 mm above: cap rim
    assert PS.insert_state(still(seat + 1.9), 15.0, seat, ps, 0.4) == 'seated'
    # 12/14 2nd try: force up (18.2 N) but z still sliding down (pen slipping in the fingers) → seated at once,
    # without waiting for "stopped", so it opens before slipping past the window
    sliding = [(0.0, seat - 0.5), (0.2, seat - 1.5), (0.4, seat - 2.5)]
    assert PS.insert_state(sliding, 18.2, seat, ps, 0.4) == 'seated'
    # force up while still moving ABOVE the window (friction on the way in) → keep pushing, not blocked yet
    assert PS.insert_state([(0.0, 160.0), (0.2, 158.0), (0.4, 156.0)], 15.0, seat, ps, 0.4) == 'moving'
    below = seat - ps['seat_below_mm']
    assert PS.insert_state([(0.0, below + 0.5), (0.1, below - 0.5)], 3.0, seat, ps, 0.1) == 'too_deep'   # no force
    assert PS.insert_state(still(below - 1.0), 15.0, seat, ps, 0.4) == 'too_deep'   # bottom far below: big slip
    slow = [(0.0, 160.05), (0.6, 160.02), (1.2, 160.0)]
    assert PS.insert_state(slow, 1.0, seat, ps, 1.2) == 'stalled'


def test_place_log_csv(tmp_path):
    rows = [(0.0, 176.2, 17.83, 0.1, -0.2, -1.0, 0.5, 'moving'), (0.5, 156.0, -2.37, 0.3, 0.1, -14.0, 13.5, 'seated')]
    p = PS.write_place_log(rows, 158.37, PS_CFG, False, logdir=tmp_path)
    text = p.read_text().splitlines()
    assert p.name.startswith('place_') and '# grip_z: 158.37' in text and text[-1].endswith(',seated')
    assert PS.write_place_log([], 158.37, PS_CFG, True, logdir=tmp_path) is None


def test_insert_state_old_rule_reproduces_the_12_14_failure():
    """place --old (before/after videos) keeps the 12/13 rule: ±2 mm, too_deep checked before the bottom force."""
    ps, seat = PS_CFG, 150.0
    still = lambda z: [(0.0, z + 0.04), (0.2, z + 0.02), (0.4, z)]          # noqa: E731
    assert PS.insert_state(still(seat - 2.07), 12.1, seat, ps, 0.4, old=True) == 'too_deep'
    assert PS.insert_state(still(seat - 2.07), 12.1, seat, ps, 0.4) == 'seated'
    assert PS.insert_state(still(seat - 1.5), 15.0, seat, ps, 0.4, old=True) == 'seated'
    assert PS.insert_state(still(seat + 2.5), 15.0, seat, ps, 0.4, old=True) == 'blocked'
    assert '이전 방식' in PS.plan('place', G, ps, old=True)[3][2]


def test_settings_are_sane():
    assert PS_CFG['approach_mm'] > PS_CFG['lift_mm'] > PS.place_start(PS_CFG) > PS_CFG['seat_below_mm'] > 0
    assert 0 < PS_CFG['seat_above_mm'] <= PS_CFG['seat_below_mm'] < PS_CFG['cap_depth_mm']
    assert 0 < PS_CFG['release_force_s'] <= 1.0 and PS_CFG['place_open_wait_s'] > 0   # wrapper clamps time to 1 s
    assert PS_CFG['place_clear_mm'] > 0 and PS_CFG['seat_force_n'] < PS_CFG['place_force_n']
    assert 0 < PS_CFG['place_force_n'] < PS_CFG['force_limit_n']


def test_missing_pose_is_reported():
    with pytest.raises(SystemExit):
        PS.grip_xyz({'poses': {}})


def test_other_tcp_than_taught_is_refused():
    with pytest.raises(SystemExit):
        PS.check_tcp('GripperDA_v1', 'BrushPen')
    PS.check_tcp('GripperDA_v1', 'GripperDA_v1')
