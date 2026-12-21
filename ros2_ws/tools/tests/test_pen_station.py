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
    assert p.name.startswith('place_') and '# grip_z: 158.37' in text and text[-1].endswith(',seated,,')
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


# ---------- 꽂기 실패 패턴 모으기 (place --trial, 12/15) ----------
def _rows_rim():
    """Stopped at the cap mouth: z hardly moves, full push on the holder top, little side force."""
    return [(0.00, 124.80, 18.93, 1.8, -1.0, 2.5, 4.1, 'moving', 271.0, 228.2),
            (0.30, 124.00, 18.13, 1.0, -0.6, 20.0, 13.0, 'moving', 271.1, 228.2),
            (0.59, 123.91, 18.04, 0.95, -0.54, 21.1, 14.6, 'blocked', 271.2, 228.3)]


def test_place_log_has_xy_and_meta(tmp_path):
    p = PS.write_place_log(_rows_rim(), 105.87, PS_CFG, False, logdir=tmp_path, meta={'offset_mm': '2,0'})
    text = p.read_text().splitlines()
    assert '# offset_mm: 2,0' in text and text[text.index('t_s,z,dz,fx,fy,fz,dfz,state,x,y') + 3].endswith(',271.200,228.300')


def test_place_features_rim():
    f = PS.place_features(_rows_rim())
    assert f['travel_mm'] == pytest.approx(0.89) and f['stop_dz'] == pytest.approx(18.04)
    assert f['max_dfz'] == pytest.approx(14.6) and f['dfx_max'] == pytest.approx(0.85)
    assert f['dxy_max_mm'] == pytest.approx((0.2 ** 2 + 0.1 ** 2) ** 0.5) and f['n'] == 3


def test_trial_label_and_csv(tmp_path):
    answers = iter(['9', '2', '뚜껑 왼쪽 가장자리'])
    assert PS.ask_label(lambda _: next(answers)) == ('rim', '뚜껑 왼쪽 가장자리')     # 9 = asked again
    path = tmp_path / 'trials.csv'
    for lab, auto in (('rim', 'fail'), ('ok', 'seated'), ('wrong', 'seated')):
        PS.save_trial({'time': '2026-12-15 13:00:00', 'offset_x': 2.0, 'offset_y': 0.0, 'label': lab, 'auto': auto,
                       'reason': '막힘, 가장자리', **PS.place_features(_rows_rim())}, path)
    lines = path.read_text().splitlines()
    assert lines[0].startswith('time,log,offset_x') and len(lines) == 4 and '막힘  가장자리' in lines[1]
    import place_trials as PTR
    txt = PTR.report(PTR.read(path))
    assert '시험 3개' in txt and '자동 판정 성공인데 사람은 실패: 1개' in txt and '2.0 mm: ok 1, rim 1, wrong 1' in txt


def test_negative_offset_value_is_joined():
    j = PS.join_negative
    assert j(['place', '--offset', '-0.5,0.5', '--trial'], ('--offset',)) == ['place', '--offset=-0.5,0.5', '--trial']
    assert j(['place', '--offset', '1,-1'], ('--offset',)) == ['place', '--offset', '1,-1']
    assert j(['place', '--offset', '-.5,0'], ('--offset',)) == ['place', '--offset=-.5,0']
    assert j(['place', '--offset', '--trial'], ('--offset',)) == ['place', '--offset', '--trial']   # not a value


