"""글씨 획 멈춤 없이 잇기 (join_path.py, RealIO.write_joined, FSM 연결). 로봇 없이: 길을 따라 움직이는 가짜 로봇."""
import math
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import dsr_robot
import fsm_core as F
import join_path as J
import robot_io as R
import real_io as RIO_MOD  # noqa: E402  (2026-12-18: RealIO가 쓰는 이름은 real_io에서 갈아 끼움)


def stroke(x, y=0.0, n=10, step=1.5):
    ink = [(x + step * k, y, 0.0) for k in range(n)]
    return (x - 0.5, y, 0.5), ink, (ink[-1][0] + 0.5, y, 0.5)


FOUR = [stroke(0), stroke(0, 8), stroke(3, 8.5), stroke(30, 0)]


def test_path_spacing_limit_and_spans():
    p = J.join(FOUR, 4.0)
    assert len(p.strokes) == 4 and len(p.points) <= J.MAX_POINTS
    assert min(math.dist(a, b) for a, b in zip(p.points, p.points[1:])) >= J.MIN_STEP_MM - 1e-9
    for (a, b), s in zip(p.strokes, FOUR):
        ink = [q for q, d in zip(p.points, p.dist) if a <= d <= b]
        assert ink == s[1]                                   # 획 점은 그대로
    assert all(q[2] > 0 for q, d in zip(p.points, p.dist) if not any(a <= d <= b for a, b in p.strokes))


def test_close_strokes_do_not_turn_straight_back():
    """12/16 가상: 다음 획이 바로 옆이면 위로 갔다 그대로 내려와 알람 3213 → 묶음 전체가 4 mm/s."""
    for gap in (0.0, 0.3, 1.0, 2.0, 4.0):
        p = J.join([stroke(0), stroke(13.5 + gap, 0.0), stroke(0, 9)], 5.0)
        assert len(p.strokes) == 3 and J.sharpest(p.points) > 25, gap
        assert min(math.dist(a, b) for a, b in zip(p.points, p.points[1:])) >= J.MIN_STEP_MM - 1e-9
    back = ((0, 0, .5), [(1.5 * k, 0, 0) for k in range(6)] + [(1.5 * k, 0, 0) for k in range(4, -1, -1)], (0, 0, .5))
    assert J.join([back, stroke(20)], 5.0) is None                  # 스스로 되돌아가는 획


def test_sparse_keeps_the_line_and_its_depth():
    import numpy as np
    line = [(1.05 * k, 0.0, -1.0) for k in range(60)]
    bend = [(60 + 5 * math.sin(a), 5 - 5 * math.cos(a), -1 - .3 * a) for a in np.arange(.21, 4, .21)]
    pts = line[:58] + bend
    out = J.sparse(pts, 0.05)
    assert out[0] == pts[0] and out[-1] == pts[-1] and len(out) < 0.6 * len(pts) and set(out) <= set(pts)
    t = np.array(J.lengths(pts)); q = [pts.index(p) for p in out]
    assert np.linalg.norm(J._spline_mid(np.array(out), t[q], t) - np.array(pts), axis=1).max() <= 0.051
    assert max(b - a for a, b in zip(t[q], t[q][1:])) <= J.SPARSE_GAP_MM
    assert J.sparse(pts, 0) == pts                                  # 글씨는 그대로


def test_path_splits_and_refuses():
    assert len(J.join([stroke(0, 5 * k, 25) for k in range(6)], 4.0).strokes) < 6
    assert J.join([stroke(0)], 4.0) is None
    assert J.join([stroke(0, n=96), stroke(0, 5)], 4.0) is None       # 첫 획이 혼자 너무 김


def test_arc_leaves_and_lands_steeply():
    a = J.arc((0, 0, 0), (20, 0, 0), 4.0)
    assert math.atan2(a[0][2], a[0][0]) > math.radians(60)
    assert math.atan2(a[-1][2], 20 - a[-1][0]) > math.radians(60)
    assert max(q[2] for q in a) > 3.8


class Clock:
    t = 100.0
    def monotonic(self): return self.t
    def time(self): return self.t
    def sleep(self, s): self.t += max(s, 0.005)


