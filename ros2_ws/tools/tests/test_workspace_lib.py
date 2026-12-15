import math
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import workspace_lib as W  # noqa: E402

SIZE = [210, 148]
PEN = 95.0                                                 # fingertips (TCP) → pen tip


def ws_with(right='+x', down='-y', tl=(400.0, 100.0), plane=(0.0, 0.0, 5.0)):
    f = W.frame_from_top_left(tl, SIZE, right, down)
    a, b, c = plane
    return {'workspace': {**f, 'plane': {'a': a, 'b': b, 'c': c}}, 'pen_zero': {'offset_mm': 0.5},
            'pen': {'length_mm': PEN}}


@pytest.mark.parametrize('right,down', [('+x', '-y'), ('+y', '+x'), ('-x', '+y'), ('-y', '-x')])
def test_top_left_maps_back_and_corners_follow_size(right, down):
    ws = ws_with(right, down)
    x, y = W.paper_to_base(ws, 0, SIZE[1])                 # top-left in paper coords
    assert (x, y) == pytest.approx((400.0, 100.0))
    br = W.paper_to_base(ws, SIZE[0], 0)
    assert abs(br[0] - 400) + abs(br[1] - 100) == pytest.approx(sum(SIZE))


def test_mirrored_or_parallel_axes_are_rejected():
    with pytest.raises(ValueError):
        W.frame_from_top_left((0, 0), SIZE, '+x', '+y')     # mirror image
    with pytest.raises(ValueError):
        W.frame_from_top_left((0, 0), SIZE, '+x', '-x')     # not perpendicular


def test_anchor_is_the_tl_margin_point_and_named_points_follow():
    f = W.frame_from_anchor((415.0, 85.0), SIZE, 15, '+x', '-y')
    assert f['top_left_xy'] == [400.0, 100.0]
    ws = {'workspace': {**f, 'plane': {'a': 0.0, 'b': 0.0, 'c': 2.0}}}
    ws['workspace']['points'] = W.named_points(ws)
    assert W.point(ws, 'TL') == [415.0, 85.0, 2.0]
    assert W.point(ws, 'BR') == [595.0, -33.0, 2.0]
    assert W.point(ws, 'C')[:2] == [505.0, 26.0]


def test_probe_points_inside_by_inset():
    pts = {n: (u, v) for n, u, v in W.probe_uv(SIZE, 15, W.PROBE_SETS[5])}
    assert pts['TL'] == (15, 133) and pts['BR'] == (195, 15) and pts['C'] == (105, 74)


def test_plane_from_probes_center_deviation_and_pen_z():
    ws = ws_with()
    tilt = lambda x, y: 0.002 * x - 0.001 * y + 3.0      # noqa: E731
    probes = {}
    for n, u, v in W.probe_uv(SIZE, 15, W.PROBE_SETS[5]):
        x, y = W.paper_to_base(ws, u, v)
        probes[n] = (x, y, tilt(x, y) + (0.3 if n == 'C' else 0.0))   # centre bulges 0.3 mm
    plane = W.heights_to_plane(probes)
    assert W.center_deviation(plane, probes) == pytest.approx(0.3, abs=1e-6)
    sec = {**ws['workspace'], 'plane': plane, 'center_dev_mm': W.center_deviation(plane, probes)}
    assert any('가운데' in w for w in W.check_workspace(sec))
    ws['workspace']['plane'] = W.fit_plane([probes[k] for k in ('TL', 'BL', 'BR', 'TR')])
    assert W.pen_z(ws, 500, 50, 2.0) == pytest.approx(tilt(500, 50) - 0.5 - 2.0 + PEN)


def test_one_point_update_keeps_tilt_and_shifts_height():
    old = {'a': 0.002, 'b': -0.001, 'c': 3.0, 'rms_mm': 0.01}
    new = W.heights_to_plane({'C': (500.0, 0.0, 0.002 * 500 + 3.0 + 0.4)}, old)
    assert (new['a'], new['b']) == (0.002, -0.001)
    assert new['shift_mm'] == pytest.approx(0.4)
    with pytest.raises(ValueError):
        W.heights_to_plane({'C': (0, 0, 0)})