def test_series_picks_again_lifts_after_fail_and_stops_on_q(monkeypatch):
    """series: tries in one connection — re-pick after a try that went in, lift after a failure, Enter = auto label,
    q stops. run() is faked (no robot)."""
    import pen_state as PST
    calls, saved, flips = [], [], []
    held = {'v': 'held'}

    class St:
        ori = None

        def gap(self, pad, timeout=2.0):
            return None

        def move(self, xyz, v, a):
            calls.append(('lift', tuple(round(c, 1) for c in xyz)))

        def home(self, held=None):
            calls.append(('home',))

    outcomes = iter([True, False, True])

    def fake_run(st, steps, g, ps, old=False, pen=None):
        if steps[-1][0] == 'home' and any(s[0] == 'close' for s in steps):
            calls.append(('pick',))
            held['v'] = 'held'
            return
        ok = next(outcomes)
        calls.append(('place', tuple(round(c, 1) for c in g[:2]), ps['place_force_n'], ps['seat_force_n'],
                      any(s[0] == 'turn' for s in steps)))
        st.place_rows = [(0, 120.0, 18.0, 0, 0, 0, 0, 'moving', g[0], g[1]),
                         (1, 120.0 - (18.4 if ok else 0.5), 0, 0, 0, 0, 6, 'seated' if ok else 'stalled', g[0], g[1])]
        if ok:
            st.place_result = (True, '바닥', 7.0)
            held['v'] = 'empty'
        else:
            st.place_result = None
            raise SystemExit('꽂기 실패')

    monkeypatch.setattr(PS, 'run', fake_run)
    monkeypatch.setattr(PS, 'save_trial', lambda row, path=None: saved.append(row) or 'x.csv')
    monkeypatch.setattr(PST, 'load', lambda *a, **k: {'state': held['v'], 'time': None})
    monkeypatch.setattr(PST, 'flip_side', lambda by: flips.append(by) or {'side': 'back', 'flips': 1})
    answers = iter(['', '', 'q'])                # Enter (auto), Enter (auto), then q at the 3rd try's label
    ps = dict(PS_CFG, flip_offset_mm=[-0.5, 4.0])
    items = [('t', 0, 0, 10, True), ('t', 1, 0, 5, True), ('t', 0, 0, 10, False), ('t', 0, 1, 10, True)]
    n = PS.run_series(St(), items, [271.0, 228.2, 105.9], ps, [90.0, 150.0, 90.0], {'pad': 5.0, 'range': (6.5, 13.0)},
                      ask=lambda _: next(answers))
    assert n == 3                                               # stopped at the 3rd label (q), 4th not run
    places = [c for c in calls if c[0] == 'place']
    assert places[0][1] == (270.5, 232.2) and places[0][4]      # flip centre = taught + flip_offset_mm
    assert places[1][1] == (271.5, 232.2) and places[1][2:4] == (5.0, 3.0)   # 5 N → seat +3 N (12:20 ratio)
    assert places[2][1] == (271.0, 228.2) and not places[2][4]  # no flip: no correction, no turn
    assert ('pick',) in calls and calls.index(('pick',)) == 1   # re-pick after the 1st try went in
    assert ('lift', (271.5, 232.2, 205.9)) in calls             # failed try → straight up, still holding
    assert calls[-1] == ('home',) and flips == ['pen_station series']
    assert [r['label'] for r in saved] == ['ok', 'rim']         # Enter = auto guess from travel
    assert saved[0]['offset_x'] == -0.5 and saved[0]['offset_y'] == 4.0     # recorded from the taught position


# ---------- B 꽂기 복구 (place --recover, 12/15) ----------
RC = PS_CFG['recover']


def _push(dz, fx=0.0, fy=0.0, state='stalled'):
    """Two samples of a push: start in the air (dz +18.9), stop at dz with side force (fx, fy)."""
    return [(0.0, 168.9, 18.9, 0.1, -0.2, 0.0, 0.0, 'moving', 0.0, 0.0),
            (1.5, 150.0 + dz, dz, 0.1 + fx, -0.2 + fy, 0.0, 5.0, state, 0.0, 0.0)]


def test_recover_stage_and_side_force():
    assert PS.recover_stage(_push(18.5), RC) == 'top'          # 12/15: +18.3~18.7
    assert PS.recover_stage(_push(13.7), RC) == 'rim'          # +13.5~14.6
    assert PS.recover_stage(_push(6.0), RC) == 'in_hole'
    fx, fy = PS.side_force(_push(13.7, 0.3, 0.8))
    assert fx == pytest.approx(0.3) and fy == pytest.approx(0.8)


def T(off, stage, f=(0.0, 0.0), mode='first'):
    return {'off': off, 'stage': stage, 'f': f, 'mode': mode}