class Sim:
    """amovesx로 받은 길을 속도 비율대로 따라가는 로봇. 비율은 0.35초에 걸쳐 바뀐다(가상 측정)."""
    DR_BASE, DR_MVS_VEL_CONST = 0, 1

    def __init__(self, clk):
        self.clk, self.last = clk, clk.t
        self.pos, self.path, self.s, self.target, self.rate = (0.0, 0.0, 50.0), None, 0.0, 100, 1.0
        self.log, self.calls, self.paused, self.fail_ratio, self.vel = [], [], False, None, 0

    def step(self):
        dt, self.last = self.clk.t - self.last, self.clk.t
        if self.path is None or self.paused:
            return
        lim = dt / 0.35
        self.rate += max(-lim, min(lim, self.target / 100 - self.rate))
        self.s += self.vel * self.rate * dt
        d = J.lengths(self.path)
        self.pos = J.at(self.path, d, min(self.s, d[-1]))
        self.log.append((self.pos, self.vel * self.rate))
        if self.s >= d[-1]:
            self.path = None

    def amoveb(self): ...
    def change_operation_speed(self, v):
        self.step()
        self.calls.append(('ratio', v, self.path is not None))
        if self.fail_ratio == v:
            return -1
        self.target = v
        if self.path is None:
            self.rate = v / 100
        return 0

    def amovesx(self, pts, vel, acc, ref, vel_opt):
        self.step()
        assert len(pts) <= 100
        self.path, self.s, self.vel = [self.pos] + [q[:3] for q in pts], 0.0, vel
        self.calls.append(('amovesx', len(pts)))
        return 0

    def check_motion(self):
        self.step()
        return 0 if self.path is None else 2

    def get_robot_state(self): return 1


class Bot:
    ori, AIR_MIN_ACROSS_MM, AIR_ARRIVE_MM = (0, 180, 0), 2.0, 0.5
    fz = staticmethod(lambda p: 0.0)
    def __init__(self, D): self.D = D
    def _posx(self, *a): return a
    def current(self): self.D.step(); return list(self.D.pos)
    def force_still(self): return [0.0] * 6, 0
    def force_or_nan(self): return [0, 0, self.fz(self.D.pos), 0, 0, 0]


class W:
    SPEED, JOIN_SPEED, JOIN_UP, JOIN, PORTRAIT_JOIN, safe, APPROACH = 10.0, 30.0, 4.0, True, False, 5.0, (10, 30)
    def ink_z(self, x, y): return 0.0


@pytest.fixture
def io(monkeypatch):
    clk = Clock()
    monkeypatch.setattr(RIO_MOD, 'time', clk)
    D = Sim(clk)
    io = R.RealIO(log=lambda m: D.calls.append(('log', m)))
    io.r, io.writer, io._sol_home, io.force_guard = Bot(D), W(), True, (1.2, 0.1)

    def stop():
        D.step(); D.path = None; D.calls.append(('stop',))
    io.stop_motion = stop
    io.pause_motion = lambda: (D.step(), setattr(D, 'paused', True))
    io.resume_motion = lambda: (D.step(), setattr(D, 'paused', False))

    def goto(previous, p, check, air):
        D.pos = tuple(p)
    io._approach = goto
    io._lift_up = lambda p, check: D.calls.append(('lift',))
    io.sim = D
    return io


def ok(): ...


def test_writes_all_without_stopping(io):
    done = []
    n, prev = io.write_joined(FOUR, ok, lambda: done.append(io.sim.pos))
    D = io.sim
    assert n == len(done) == 4 and D.target == 100 and D.calls[-1] == ('lift',)
    assert sum(c[0] == 'amovesx' for c in D.calls) == 1
    ink = [v for p, v in D.log if p[2] < 0.05]
    assert sum(c[0] == 'ratio' for c in D.calls) <= 2 * 4 + 1         # 오락가락하지 않음 (12/16 가상에서 102번)
    assert max(ink) <= W.SPEED * 1.05                       # 종이 위는 획 속도
    assert max(v for _, v in D.log) > 2 * W.SPEED and min(v for _, v in D.log) > 5
    assert [round(p[1], 1) for p in done] == pytest.approx([0, 8, 8.5, 0], abs=2.0)
    assert prev[2] == J.join(FOUR, 4.0).points[-1]