def test_save_keeps_history(tmp_path):
    f = tmp_path / 'workspace.json'
    ws = W.empty_workspace()
    W.save(f, ws, tmp_path / 'history')
    ws['pen_zero'] = {'offset_mm': 0.3}
    W.save(f, ws, tmp_path / 'history')
    assert W.load(f)['version'] == 2
    assert len(list((tmp_path / 'history').glob('workspace_v1_*.json'))) == 1


def test_tcp_pose_adds_spacer_and_needs_length():
    assert W.tcp_pose({'tip_closed_mm': 200, 'spacer_mm': 8}) == [0.0, 0.0, 208.0, 0.0, 0.0, 0.0]
    assert W.tcp_pose({'pos': [0, 0, 150, 0, 0, 0]})[2] == 150.0
    with pytest.raises(ValueError):
        W.tcp_pose({'tip_closed_mm': None, 'spacer_mm': 8})


def test_pen_z_refuses_deeper_than_max_press():
    ws = ws_with()
    ws['pen_zero'] = {'offset_mm': 2.6, 'max_press_mm': 3.6}
    assert W.pen_z(ws, 500, 50, 1.0) == pytest.approx(5.0 - 3.6 + PEN)
    with pytest.raises(ValueError):
        W.pen_z(ws, 500, 50, 1.2)


def test_pen_z_is_fingertip_z_and_needs_pen_length():
    """One TCP (fingertips): the pen tip sits pen.length_mm below it, so the TCP goes that much higher.
    Without the length it must stop, not send the fingertips (and the pen 95 mm deeper) to the paper."""
    ws = ws_with()
    assert W.pen_z(ws, 500, 50, 0.0) - W.surface_z(ws, 500, 50) == pytest.approx(PEN - 0.5)
    ws['pen'] = {'length_mm': None}
    with pytest.raises(ValueError):
        W.pen_z(ws, 500, 50, 0.0)
    del ws['pen']
    with pytest.raises(ValueError):
        W.pen_z(ws, 500, 50, 0.0)


def test_tool_tilt_straight_down_and_pendant_example():
    assert W.tool_tilt([0, 180, 0]) == pytest.approx((0.0, 0.0), abs=1e-9)
    assert W.tool_tilt([30, -180, 30]) == pytest.approx((0.0, 0.0), abs=1e-9)   # at B=180 only A − C matters
    tilt, twist = W.tool_tilt([47.96, -176.97, 47.23])                          # pendant 2026-12-12
    assert tilt == pytest.approx(3.03, abs=1e-6)
    assert twist == pytest.approx(0.73, abs=1e-6)


def test_zero_offsets_one_pass_thin_to_thick():
    assert W.zero_offsets(-0.2, 0.2, 0.1) == [-0.2, -0.1, 0.0, 0.1, 0.2]
    assert len(W.zero_offsets(-2.0, 3.6, 0.1)) == 57
    with pytest.raises(ValueError):
        W.zero_offsets(1.0, 0.0, 0.1)


def test_zero_slots_wrap_rows_and_refuse_overflow():
    sl = W.zero_slots(SIZE, 20, 8, 20, 25)                  # 170 mm → 22 per row, 3 rows
    assert sl[0] == (0, 0, 20, 128) and sl[21][:2] == (0, 21) and sl[22] == (1, 0, 20, 98)
    assert W.zero_slots(SIZE, 20, 8, 20, 1, start=22)[0][:2] == (1, 0)
    with pytest.raises(ValueError):
        W.zero_slots(SIZE, 20, 8, 20, 67)