def test_next_try_rules():
    # 가장자리 + 옆 힘 → 그 방향 1 mm
    dx, dy, mode, _ = PS.next_try([T((0, 0), 'rim', (0.0, 0.8))], RC)
    assert (dx, dy, mode) == (0.0, 1.0, 'force')
    # 지나쳐서 방향이 뒤집힘 → 0.5 mm 되돌아감
    dx, dy, mode, _ = PS.next_try([T((0, 0), 'rim', (0.0, 0.8)), T((0, 1), 'rim', (0.0, -0.6), 'force')], RC)
    assert (dx, dy, mode) == (0.0, 0.5, 'force')
    # 가장자리 + 옆 힘 약함 → 1 mm 나선 (처음 +x)
    assert PS.next_try([T((0, 0), 'rim', (0.1, 0.1))], RC)[:3] == (1.0, 0.0, 'spiral')
    # 얹힘 → 1.5 mm 나선, 이어지는 나선은 같은 중심의 다음 점
    assert PS.next_try([T((0, 0), 'top', (-1.0, 0.0))], RC)[:3] == (1.5, 0.0, 'spiral')
    assert PS.next_try([T((0, 0), 'top'), T((1.5, 0), 'top', mode='spiral')], RC)[:3] == (0.0, 1.5, 'spiral')
    # 구멍에 들어갔는데 바닥 전 → 같은 자리 원래 힘, 그것도 안 되면 이 판 끝
    assert PS.next_try([T((0, 0), 'rim', (0, 0.8)), T((0, 1), 'in_hole', mode='force')], RC)[:3] == (0, 1, 'full')
    assert PS.next_try([T((0, 1), 'in_hole', mode='force'), T((0, 1), 'in_hole', mode='full')], RC) is None
    # 이전 판에서 민 자리는 나선이 건너뜀
    assert PS.next_try([T((0, 0), 'top')], RC, avoid=[(1.5, 0.0)])[:2] == (0.0, 1.5)
    # 5 mm 밖으로는 안 감: 힘 방향 걸음이 밖이면 나선, 나선도 다 밖/이미 민 자리면 None
    rc = dict(RC, max_mm=1.0)
    assert PS.next_try([T((0, 1.0), 'rim', (0, 0.8))], rc)[2] == 'spiral'
    assert PS.next_try([T((0, 0), 'top')], dict(RC, max_mm=1.0)) is None


class FakeStation:
    """Hole at HOLE (mm from the start point): pushes closer than 0.8 mm go in, 0.8~3 mm catch the rim with the side
    force pointing to the hole, farther sit on top with the side force −x (12/15 data)."""
    def __init__(self, hole, g):
        self.hole, self.g, self.ori, self.cur = hole, g, None, list(g)
        self.log, self.place_rows, self.place_result, self.place_state = [], None, None, None

    def pos(self):
        return tuple(self.cur)


def _fake_run(log):
    import math

    def run(st, steps, g, ps, old=False, pen=None):
        for act, arg, note in steps:
            if act == 'home':
                log.append(('home',))
            elif act in ('move', 'turn'):
                st.cur = list(arg[0])
                log.append((act, tuple(round(c, 2) for c in arg[0])))
            elif act == 'insert':
                dx, dy = g[0] - st.g[0], g[1] - st.g[1]
                vx, vy = st.hole[0] - dx, st.hole[1] - dy
                d = math.hypot(vx, vy)
                log.append(('push', round(dx, 2), round(dy, 2), ps['place_force_n']))
                if d < 0.8:
                    st.place_rows, st.place_result = _push(0.2, state='seated'), (True, '바닥', 6.0)
                    continue
                if d < 3.0:
                    st.place_rows, st.place_state = _push(13.7, 0.6 * vx / d, 0.6 * vy / d), 'stalled'
                else:
                    st.place_rows, st.place_state = _push(18.5, -1.0, 0.0), 'stalled'
                raise SystemExit('꽂기 실패')
    return run


def _recover(monkeypatch, hole, rc=RC):
    log, rows = [], []
    monkeypatch.setattr(PS, 'run', _fake_run(log))
    monkeypatch.setattr(PS, 'save_recover', lambda row, path=None: rows.append(row) or 'r.csv')
    g = [300.0, 200.0, 105.9]
    st = FakeStation(hole, g)
    return st, g, log, rows


def test_recovery_follows_side_force_into_the_hole(monkeypatch):
    st, g, log, rows = _recover(monkeypatch, (0.0, 2.0))       # 2 mm away: rim, force +y
    rnd, k, off = PS.place_with_recovery(st, g, PS_CFG, [90.0, 150.0, 90.0], True, None, RC)
    pushes = [c for c in log if c[0] == 'push']
    assert (rnd, k) == (1, 3) and off == (0.0, 2.0)
    assert pushes[0][3] == PS_CFG['place_force_n'] and pushes[1][3] == RC['probe_force_n']   # first normal, then 5 N
    assert [r['result'] for r in rows] == ['stalled', 'stalled', 'seated'] and rows[0]['stage'] == 'rim'
    z_safe = g[2] + PS.place_start(PS_CFG) + RC['lift_mm']
    assert ('move', (300.0, 201.0, round(z_safe, 2))) in log               # moved sideways above the cap
    assert log[-1] == ('home',)