def _run_expect(io, exc, check=ok, strokes=FOUR):
    done = []
    with pytest.raises(exc) as e:
        io.write_joined(strokes, check, lambda: done.append(1))
    return done, e.value


def test_stop_halts_before_speeding_up(io):
    def check():
        if len(io.sim.log) > 300:
            raise F.StopRequested()
    _run_expect(io, F.StopRequested, check)
    c = io.sim.calls
    assert c[-2:] == [('stop',), ('ratio', 100, False)] or c[-1] == ('stop',) and io.sim.target == 100
    assert all(not moving for k, v, moving in [x for x in c[c.index(('stop',)):] if x[0] == 'ratio'])


def test_pause_time_is_not_counted(io):
    state = {'n': 0}
    def check():
        state['n'] += 1
        if state['n'] == 150:
            io.pause_motion(); io.sim.clk.t += 500; io.resume_motion()
    assert io.write_joined(FOUR, check, ok)[0] == 4


def test_ratio_failure_stops(io):
    real = io.sim.change_operation_speed
    def flaky(v):                                            # 빨라진 뒤 다시 못 늦춤 → 종이에 닿기 전에 정지
        if v < 100 and io.sim.path is not None and any(x[:2] == ('ratio', 100) for x in io.sim.calls):
            io.sim.calls.append(('ratio', v, True)); return -1
        return real(v)
    io.sim.change_operation_speed = flaky
    done, e = _run_expect(io, F.RobotFault)
    assert ('stop',) in io.sim.calls and len(done) == 1 and io.sim.pos[2] > 0.5


def test_off_path_stops(io):
    real, bad = io.r.current, {'on': False}
    def cur():
        p = real()
        return [p[0], p[1], p[2] + 3] if len(io.sim.log) > 100 else p
    io.r.current = cur
    done, e = _run_expect(io, F.RobotFault)
    assert e.code == 'E9' and not e.can_move and ('stop',) in io.sim.calls


def test_overpress_is_e5_and_can_lift(io, monkeypatch):
    monkeypatch.setattr(dsr_robot, 'time', io.sim.clk, raising=False)
    io.r.fz = lambda p: 3.0 if p[1] > 7.9 and p[2] < 0.05 else 0.0
    done, e = _run_expect(io, F.RobotFault)
    assert e.code == 'E5' and e.can_move and len(done) == 1


def test_rejected_command_is_found(io):
    io.sim.amovesx = lambda *a, **k: 0                       # 성공이라고 하지만 안 움직임
    done, e = _run_expect(io, F.RobotFault)
    assert '출발하지 않음' in e.msg and not done


def test_stopped_midway_is_not_counted_as_done(io):
    def check():
        if len(io.sim.log) == 100:
            io.sim.path = None                               # 펜던트 등 밖에서 멈춤
    done, e = _run_expect(io, F.RobotFault, check)
    assert len(done) < 4


def test_comm_lost_then_reconnect_stops_first(io):
    def check():
        if len(io.sim.log) > 100:
            raise F.CommLost('끊김')
    _run_expect(io, F.CommLost, check)
    io.sim.calls.clear()
    io.write_joined(FOUR, ok, ok)
    assert [c[0] for c in io.sim.calls[:2]] == ['stop', 'ratio'] and io.sim.calls[1][1] == 100


def test_join_only_for_text_and_when_on(io):
    assert io.join_for('text') and not io.join_for('portrait')
    io.writer.JOIN, io.writer.PORTRAIT_JOIN = False, True                # 그림은 portrait_join이 따로
    assert not io.join_for('text') and io.join_for('portrait')


def _drawn(s, speed, air=(5.0, 30.0, 100.0)):
    p = R.SpeedPath(s)
    p.speed, p.air = speed, air
    return p


def test_portrait_uses_its_own_speed_and_splits_where_speed_changes(io):
    s = [_drawn(k, 16.0) for k in FOUR[:3]] + [_drawn(FOUR[3], 8.0)]
    done = []
    n, prev = io.write_joined(s, ok, lambda: done.append(1))
    D = io.sim
    assert n == len(done) == 3 and D.target == 100 and D.calls[-1] != ('lift',)      # 남은 획이 있어 안 듦
    assert 15 < max(v for p, v in D.log if p[2] < 0.05) <= 16.8
    assert max(p[2] for p, _ in D.log) > 4.8                                          # 그림 쪽 드는 높이
    assert io.write_joined(s[3:], ok, ok, previous=prev)[0] == 0                      # 혼자 남은 획은 하나씩