# ---------- 붓펜 쥔 홈 (home_pen_posj, 2026-12-15) ----------
def _fk_j4_about_x(q):
    """Toy fkin: J4 turns the straight-down tool about base X (what we expect at home), others do nothing."""
    import numpy as np
    t = math.radians(q[3])
    rx = np.array([[1, 0, 0], [0, math.cos(t), -math.sin(t)], [0, math.sin(t), math.cos(t)]])
    r = rx @ W.zyz(0, 180, 0)
    b = math.degrees(math.acos(max(-1.0, min(1.0, r[2, 2]))))
    a = math.degrees(math.atan2(r[1, 2], r[0, 2]))
    c = math.degrees(math.atan2(r[2, 1], -r[2, 0]))
    return [367.0, 7.0, 216.0, a, b, c]


def test_ori_diff_and_tilted():
    assert W.ori_diff((90, 150, 90), (0, 180, 0)) == pytest.approx(30.0, abs=1e-6)
    assert not W.tilted((90, 180, 90))          # same as 0 180 0
    assert W.tilted((90, 150, 90))


def test_home_joints_straight_or_null_is_plain_home():
    rc = {'home_posj': [0, 0, 90, 0, 90, 0], 'home_pen_posj': 'auto'}
    assert W.home_joints(rc, (0, 180, 0), None, {})[0] == [0, 0, 90, 0, 90, 0]
    rc2 = {'home_posj': [0, 0, 90, 0, 90, 0]}
    assert W.home_joints(rc2, (90, 150, 90), None, {})[0] == [0, 0, 90, 0, 90, 0]


def test_home_joints_list_used_as_is():
    rc = {'home_posj': [0, 0, 90, 0, 90, 0], 'home_pen_posj': [0, 0, 90, -30, 90, 0]}
    assert W.home_joints(rc, (90, 150, 90), None, {})[0] == [0, 0, 90, -30, 90, 0]


def test_home_joints_auto_picks_matching_wrist_joint_once():
    rc = {'home_posj': [0, 0, 90, 0, 90, 0], 'home_pen_posj': 'auto'}
    calls, cache = [], {}
    fk = lambda q: calls.append(q) or _fk_j4_about_x(q)          # noqa: E731
    q, note = W.home_joints(rc, (90, 150, 90), fk, cache)
    assert q[:3] == [0, 0, 90] and abs(q[3]) == pytest.approx(30.0) and q[4:] == [90, 0]
    assert W.ori_diff(_fk_j4_about_x(q)[3:], (90, 150, 90)) < 0.01
    assert '붓펜 쥔 홈' in note and len(calls) == 6
    assert W.home_joints(rc, (90, 150, 90), fk, cache)[0] == q and len(calls) == 6   # cached


def test_home_joints_auto_no_match_falls_back():
    rc = {'home_posj': [0, 0, 90, 0, 90, 0], 'home_pen_posj': 'auto'}
    q, note = W.home_joints(rc, (90, 150, 90), lambda j: [0, 0, 0, 0, 180, 0], {})
    assert q == [0, 0, 90, 0, 90, 0] and '경고' in note


def test_home_joints_bad_value():
    with pytest.raises(ValueError):
        W.home_joints({'home_posj': [0] * 6, 'home_pen_posj': 'yes'}, (90, 150, 90), None, {})


def test_air_raises_when_moveb_says_ok_but_did_not_move(monkeypatch):
    """12/15 가상: 컨트롤러가 moveb를 거부해도 0을 돌려줌 → 끝점에 없으면 멈춤."""
    import sys
    import types
    import dsr_robot as DR
    monkeypatch.setitem(sys.modules, 'DR_common2', types.SimpleNamespace(posb=lambda *a, **k: (a, k)))
    r = object.__new__(DR.Robot)
    r.ori, r._posx = [90.0, 150.0, 90.0], lambda *q: q
    r.D = types.SimpleNamespace(DR_LINE=0, DR_BASE=0, moveb=lambda *a, **k: 0)
    r.current = lambda: (10.0, 0.0, 70.1)
    assert r.air((0.0, 0.0, 70.0), (10.0, 0.0, 70.0), 5, 30, 100) == 0
    r.current = lambda: (0.0, 0.0, 70.0)
    with pytest.raises(RuntimeError, match='끝점에서'):
        r.air((0.0, 0.0, 70.0), (10.0, 0.0, 70.0), 5, 30, 100)