def test_recovery_two_rounds_then_stops_holding(monkeypatch):
    st, g, log, rows = _recover(monkeypatch, (4.9, 0.0))       # far away: on top every time, 1.5 mm spiral
    with pytest.raises(SystemExit, match='2판'):
        PS.place_with_recovery(st, g, PS_CFG, [90.0, 150.0, 90.0], False, None, RC)
    pushes = [c for c in log if c[0] == 'push']
    assert len(pushes) == RC['tries'] * RC['rounds']
    r1, r2 = pushes[:RC['tries']], pushes[RC['tries']:]
    assert r1[0][1:3] == r2[0][1:3] == (0.0, 0.0)              # each round starts again at the planned point
    assert not set(p[1:3] for p in r1[1:]) & set(p[1:3] for p in r2[1:])   # round 2 skips round 1's spiral points
    homes = [i for i, c in enumerate(log) if c == ('home',)]
    assert len(homes) >= 3 and log[-1] == ('home',)            # home between rounds and at the end (pen held)
    assert [r['round'] for r in rows].count(2) == RC['tries']


def test_recovery_does_not_retry_when_pen_slid(monkeypatch):
    st, g, log, rows = _recover(monkeypatch, (0.0, 0.0))

    def run(st, steps, g, ps, old=False, pen=None):
        if any(s[0] == 'insert' for s in steps):
            st.place_rows, st.place_state = _push(-5.0, state='too_deep'), 'too_deep'
            raise SystemExit('too_deep')
    monkeypatch.setattr(PS, 'run', run)
    with pytest.raises(SystemExit, match='too_deep'):
        PS.place_with_recovery(st, g, PS_CFG, [90.0, 150.0, 90.0], False, None, RC)
    assert [r['result'] for r in rows] == ['too_deep']


def test_recover_settings_are_sane():
    assert RC['tries'] >= 1 and RC['rounds'] >= 1 and RC['enabled'] is True       # 12/15 사용자 결정: 기본 켬
    assert RC['top_dz_mm'] > RC['rim_dz_mm'] > PS_CFG['seat_above_mm']
    assert RC['step_min_mm'] <= RC['step_mm'] <= RC['max_mm'] and 5 <= RC['probe_force_n'] < PS_CFG['place_force_n']
    assert RC['lift_mm'] > 0


def test_run_home_held_follows_gripper():
    """붓펜 쥔 홈 (12/15): pick은 빈손 홈 → 닫은 뒤 쥔 홈, place는 쥔 홈 → 꽂은 뒤 빈손 홈."""
    import pen_station as PS
    homes = []

    class St:
        ori = [90.0, 150.0, 90.0]
        def home(self, held=None): homes.append(held)
        def gripper(self, close): pass
        def gap(self, pad, timeout=2.0): return 9.4
        def move(self, xyz, v, a): pass
        def where(self): return None

    ps = {'move_speed': [1, 1], 'pick_speed': [1, 1], 'approach_mm': 100, 'lift_mm': 80}
    pen = {'pad': 5.0, 'range': (6.5, 13.0)}
    saved = PS.PST.save
    PS.PST.save = lambda *a, **k: None
    real_insert = PS.place_insert
    PS.place_insert = lambda *a, **k: None
    try:
        steps = [('home', None, ''), ('open', None, ''), ('close', None, ''), ('home', None, '')]
        PS.run(St(), steps, (0.0, 0.0, 100.0), ps, pen=pen)
        assert homes == [False, True]
        homes.clear()
        steps = [('home', None, ''), ('insert', 50.0, ''), ('home', None, '')]
        PS.run(St(), steps, (0.0, 0.0, 100.0), ps, pen=pen)
        assert homes == [True, False]
    finally:
        PS.PST.save, PS.place_insert = saved, real_insert


def test_up_plan_never_opens_station(monkeypatch, capsys):
    monkeypatch.setattr(PS, 'Station', lambda *a: pytest.fail('plan opened robot'))
    monkeypatch.setattr(sys, 'argv', ['pen_station.py', 'up', '--mm', '10', '--plan'])
    PS.main()
    assert '위로 10 mm' in capsys.readouterr().out