def test_write_text_uses_the_same_joined_code(io, monkeypatch):
    """write_text.py --text-join: 로봇 객체만 넘기면 노드와 같은 write_joined로 끝까지 씀."""
    from types import SimpleNamespace
    import write_text_tilt as WT
    for k in ('_approach', '_lift_up'):
        monkeypatch.setattr(R.RealIO, k, lambda self, *a, _f=getattr(io, k): _f(*a))
    monkeypatch.setattr(WT, 'time', io.sim.clk)
    io.r.stop_motion, io.r.pen_check = io.stop_motion, lambda where: None
    a = SimpleNamespace(speed=10.0, acc=100.0, approach_speed=10.0, approach_acc=30.0, text_join_speed=30.0,
                        text_join_up_mm=4.0, force_guard=True, force_limit=1.2, force_hold=0.1)
    WT.write_joined(io.r, a, 5.0, lambda x, y: 0.0, FOUR)
    c = io.sim.calls
    assert c[0] == ('ratio', 100, False) and sum(x[0] == 'amovesx' for x in c) == 1 and c[-1] == ('lift',)
    assert max(v for p, v in io.sim.log if p[2] < 0.05) <= 10.5


def test_portrait_cli_uses_node_join_and_reports_progress(io, monkeypatch):
    import draw_portrait as DP
    w, robot = io.writer, io.r
    w.cfg, w.grip, w.FORCE_LIMIT = {}, {'ori': []}, 1.2
    w.PORTRAIT_JOIN, w.PORTRAIT_SMOOTH = True, True
    robot.D.amovel = lambda: None
    robot.stop_motion, robot.pen_check = io.stop_motion, lambda where: None
    robot.home = lambda: io.sim.calls.append(('home',))
    robot.close = lambda: io.sim.calls.append(('closed',))
    monkeypatch.setattr(DP.T, 'open_robot', lambda *a: robot)
    monkeypatch.setattr(RIO_MOD, 'RealIO', lambda: io)
    drawing = F.Plan('', [(str(i), [_drawn(s, 16.)]) for i, s in enumerate(FOUR)], kind='portrait')
    assert DP.batch_counts([g[0] for _, g in drawing.chars], w) == (1, 0)
    DP.run_cli(w, drawing, 0.)
    assert sum(c[0] == 'amovesx' for c in io.sim.calls) == 1
    assert io.sim.calls[-3:] == [('lift',), ('home',), ('closed',)]
    assert io.sim.target == 100


def test_join_force_log_records_air_and_paper(io, monkeypatch, tmp_path):
    """E5 한계 재검증(12/20): 이어 쓰기 중 힘을 기록. 감시와 같은 값, 종이 근처·공중을 나눠 요약. 동작은 그대로."""
    import write_text_tilt as WT
    io.r.fz = staticmethod(lambda p: 0.8 if p[2] < 0.05 else 0.3)       # 종이에서 +0.8, 공중 +0.3 (기준 0)
    io.force_log = []
    n, _ = io.write_joined(FOUR, ok, ok)
    rows = io.force_log
    assert n == 4 and rows and len(rows[0]) == len(WT.JOIN_FORCE_COLS)
    s = WT.summarize_join_force(rows)
    assert s['종이 근처']['max'] == pytest.approx(0.8) and s['공중']['max'] <= 0.8
    assert {r[4] for r in rows} == {0, 1}
    monkeypatch.setattr(WT, 'ROOT', tmp_path)
    from types import SimpleNamespace
    WT.save_join_force(SimpleNamespace(text='가', speed=10.0, hover_mm=0.0, force_guard=False, force_limit=1.2,
                                       force_hold=0.1), rows)
    out = list((tmp_path / 'ros2_ws/logs').glob('write_join_*_force.csv'))
    assert len(out) == 1 and out[0].read_text(encoding='utf-8').count('\n') == len(rows) + 5


def test_join_force_log_off_by_default_changes_nothing(io):
    assert io.force_log is None
    io.write_joined(FOUR, ok, ok)
    assert io.force_log is None
