"""robot_io 시험 (로봇 없이): 경로 계산이 write_text와 같은지, 획 폴링이 정지·보호정지를 잡는지, 감시 판정.
실제 DSR 호출·서비스 이름·힘 판정은 실기 확인 필요."""
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import fsm_core as F  # noqa: E402
import robot_io as R  # noqa: E402
import real_io as RIO_MOD  # noqa: E402  (2026-12-18: RealIO가 쓰는 이름은 real_io에서 갈아 끼움)
import write_text as WT  # noqa: E402


@pytest.fixture(scope='module')
def writer():
    cfg, ws = R.load_setup()
    ws = {k: v for k, v in ws.items() if k not in ('pens', 'pen_type')}   # 붓펜 종류와 상관없이 robot.yaml 측정표로 (12/18)
    return R.Writer(cfg, ws)


def test_plan_groups_by_char_and_matches_write_text(writer):
    p = writer.plan('사랑해 대한민국')
    assert [c for c, _ in p.chars] == list('사랑해대한민국')
    # write_text main과 같은 계산(글자 전체 한 번에)과 획 수·첫 점이 같아야 함
    places, _ = WT.center_places(writer.ws, '사랑해 대한민국', writer.cell, writer.line)
    flat = WT.plan_text(writer.ws, writer.glyphs, '사랑해 대한민국', writer.cell, writer.pmin, writer.pmax,
                        press=writer.press, places=places)
    ours = [s for _, sts in p.chars for s in sts]
    assert len(ours) == len(flat)
    n_up = 0
    for (entry, pts, exit_), st in zip(ours, flat):
        st = WT.resample(st, 1.5)                          # write_text main 순서: 재분할 → 세로획 끝처리 → 시작 경사
        if WT.vertical_stroke(st, writer.ws):              # 12/15 기본 D1 현침 8 mm (움직이며 들기, 보통 이탈)
            st, n_up = WT.needle_end(st, writer.offset, 8.0), n_up + 1
        slope = WT.slope_for(st, 0.5, 1.0)                 # 닫힌 획(ㅇ)만 1.0 (12/15)
        ref = WT.stroke_path(WT.start_slope(st, writer.offset, slope), 0.5, 0.5, ink_z=writer.ink_z)
        assert pts == ref[1] and entry == ref[0] and exit_ == ref[2]
    assert n_up > 0                                        # ㅏ·ㅣ 기둥 같은 세로획이 있어야 함


def test_end_hold_default_matches_cli():
    import re
    src = (Path(WT.__file__)).read_text()
    m = re.search(r"'--end-hold', type=float, default=([0-9.]+)", src)
    assert m and float(m.group(1)) == R.Writer.END_HOLD
    assert re.search(r"'--end', choices=\('hold', 'needle', 'off'\), default='needle'", src)  # 12/15 D2 → D1 기본
    assert R.Writer.END == 'needle'
    m = re.search(r"'--needle-mm', type=float, default=([0-9.]+)", src)
    assert m and float(m.group(1)) == R.Writer.NEEDLE
    assert re.search(r"'--reverse-mm', type=float, default=0\.0", src)                      # 역입 기본 끔
    for k, v in (('speed', R.Writer.SPEED), ('acc', R.Writer.ACC), ('lead-mm', R.Writer.LEAD),
                 ('start-slope', R.Writer.SLOPE), ('resample', R.Writer.RESAMPLE),
                 ('approach-speed', R.Writer.APPROACH[0]), ('approach-acc', R.Writer.APPROACH[1]),
                 ('warmup-mm', R.Writer.WARM['length']), ('warmup-depth', R.Writer.WARM['depth']),
                 ('warmup-n', R.Writer.WARM['n'])):
        m = re.search(rf"'--{k}', type=(?:float|int), default=([0-9.]+)", src)
        assert m and float(m.group(1)) == v, k
    assert re.search(r"'--warmup-top-mm', type=float, default=None", src)


def test_writer_uses_default_grip_like_write_text(writer):
    import workspace_lib as W
    cfg, ws = R.load_setup()
    ws_g, gp, L, _ = W.setup_grip(ws, cfg)                 # write_text main과 같은 호출
    assert writer.grip == gp and writer.ws['pen']['length_mm'] == L
    assert gp['mode'] == 'tilt' and gp['ori'] == [90.0, 180.0 - cfg['tilt_grip']['tilt_deg'], 90.0]


def test_plan_rejects(writer):
    with pytest.raises(F.Reject):
        writer.plan('★')                                   # 글자 데이터에 없는 글자
    with pytest.raises(F.Reject):
        writer.plan('가나다라마바사아자차카타파하가나다라마')   # 18칸 넘음


def test_margin_check_rejects(writer, monkeypatch):
    monkeypatch.setattr(WT, 'ink_outside', lambda *a, **k: [('글자', 1, 10.0, 10.0, 0.4)])
    with pytest.raises(F.Reject) as e:
        writer.plan('봇')
    assert '여백 침범' in str(e.value)


def test_warmup_off_by_default(writer):                     # 12/15 사용자: 쓰기 전 한일자 선 빼기 (options.json warmup 기본 false)
    writer.plan('봇')
    assert writer.warmup_path() == [] and '꺼짐' in writer.warm_note


def test_warmup_inside_writing_area(writer):
    import workspace_lib as W
    cfg, ws = R.load_setup()
    cfg = {**cfg, 'warmup_pad': {'u_left_mm': None}}           # 연습지 없을 때 (예전 방식)
    writer = R.Writer(cfg, ws, glyphs=writer.glyphs, opts={'warmup': True})
    writer.plan('봇')
    w = writer.warmup_path()
    assert len(w) == 1 and len(w[0]) == 3
    u0, v0, u1, v1 = W.writing_area(writer.ws)
    for x, y, z in w[0][1]:
        u, v = W.base_to_paper(writer.ws, x, y)
        assert u0 - 1e-6 <= u <= u1 + 1e-6 and v0 - 1e-6 <= v <= v1 + 1e-6


def portrait_job(writer, strokes=None):
    w = writer.ws['workspace']
    (pw, ph), m = w['size_mm'], w['margin_mm']
    strokes = strokes or [[[m + 10, m + 10, 0.5], [m + 40, m + 10, 1.0], [m + 70, m + 20, 2.0]],
                          [[m + 20, m + 50, 1.2], [m + 20, m + 80, 1.2]]]
    cells = [{'ch': '봇', 'x': pw - m - 30, 'y': ph - m - 30, 'size': 15.0}]
    return {'paper': {'w': pw, 'h': ph, 'margin': m}, 'portrait': {'strokes': strokes},
            'name': {'text': '봇', 'cells': cells}, 'total': len(strokes) + len(cells)}


def test_plan_portrait_groups_by_progress(writer):         # 12/15: 노드의 붓 초상화 = draw_portrait.plan + 기울여 잡은 ws
    import draw_portrait as DP
    job = portrait_job(writer)
    p = writer.plan_portrait(job)
    assert p.kind == 'portrait' and p.marks == [1, 2, 3] and p.total == 3
    steps = DP.plan(job, writer.ws, writer.cfg, glyphs=writer.glyphs)
    assert p.n_strokes == len(steps)                       # 조각 수 그대로, 진행률 지점에서만 묶음이 끊김
    for _, sts in p.chars:
        for entry, pts, exit_ in sts:
            assert entry[2] > pts[0][2] and exit_[2] > pts[-1][2]   # 위에서 내려와 그리고 들어 올림


def test_plan_portrait_rejects(writer):
    w = writer.ws['workspace']
    with pytest.raises(F.Reject):                           # 여백 밖 점
        writer.plan_portrait(portrait_job(writer, [[[1, 1, 1.0], [5, 5, 1.0]]]))
    bad = portrait_job(writer)
    bad['name']['cells'][0]['ch'] = '★'
    with pytest.raises(F.Reject):                           # 글자 데이터에 없는 이름 글자
        writer.plan_portrait(bad)
    bad = portrait_job(writer)
    bad['paper']['w'] = w['size_mm'][0] + 50
    with pytest.raises(F.Reject):                           # 보정한 종이와 크기가 다름
        writer.plan_portrait(bad)


class FakeD:
    DR_BASE, DR_MVS_VEL_CONST, DR_MV_MOD_REL = 0, 1, 1

    def __init__(self, motion, state=1):
        self.motion = list(motion)
        self.state = state
        self.calls = []

    on_move = None

    def amovesx(self, chunk, **kw):
        self.calls.append(('amovesx', len(chunk)))
        if self.on_move:
            self.on_move(chunk[-1][:3])
        return 0

    def check_motion(self):
        return self.motion.pop(0) if self.motion else 0

    def get_robot_state(self):
        return self.state

    def get_current_solution_space(self):
        self.calls.append('sol')
        return 2

    joints = -1                                             # get_current_posj 반환 (-1 = 실패, DSR_ROBOT2.py)

    def get_current_posj(self):
        return self.joints

    def movel(self, *a, **kw):
        self.calls.append('movel')
        return 0


class FakeRobot:
    ori = (0, 180, 0)

    def __init__(self, D):
        self.D = D
        self.lines = []
        self.pos = (0.0, 0.0, 0.0)
        self.off = None                                     # (몇 번째 이동, 실제로 간 곳): 이상 이동 흉내
        D.on_move = self._moved

    def _moved(self, p):
        n = len(self.lines) + sum(1 for c in self.D.calls if isinstance(c, tuple))
        self.pos = tuple(p)
        if self.off and self.off[0] == n:
            self.pos = self.off[1]

    def _posx(self, *a):
        return a

    def line(self, *a, **kw):
        self.lines.append(a)
        self._moved(a[:3])

    def travel(self, *a):
        self.lines.append(('travel',) + a)
        self._moved(a[:3])

    def current(self):
        return list(self.pos)


def real_io(D, writer):
    io = R.RealIO(log=lambda m: None)
    io.r, io.writer = FakeRobot(D), writer
    io._srv = {}
    io.stop_motion = lambda: D.calls.append('stop')
    io._sol_home = True
    return io


class FakeSt:
    HOME = [0.0, 0.0, 90.0, 0.0, 90.0, 0.0]

    def __init__(self, D):
        self.D = D

    def home(self, held=None):
        self.D.calls.append('home')

    def home_joints(self, held):
        return list(self.HOME)


def test_home_reports_error_when_stopped_on_the_way(writer):
    # 12/15 가상 QA: 관리자 정지로 홈 이동 중간에 멈춰도 movej가 돌아와 '홈 도착'·IDLE로 보고했음
    D = FakeD([])
    io = real_io(D, writer)
    io.st, io.lift_if_touching, io.pen_in_hand = FakeSt(D), (lambda: None), (lambda: False)
    io.robot_state_fault = lambda: None
    D.joints = [0.0, 0.0, 90.0, 0.0, 90.0, 0.0]
    io.home(lambda: None)                                   # 홈 관절이면 통과
    D.joints = [0.0, 12.0, 80.0, 0.0, 90.0, 0.0]
    with pytest.raises(F.RobotFault) as e:
        io.home(lambda: None)
    assert e.value.code == 'E9' and not e.value.can_move and 'stop' in D.calls
    D.joints = -1                                           # 관절을 못 읽으면 확인만 건너뜀
    io.home(lambda: None)


def test_lift_reports_error_when_stopped_short(writer):
    # 12/15 가상 QA: 100 mm 올리는 중 정지로 7 mm에서 멈췄는데 '100 mm 올림'·IDLE로 보고했음
    D = FakeD([])
    io = real_io(D, writer)
    io.ps = {'pick_speed': (10, 10)}
    io.robot_state_fault = lambda: None
    io._ret = lambda r, what: None
    io.r.pos = (0.0, 0.0, 300.0)
    D.movel = lambda *a, **kw: setattr(io.r, 'pos', (0.0, 0.0, 400.0)) or 0
    io.lift(100, lambda: None)                              # 다 올라갔으면 통과
    D.movel = lambda *a, **kw: setattr(io.r, 'pos', (0.0, 0.0, 407.0)) or 0
    with pytest.raises(F.RobotFault) as e:
        io.lift(100, lambda: None)
    assert '위로 올리기' in e.value.msg and not e.value.can_move
    io.writer = type('Wr', (), {'safe': 10.0, 'ink_z': staticmethod(lambda x, y: 0.0)})()
    D.movel = lambda *a, **kw: 0                            # 이미 높아 못 올라감 (안 움직임) → 오류 아님, 안내
    assert '더 올리지 않음' in io.lift(100, lambda: None)


def test_spline_polls_until_idle(writer):
    D = FakeD([2, 2, 2, 0])
    io = real_io(D, writer)
    n = []
    io._spline([(0, 0, 0), (1, 0, 0), (2, 0, 0)], lambda: n.append(1))
    assert D.calls == [('amovesx', 3)] and len(n) >= 4


def test_spline_protective_stop_is_not_done(writer):        # 인계 4절: 보호정지를 '끝남'으로 보지 않음
    D = FakeD([2, 0], state=5)
    io = real_io(D, writer)
    with pytest.raises(F.RobotFault) as e:
        io._spline([(0, 0, 0), (1, 0, 0)], lambda: None)
    assert e.value.code == 'E4' and e.value.can_move is False


def test_spline_emergency_stop(writer):
    D = FakeD([0], state=6)
    with pytest.raises(F.RobotFault) as e:
        real_io(D, writer)._spline([(0, 0, 0), (1, 0, 0)], lambda: None)
    assert e.value.code == 'E16'


def test_spline_stop_flag_breaks_polling(writer):
    D = FakeD([2] * 1000)
    io = real_io(D, writer)
    k = []

    def check():
        k.append(1)
        if len(k) > 3:
            raise F.StopRequested()
    with pytest.raises(F.StopRequested):
        io._spline([(0, 0, 0), (1, 0, 0)], check)


def test_write_stroke_order(writer):
    D = FakeD([2, 0])
    io = real_io(D, writer)
    io.write_stroke(((0, 0, 1), [(0, 0, 0), (1, 0, 0)], (2, 0, 1)), lambda: None)
    r = io.r
    assert r.lines[0][0] == 'travel' and r.lines[1] == (0, 0, 1) and r.lines[-1][:2] == (2, 0)


def test_write_dot_presses_straight_down(writer):           # 12/16 초상화 얼굴 점: 스플라인 없이 눌렀다 들기
    D = FakeD([])
    io = real_io(D, writer)
    io.write_stroke(((5, 5, 1), [(5, 5, 0)], (5, 5, 1)), lambda: None)
    assert not any(isinstance(c, tuple) for c in D.calls)      # amovesx 없음
    assert [p[:3] for p in io.r.lines[1:4]] == [(5, 5, 1), (5, 5, 0), (5, 5, 1)]


def test_external_stop_mid_move_is_caught(writer):
    # 2차 QA: 노드 밖에서 move_stop → movel이 예외 없이 일찍 돌아옴 → 다음 획을 쓰러 가면 안 됨
    D = FakeD([2, 0])
    io = real_io(D, writer)
    io.r.off = (1, (0.0, 0.0, 30.0))                        # 두 번째 이동(내리기)이 공중에서 멈춤
    with pytest.raises(F.RobotFault) as e:
        io.write_stroke(((0, 0, 1), [(0, 0, 0), (1, 0, 0)], (2, 0, 1)), lambda: None)
    assert e.value.code == 'E9' and e.value.can_move is False and 'stop' in D.calls
    assert ('amovesx', 3) not in D.calls                    # 스플라인을 보내지 않음


def test_runaway_on_lift_is_caught(writer):
    # 2차 QA: 획 끝 들기 movel에서 J1 속도·특이점 알람으로 엉뚱한 곳에 멈춤 → 바로 ERROR
    D = FakeD([2, 0])
    io = real_io(D, writer)
    io.r.off = (4, (180.0, 15.0, 40.0))
    with pytest.raises(F.RobotFault) as e:
        io.write_stroke(((0, 0, 1), [(0, 0, 0), (1, 0, 0)], (2, 0, 1)), lambda: None)
    assert e.value.can_move is False and '획 끝 들기' in str(e.value)


def test_first_stroke_after_connect_goes_home_and_reads_arm_config(writer):
    # PR #20 가상 QA 2-5: pen_station 홈이 sol을 안 고쳐서 접속 때 자세로 movejx → 팔 뒤집힘·특이점
    D = FakeD([2, 0])
    io = real_io(D, writer)
    io._sol_home, io.st, io.r.sol = False, FakeSt(D), 0
    io.lift_if_touching = lambda: None
    io.write_stroke(((0, 0, 1), [(0, 0, 0), (1, 0, 0)], (2, 0, 1)), lambda: None)
    assert D.calls[:2] == ['home', 'sol'] and io.r.sol == 2 and io._sol_home
    assert io.r.lines[0][0] == 'travel'


def test_station_home_step_refreshes_arm_config(writer):
    D = FakeD([])
    io = real_io(D, writer)
    io._sol_home, io.st, io.r.sol, io.ps = False, FakeSt(D), 0, {'move_speed': 1, 'pick_speed': 1}
    io._move_steps([('home', None, '홈')], lambda: None)
    assert D.calls == ['home', 'sol'] and io.r.sol == 2 and io._sol_home


class W:
    def __init__(self, w):
        self.w = w

    def width(self):
        return self.w


def test_pen_in_hand_from_width():
    io = R.RealIO(log=lambda m: None, watcher=W(None))
    io.pad = 5.0
    assert io.pen_in_hand() is None
    io.watcher = W(2.7 + 10)        # 빈손으로 닫음 2.7 mm
    assert io.pen_in_hand() is False
    io.watcher = W(10.0 + 10)       # 펜 쥠 (지름 확인 필요)
    assert io.pen_in_hand() is True
    io.watcher = W(52.1 + 10)       # 열림
    assert io.pen_in_hand() is False


class FakeFSM:
    def __init__(self):
        self.pen_at = F.PenAt.HAND
        self.pen_dropped = False
        self.faults = []

    def raise_fault(self, f):
        self.faults.append(f)


def test_watcher_drop():
    w = R.Watcher.__new__(R.Watcher)
    w.drop_mm, w.held_gap, w.fsm = 1.5, 10.0, FakeFSM()
    w.check_drop(10.0 + 10 - 1.0)                          # 1 mm 줄어듦: 낙하 아님
    assert w.fsm.faults == []
    w.check_drop(10.0 + 10 - 3.0, now=0.0)                 # 처음 본 값: 아직 아님 (0.3초 이어져야)
    assert w.fsm.faults == []
    w.check_drop(10.0 + 10 - 3.0, now=0.4)
    assert [f.code for f in w.fsm.faults] == ['E6'] and w.held_gap is None
    w.check_drop(0)                                        # 한 번만
    assert len(w.fsm.faults) == 1


def test_joint_to_width_matches_gripper_py():
    src = (Path(__file__).resolve().parents[1] / 'gripper.py').read_text()     # gripper.py는 rclpy를 import해서 글로 비교
    assert '0.108505, 0.055, 1.41371, 0.76794, -0.0144' in src
    assert abs(R.Watcher.joint_to_width(0.0) - 2 * 1000 * (0.055 * __import__('math').cos(0.76794) - 0.0144
                                                            + 0.108505 * __import__('math').cos(1.41371))) < 1e-9


# ---------------------------------------------------------------- 옵션 파일·다시 읽기 (12/15: PyQt에서 저장하면 다음 글씨부터)

def test_writer_reads_options(writer):
    """options.json 값이 노드 계획에 들어간다 (속도·재분할·끝처리·시작 경사·깊이·칸)"""
    cfg, ws = R.load_setup()
    w = R.Writer(cfg, ws, glyphs=writer.glyphs, opts={'speed': 8.0, 'acc': 150.0, 'resample': 2.0, 'end_hold': 0.0,
                                                       'depth_min': 0.2, 'cell_mm': 28.0, 'warmup_depth': 1.2})
    assert (w.SPEED, w.ACC, w.RESAMPLE, w.END_HOLD) == (8.0, 150.0, 2.0, 0.0)
    assert w.pmin == pytest.approx(writer.offset + 0.2) and w.cell == 28.0 and w.WARM['depth'] == 1.2
    assert R.Writer.SPEED == 6.0                               # 클래스 기본값(= CLI 기본값)은 그대로
    p = w.plan('사랑')
    st = WT.resample(WT.plan_text(w.ws, w.glyphs, '사', 28.0, w.pmin, w.pmax, press=w.press,
                                  places=[p_ for p_ in WT.center_places(w.ws, '사랑', 28.0, w.line)[0][:1]])[0], 2.0)
    ref = WT.stroke_path(WT.start_slope(st, w.offset, 0.5), 0.5, 0.5, ink_z=w.ink_z)
    assert p.chars[0][1][0] == ref                             # end_hold 0 = 세로획 끝처리 끔


def test_writer_no_slope_uses_lift_like_write_text(writer):
    """시작 경사 0이면 write_text처럼 닿기 없이 획 첫·끝 점 위 lift_mm"""
    cfg, ws = R.load_setup()
    w = R.Writer(cfg, ws, glyphs=writer.glyphs, opts={'start_slope': 0.0, 'lift_mm': 4.0, 'end_hold': 0.0})
    p = w.plan('가')
    st = WT.resample(WT.plan_text(w.ws, w.glyphs, '가', w.cell, w.pmin, w.pmax, press=w.press,
                                  places=WT.center_places(w.ws, '가', w.cell, w.line)[0])[0], 1.5)
    assert p.chars[0][1][0] == WT.stroke_path(st, 0.5, 4.0)


def test_writer_bad_depth_rejected(writer):
    cfg, ws = R.load_setup()
    with pytest.raises(F.RobotFault):
        R.Writer(cfg, ws, glyphs=writer.glyphs, opts={'depth_min': 1.5, 'depth_max': 1.0})


def _io_with(writer, logs):
    io = R.RealIO(log=logs.append)
    io.writer = writer
    return io


def test_reload_applies_new_options_next_plan(writer, monkeypatch):
    logs = []
    io = _io_with(writer, logs)
    monkeypatch.setattr(RIO_MOD, 'load_opts', lambda log=print: {'speed': 9.0})
    io.plan('가')
    assert io.writer.SPEED == 9.0 and io.writer is not writer
    assert any('speed=9.0' in m for m in logs)


def test_reload_applies_new_pen_zero(writer, monkeypatch):
    """붓 0점(오프셋)은 잡는 높이와 상관없어 바로 적용"""
    cfg, ws = R.load_setup()
    ws2 = {**ws, 'pen_zero': {**ws['pen_zero'], 'offset_mm': ws['pen_zero']['offset_mm'] - 0.1}}
    monkeypatch.setattr(RIO_MOD, 'load_setup', lambda: (cfg, ws2))
    monkeypatch.setattr(RIO_MOD, 'load_opts', lambda log=print: {})
    io = _io_with(writer, [])
    io.plan('가')
    assert io.writer.offset == pytest.approx(writer.offset - 0.1)


def test_reload_keeps_old_when_grip_changes(writer, monkeypatch):
    """잡는 기울기·높이(robot.yaml tilt_grip)가 바뀌면 펜 집기·로봇 자세가 노드 시작 때 정해져 있어 바로 적용하지 않음"""
    logs = []
    cfg, ws = R.load_setup()
    tg = cfg.get('tilt_grip') or {}
    cfg2 = {**cfg, 'tilt_grip': {**tg, 'tilt_deg': float(tg.get('tilt_deg', 30.0)) - 5.0}}
    monkeypatch.setattr(RIO_MOD, 'load_setup', lambda: (cfg2, ws))
    io = _io_with(writer, logs)
    io.plan('가')
    assert io.writer is writer and any('다시 켜야' in m for m in logs)


def test_reload_keeps_old_on_broken_files(writer, monkeypatch):
    logs = []
    def boom():
        raise ValueError('workspace.json 깨짐')
    monkeypatch.setattr(RIO_MOD, 'load_setup', boom)
    io = _io_with(writer, logs)
    assert io.plan('가').text == '가' and io.writer is writer and any('예전 값' in m for m in logs)


class AsyncD(FakeD):
    """amovel·amovejx가 있는 래퍼: 이동 중 위치를 path(진행 비율 → 위치)로 흉내."""

    def __init__(self, path, polls=5, state=1):
        super().__init__([], state)
        self.path, self.polls, self.k, self.n = path, polls, 0, None

    def amovel(self, pose, **kw):
        self.calls.append(('amovel', tuple(pose[:3])))
        self.k, self.n = 0, self.polls
        return 0

    def amovejx(self, pose, **kw):
        self.calls.append(('amovejx', tuple(pose[:3])))
        self.k, self.n = 0, self.polls
        return 0

    def check_motion(self):
        return 2 if self.n and self.k < self.n else 0


class AsyncRobot(FakeRobot):
    speeds = {'fine_l': [50, 100], 'travel_j': [30, 60]}
    sol = 2

    def current(self):
        D = self.D
        if D.n:
            D.k += 1
            return list(D.path(min(D.k / D.n, 1.0), D.calls[-1][1]))
        return list(self.pos)


def async_io(path, writer, **kw):
    D = AsyncD(path, **kw)
    io = real_io(D, writer)
    io.r = AsyncRobot(D)
    return io, D


def test_watched_move_ok(writer):                            # 6차 QA: 이동을 비동기로 보내고 지켜봄
    io, D = async_io(lambda t, goal: [t * g for g in goal], writer)
    io._watched('line', (0.0, 0.0, 30.0), lambda: None, '획 끝 들기', vel=20, acc=40)
    assert D.calls[0] == ('amovel', (0.0, 0.0, 30.0)) and 'stop' not in D.calls


def test_watched_move_off_path_stops_at_once(writer):        # 3210 J1 속도: 직선 이동 중 옆으로 튐 → 끝나기 전에 멈춤
    io, D = async_io(lambda t, goal: [t * goal[0] + (40.0 if t >= 0.4 else 0.0), 0.0, t * goal[2]], writer, polls=50)
    with pytest.raises(F.RobotFault) as e:
        io._watched('line', (0.0, 0.0, 30.0), lambda: None, '획 끝 들기')
    assert e.value.can_move is False and '벗어나' in e.value.msg and 'stop' in D.calls
    assert D.k <= 21                                         # 50번 중 20번째쯤(벗어난 바로 그때) 멈춤, 끝까지 안 기다림


def test_watched_travel_allows_joint_curve(writer):          # 공중 이동(movejx)은 직선이 아니어도 됨
    io, D = async_io(lambda t, goal: [t * goal[0], 30.0 * (1 - abs(2 * t - 1)), t * goal[2]], writer)
    io._watched('travel', (100.0, 0.0, 50.0), lambda: None, '공중 이동')
    assert D.calls[0][0] == 'amovejx' and 'stop' not in D.calls


def test_watched_stop_request_during_move(writer):
    io, D = async_io(lambda t, goal: [t * g for g in goal], writer, polls=100)
    with pytest.raises(F.StopRequested):
        io._watched('line', (0.0, 0.0, 30.0), lambda: (_ for _ in ()).throw(F.StopRequested()) if D.k > 3 else None,
                    '내리기')


def test_off_segment():
    assert R._off_segment((5, 3, 0), (0, 0, 0), (10, 0, 0)) == pytest.approx(3)
    assert R._off_segment((-4, 3, 0), (0, 0, 0), (10, 0, 0)) == pytest.approx(5)


# ------------------------------------------------ main #31 (예외 처리·write_text_tilt·돌려 꽂기)에 맞춤
def test_writer_uses_measured_tilt_calibration(writer):      # 12/15 실측: 기울여 잡은 붓펜 39.56 mm, 0점 −0.6 mm (grip tilt)
    cfg, ws = R.load_setup()
    t = (ws.get('pen') or {}).get('tilt') or {}
    if t.get('length_mm') is None or (ws.get('pen_zero') or {}).get('grip') != 'tilt':
        pytest.skip('이 저장소의 workspace.json에 기울여 잡기 실측값 없음')
    assert writer.ws['pen']['length_mm'] == t['length_mm']
    assert writer.offset == ws['pen_zero']['offset_mm']
    assert not [m for m in writer.grip_msgs if m.startswith('경고')]   # 길이·0점 경고 없음 (실측)


def test_pen_in_hand_uses_record_when_width_unknown():      # pen_state 기록 (pen_station·write_text_tilt와 같음)
    import pen_state as PST
    io = R.RealIO(log=lambda m: None, watcher=W(None))
    io.pad = 5.0
    assert io.pen_in_hand() is None                         # 기록 없음 → 모름
    PST.save('held', 'test')
    assert io.pen_in_hand() is True
    PST.save('empty', 'test')
    assert io.pen_in_hand() is False
    io.watcher = W(9.4 + 10)                                # 폭을 읽으면 폭이 이김 (기울여 잡은 붓펜 9.4 mm)
    assert io.pen_in_hand() is True
    io.watcher = W(5.0 + 10)                                # 붓펜 범위(6.5~13) 밖
    assert io.pen_in_hand() is False


def test_after_close_checks_pen_range_and_records():
    import pen_state as PST
    io = R.RealIO(log=lambda m: None, watcher=W(2.7 + 10))
    io.pad = 5.0
    with pytest.raises(F.NoPen):
        io._after_close()
    assert PST.load()['state'] == 'empty'
    io.watcher = W(9.4 + 10)
    io._after_close()
    assert PST.load()['state'] == 'held' and io.watcher.held_gap == pytest.approx(9.4)


def test_watcher_out_of_pen_range_is_drop():                 # #31 pen_state.dropped: 붓펜 범위 밖이면 빠짐
    import pen_state as PST
    w = R.Watcher.__new__(R.Watcher)
    w.drop_mm, w.held_gap, w.fsm, w.pen_range = 5.0, 9.4, FakeFSM(), (6.5, 13.0)
    w.check_drop(14.0 + 10, now=0.0)                        # 열림 쪽으로 범위 밖
    w.check_drop(14.0 + 10, now=0.4)
    assert [f.code for f in w.fsm.faults] == ['E6'] and PST.load()['state'] == 'empty'


class ForceD(FakeD):
    def __init__(self, fz):
        super().__init__([2] * 50)
        self.fz = list(fz)


class ForceRobot(FakeRobot):
    def force_or_nan(self):
        return [0.0, 0.0, self.D.fz.pop(0) if self.D.fz else 0.0, 0, 0, 0]

    def force_still(self):
        return [0.0, 0.0, 0.0], 0.01


def test_spline_force_guard_e5(writer):                      # E5 과도한 누름: write_text_tilt와 같은 ForceGuard
    from dsr_robot import ForceGuard
    D = ForceD([0.2] * 3 + [2.0] * 20)
    io = real_io(D, writer)
    io.r = ForceRobot(D)
    with pytest.raises(F.RobotFault) as e:
        io._spline([(0, 0, 0), (1, 0, 0)], lambda: None, ForceGuard(0.0, 1.2, 0.05, '획'))
    assert e.value.code == 'E5' and e.value.can_move is True and 'stop' in D.calls


def test_write_stroke_guard_only_on_strokes(writer):         # 길들이기 선은 감시 안 함, 획은 진입점에서 기준 힘
    D = FakeD([2, 0] * 4)
    io = real_io(D, writer)
    io.r = ForceRobot(D)
    io.force_guard = (1.2, 0.1)
    seen = []
    orig = io._spline
    io._spline = lambda pts, check, guard=None, speed=None: (seen.append(guard), orig(pts, check))[1]
    st = ((0, 0, 1), [(0, 0, 0), (1, 0, 0)], (2, 0, 1))
    io.write_stroke(st, lambda: None)
    io.write_stroke(st, lambda: None, guard=False)
    assert seen[0] is not None and seen[0].limit == 1.2 and seen[1] is None


def test_place_flips_like_pen_station(writer, monkeypatch):  # #31: place 돌려 꽂기 기본 (robot.yaml flip_on_place)
    import pen_station as PS
    import pen_state as PST
    D = FakeD([])
    io = real_io(D, writer)
    cfg, _ = R.load_setup()
    io.PS, io.ps, io.grip_xyz = PS, dict(cfg['pen_station']), [500.0, 0.0, 105.87]
    io.ps['recover'] = {'enabled': False}
    io.cfg = {'robot': {'orientation': [90.0, 150.0, 90.0]}}
    moves = []

    class St:
        ori = [90.0, 150.0, 90.0]
        def home(self, held=None): moves.append(('home',))
        def gripper(self, close): moves.append(('grip', close))
        def move(self, xyz, v, a): moves.append(('move', tuple(xyz), tuple(self.ori)))
    io.st = St()
    io._arrived = lambda *a: None
    io._home_sol = lambda: None
    monkeypatch.setattr(PS, 'place_insert', lambda st, z, ps, old=False, record=False: moves.append(('insert', record)))
    io.ps['flip_on_place'] = True
    msg = io.place(lambda: None)
    turned = [m for m in moves if m[0] == 'move' and m[2] != (90.0, 150.0, 90.0)]
    fo = io.ps.get('flip_offset_mm') or (0, 0)
    assert turned and msg.startswith('돌려') and ('insert', True) in moves
    assert turned[-1][1][:2] == pytest.approx((500.0 + fo[0], 0.0 + fo[1]))
    assert io.st.ori == [90.0, 150.0, 90.0] and PST.load_side()['side'] == 'back'


# ------------------------------------------------ 세로획 끝처리 (12/15 D2 → D1 기본, options.json end·needle_mm)
def test_writer_end_modes_from_options(writer):
    import write_text as WT
    cfg, ws = R.load_setup()
    ws = writer.ws                                              # 같은 측정표 (붓펜 종류 빼고, 12/18)
    st = WT.resample(WT.plan_text(writer.ws, writer.glyphs, '가', writer.cell, writer.pmin, writer.pmax,
                                  press=writer.press, places=WT.center_places(writer.ws, '가', writer.cell, writer.line)[0])[1], 1.5)
    assert WT.vertical_stroke(st, writer.ws)                    # '가'의 ㅏ 기둥
    for end, ref_st, exit_lead in (('needle', WT.needle_end(st, writer.offset, 5.0), None),
                                   ('hold', WT.hold_end(st, writer.offset, 0.8), 0.0),
                                   ('off', st, None)):
        w = R.Writer(cfg, ws, glyphs=writer.glyphs, opts={'end': end, 'needle_mm': 5.0})
        ref = WT.stroke_path(WT.start_slope(ref_st, w.offset, 0.5), 0.5, 0.5, ink_z=w.ink_z, exit_lead=exit_lead)
        assert w.plan('가').chars[0][1][1] == ref, end


def test_watcher_ignores_one_noisy_sample():               # 12/15: 폭 한 번 튄 값으로 E6 안 냄
    w = R.Watcher.__new__(R.Watcher)
    w.drop_mm, w.held_gap, w.fsm, w.pen_range = 1.5, 9.4, FakeFSM(), (6.5, 13.0)
    w.check_drop(2.0 + 10, now=0.0)                         # 튐
    w.check_drop(9.4 + 10, now=0.05)                        # 바로 정상
    w.check_drop(2.0 + 10, now=0.5)                         # 다시 튐: 새로 셈
    assert w.fsm.faults == []


def test_realio_grip_is_callable():                         # 12/15: self.grip(목록)이 grip()을 덮어써 'list' object is not callable
    io = R.RealIO(log=lambda m: None)
    io.grip_xyz = [500.0, 0.0, 105.0]
    assert callable(io.grip)


def test_place_pauses_drop_watch():                         # 12/15: 꽂을 때 그리퍼를 여니 꽂혀 있는데 '붓펜 낙하'로 뜸
    import pen_state as PST
    seen = []

    class St:
        ori = [0, 0, 0]

    io = R.RealIO(log=lambda m: None, watcher=W(9.4 + 10))
    io.watcher.held_gap = 9.4
    io.st, io.cfg, io.grip_xyz = St(), {'robot': {'orientation': [0, 0, 0]}}, [500.0, 0.0, 105.0]
    io.ps = {'flip_on_place': False, 'recover': {'enabled': False}}

    class PS:
        @staticmethod
        def plan(step, g, ps, flip=None):
            return []

    io.PS = PS
    io._move_steps = lambda steps, check: seen.append(io.watcher.held_gap)
    io.place(lambda: None)
    assert seen == [None] and io.watcher.held_gap is None

    PST.save('held', 'test')                                # 꽂기 실패: 아직 쥠 → 감시 다시 켬
    io.watcher.held_gap = 9.4

    def fail(steps, check):
        raise F.PlaceFailed('걸림')
    io._move_steps = fail
    with pytest.raises(F.PlaceFailed):
        io.place(lambda: None)
    assert io.watcher.held_gap == 9.4


def test_watcher_small_shift_in_range_is_not_drop():         # 12/15: 쥔 채 폭이 1.5 mm 넘게 줄어도 붓펜 범위 안이면 낙하 아님
    w = R.Watcher.__new__(R.Watcher)
    w.drop_mm, w.held_gap, w.fsm, w.pen_range = 1.5, 9.4, FakeFSM(), (6.5, 13.0)
    w.check_drop(7.0 + 10, now=0.0)
    w.check_drop(7.0 + 10, now=1.0)
    assert w.fsm.faults == []


def test_admin_grip_open_stops_drop_watch_and_records_empty():
    import pen_state as PST
    seen = []

    class St:
        def gripper(self, close):
            seen.append(io.watcher.held_gap)

    io = R.RealIO(log=lambda m: None, watcher=W(52.0 + 10))
    io.watcher.held_gap = 9.4
    io.st = St()
    PST.save('held', 'test')
    io.grip(False)
    assert seen == [None] and PST.load()['state'] == 'empty'


def test_portrait_preview_matches_robot_plan(writer):        # 12/15: 화면 미리보기 = 로봇이 그릴 먹 (측정표 폭, 이름 획)
    cells = [{'ch': '봇', 'x': 165.0, 'y': 60.0, 'size': 20.0}]
    job = {'paper': {'w': 210, 'h': 148}, 'portrait': {'strokes': [[[60, 50, 0.6], [80, 70, 2.0], [90, 72, 1.0]]]},
           'name': {'cells': cells}, 'total': 2}
    pv = writer.portrait_preview(job)
    assert len(pv) == 2                                      # 초상화 획 1 + 이름 글자 1 = 진행률 칸 수
    xs = [p for st in pv[0] for p in st]
    assert xs[0][2] == 0.0 and max(p[2] for p in xs) <= 2.02  # 닿기 전 폭 0, 측정표 최대 폭 이하
    assert abs(xs[0][0] - 60) < 0.5 and abs(xs[0][1] - 50) < 0.5   # 종이 좌표로 되돌아옴


def test_text_preview_strokes_match_plan(writer):          # 12/15: 작성 중 화면 획 단위 = 로봇 계획 획 수와 같음
    pv = writer.text_preview('한 봇')
    plan = writer.plan('한 봇')
    assert len(pv) == len(plan.chars) == 2                   # 공백 뺀 글자
    assert [len(c) for c in pv] == [len(s) for _, s in plan.chars]   # robot_detail 획 번호와 맞음
    pts = [p for c in pv for st in c for p in st]
    assert all(0 <= p[0] <= 210 and 0 <= p[1] <= 148 for p in pts)
    assert max(p[2] for p in pts) > 0.5
    t = writer.stroke_timing()                               # 화면이 긋는 중인 획을 그려 나갈 어림 시간
    assert t['speed'] == writer.SPEED and t['pre_s'] > 0 and t['post_s'] > 0


def test_warmup_on_practice_pad(writer, tmp_path, monkeypatch):
    """연습지 (robot.yaml warmup_pad, 12/15): 길들이기 선은 본 종이 왼쪽 연습지의 왼쪽 위, 종이 밖."""
    import workspace_lib as W
    import write_text_tilt as T
    monkeypatch.setattr(T, 'PAD_STATE', tmp_path / 'pad.json')
    monkeypatch.setattr(T.pad_warmup, '__defaults__', (1, True, tmp_path / 'pad.json'))
    cfg, ws = R.load_setup()
    cfg = {**cfg, 'warmup_pad': {'u_left_mm': -210, 'v_top_mm': 148, 'inset_mm': 15, 'max_u_mm': 100,
                                 'rows': 8, 'pitch_mm': 5}}
    writer = R.Writer(cfg, ws, glyphs=writer.glyphs, opts={'warmup': True})
    writer.plan('봇')
    w = writer.warmup_path()
    assert len(w) == 1 and '연습지' in writer.warm_note
    for x, y, z in w[0][1]:
        u, v = W.base_to_paper(writer.ws, x, y)
        assert -210 + 15 - 1e-6 <= u <= -210 + 100 and v <= 148 - 15 + 1e-6


@pytest.mark.parametrize('case', ['ok', 'reject', 'short', 'deviation', 'stop', 'bad_status'])
def test_smooth_air_between_strokes(writer, monkeypatch, case):
    from types import SimpleNamespace
    from dsr_robot import Robot
    monkeypatch.setitem(sys.modules, 'DR_common2', SimpleNamespace(posb=lambda kind, p, radius: (p, radius)))
    d = FakeD([2, 0, -1 if case == 'bad_status' else 2, 0, 2, 0])
    io = real_io(d, writer)
    d.DR_LINE, d.DR_BASE = 1, 0
    io.r.air_segments = Robot.air_segments.__get__(io.r)
    io.r.AIR_ARRIVE_MM, io.r.AIR_MIN_ACROSS_MM = Robot.AIR_ARRIVE_MM, Robot.AIR_MIN_ACROSS_MM
    first = ((0, 0, 1), [(1, 0, 0)], (2, 0, 1))
    second = ((12, 0, 1), [(13, 0, 0)], (14, 0, 1))
    io.write_stroke(first, lambda: None, lift=False)
    assert io.r.pos == first[2]
    sent = []

    def air(segments, **kw):
        sent.append(segments)
        io.r.pos = {'short': (11, 0, 1), 'deviation': (12, 20, 1)}.get(case, second[0])
        return -1 if case == 'reject' else 0

    def check():
        if sent and case == 'stop':
            raise F.StopRequested()

    d.amoveb = air
    if case == 'ok':
        io.write_stroke(second, check, previous=first)
        assert io.r.pos == (14, 0, 1 + writer.safe)
        assert len(io.r.lines) == 3
    else:
        with pytest.raises(F.RobotFault) as exc:
            io.write_stroke(second, check, previous=first)
        assert not exc.value.can_move
        if case == 'stop':
            assert isinstance(exc.value, F.StopRequested)  # FSM._to_error가 stop_motion을 호출
        else:
            assert 'stop' in d.calls
        assert d.calls.count(('amovesx', 2)) == 1
    assert [p[:3] for p, radius in sent[0]] == [(2, 0, 1 + writer.safe), (12, 0, 1 + writer.safe), second[0]]


def test_stop_between_spline_chunks_blocks_final_point(writer):
    d = FakeD([2, 0])
    io = real_io(d, writer)

    def check():
        if not d.motion:
            raise F.StopRequested()

    with pytest.raises(F.StopRequested):
        io._spline([(i, 0, 0) for i in range(101)], check)
    assert not io.r.lines and d.calls == [('amovesx', 100)]


def test_portrait_speed_only_for_drawing(writer):         # 12/16: 그림 획만 따로, 이름 글자는 글씨 속도
    R = sys.modules[type(writer).__module__]
    w = R.Writer(writer.cfg, writer.ws, glyphs=writer.glyphs, opts={'speed': 6.0, 'portrait_speed': 12.0})
    job = portrait_job(w, [[[80, 60, 1.0], [95, 60, 1.0]], [[80, 70, 1.0], [95, 70, 1.0]]])
    groups = w.plan_portrait(job).chars
    assert {p.speed for _, sts in groups[:2] for p in sts} == {12.0}
    assert {p.speed for _, sts in groups[2:] for p in sts} <= {None} and len(groups) > 2
    assert R.Writer(writer.cfg, writer.ws, glyphs=writer.glyphs, opts={'speed': 7.0}).PORTRAIT_SPEED == 7.0     # 비우면 글씨와 같음


def _air_io(writer, monkeypatch, motion):
    from types import SimpleNamespace
    from dsr_robot import Robot
    monkeypatch.setitem(sys.modules, 'DR_common2', SimpleNamespace(posb=lambda kind, p, radius: (p, radius)))
    d = FakeD(motion)
    io = real_io(d, writer)
    d.DR_LINE, d.DR_BASE = 1, 0
    io.r.air_segments = Robot.air_segments.__get__(io.r)
    io.r.AIR_ARRIVE_MM, io.r.AIR_MIN_ACROSS_MM = Robot.AIR_ARRIVE_MM, Robot.AIR_MIN_ACROSS_MM
    return d, io


def test_air_blend_radius_fits_short_hops(writer, monkeypatch):
    # 12/16 실기 '응우엔' 8획: 옆 거리 3.99 mm에 반지름 2.0 → 알람 1205로 거부. 반지름 < 이웃 직선의 절반이어야 함
    _, io = _air_io(writer, monkeypatch, [])
    for across in (2.0, 3.0, 3.99, 4.0, 4.5, 30.0):
        segs, _ = io.r.air_segments((0, 0, 1), (across, 0, 1), 5.0)
        assert 0 < max(r for _, r in segs) < min(across, 5.0) / 2
    assert io.r.air_segments((0, 0, 1), (30.0, 0, 1), 5.0)[0][0][1] == 2.0      # 넉넉하면 그대로 2 mm


def test_air_refused_move_is_noticed_quickly(writer, monkeypatch):
    d, io = _air_io(writer, monkeypatch, [])                  # check_motion이 계속 0 = 출발 안 함
    io.NO_START_S = 0.1
    io.r.pos = (0.0, 0.0, 1.0)
    d.amoveb = lambda segs, **kw: 0                            # 거부했는데 성공을 돌려줌
    t0 = time.monotonic()
    with pytest.raises(F.RobotFault) as e:
        io._smooth_transfer((0, 0, 1), (20, 0, 1), lambda: None)
    assert '출발하지 않음' in e.value.msg and not e.value.can_move and time.monotonic() - t0 < 1.0


def test_air_next_stroke_very_near_uses_plain_moves(writer, monkeypatch):
    d, io = _air_io(writer, monkeypatch, [2, 0] * 6)
    d.amoveb = lambda *a, **kw: pytest.fail('가까운 획은 둥근 이동을 쓰지 않음')
    io.r.pos = (2.0, 0.0, 1.0)
    io.write_stroke(((3, 0, 1), [(4, 0, 0)], (5, 0, 1)), lambda: None, previous=((0, 0, 1), [(1, 0, 0)], (2, 0, 1)))
    assert io.r.lines[0][:3] == (2, 0, 1 + writer.safe)        # 먼저 위로


def _pw(writer, **opts):
    return R.Writer(writer.cfg, writer.ws, glyphs=writer.glyphs, opts=opts)


def test_portrait_air_options_default_off(writer):         # 12/16: 켜지 않으면 예전 이동 그대로
    job = portrait_job(writer)
    assert all(p.air is None for _, sts in writer.plan_portrait(job).chars for p in sts)
    w = _pw(writer, portrait_smooth_air=True)
    assert {p.air for _, sts in w.plan_portrait(job).chars for p in sts} == {(writer.safe, 30.0, 100.0)}
    w = _pw(writer, portrait_smooth_air=True, portrait_air_up_mm=3.0, portrait_air_speed=40.0, portrait_air_acc=200.0)
    assert {p.air for _, sts in w.plan_portrait(job).chars for p in sts} == {(3.0, 40.0, 200.0)}
    assert all(p.air is None for _, sts in w.plan('봇').chars for p in sts if hasattr(p, 'air'))


def test_smooth_for_text_and_portrait_are_separate(writer):
    d = FakeD([])
    io = real_io(d, _pw(writer, portrait_smooth_air=True))
    assert not io.smooth_for('text') and not io.smooth_for('portrait')        # 래퍼에 함수가 없음 → 예전 방식
    d.amoveb = d.amovel = lambda *a, **kw: 0
    assert not io.smooth_for('text') and io.smooth_for('portrait')
    io.writer = _pw(writer, smooth_air=True)                 # 설정 탭에서 글씨만 켬
    assert io.smooth_for('text') and not io.smooth_for('portrait')
    io.writer, io.smooth_air = writer, True
    assert io.smooth_for('text') and not io.smooth_for('portrait')


def test_portrait_side_acc_slows_only_bends(writer):
    import math
    arc = lambda r: [(r * math.cos(a), r * math.sin(a), 0.0) for a in [i * 1.05 / r for i in range(12)]]
    assert R.bend_radius(arc(3.0)) == pytest.approx(3.0) and R.bend_radius([(0, 0), (5, 0), (9, 0)]) == math.inf
    w = _pw(writer, speed=6.0, portrait_speed=20.0, portrait_side_acc=100.0)
    assert w.portrait_speed([(0, 0), (5, 0), (9, 0)]) == 20.0                   # 곧으면 그대로
    assert w.portrait_speed(arc(1.0)) == pytest.approx(10.0)                    # √(100 × 1)
    assert w.portrait_speed(arc(0.2)) >= 6.0                                    # 글씨 속도보다 느려지지 않음
    assert _pw(writer, portrait_speed=20.0).portrait_speed(arc(1.0)) == 20.0    # 기본 꺼짐


def test_portrait_smooth_transfer_uses_its_air(writer, monkeypatch):
    d, io = _air_io(writer, monkeypatch, [2, 0] * 4)
    io.r.pos, sent = (2.0, 0.0, 1.0), []

    def air(segs, **kw):
        sent.append((segs, kw))
        io.r.pos = (12, 0, 1)
        return 0
    d.amoveb = air
    st = R.SpeedPath(((12, 0, 1), [(13, 0, 0)], (14, 0, 1)))
    st.air = (3.0, 40.0, 200.0)
    io.write_stroke(st, lambda: None, previous=((0, 0, 1), [(1, 0, 0)], (2, 0, 1)), lift=False)
    segs, kw = sent[0]
    assert (kw['vel'], kw['acc']) == (40.0, 200.0) and segs[0][0][2] == 4.0 and segs[0][1] < 1.5


def test_portrait_near_hop_is_straight_and_checked(writer, monkeypatch):
    d, io = _air_io(writer, monkeypatch, [2, 0] * 8)
    d.amoveb = lambda *a, **kw: pytest.fail('가까운 획은 둥근 이동을 쓰지 않음')
    sent = []

    def amovel(p, **kw):
        sent.append((p[:3], kw['vel'], kw['acc']))
        io.r.pos = p[:3]
        return 0
    d.amovel, io.r.speeds = amovel, {'fine_l': (30, 60)}
    st = R.SpeedPath(((3, 0, 1), [(4, 0, 0)], (5, 0, 1)))
    st.air = (3.0, 40.0, 200.0)
    prev = ((0, 0, 1), [(1, 0, 0)], (2, 0, 1))
    io.r.pos = prev[2]
    io.write_stroke(st, lambda: None, previous=prev, lift=False)
    assert sent == [((2, 0, 4.0), 40.0, 200.0), ((3, 0, 4.0), 40.0, 200.0), ((3, 0, 1), 40.0, 200.0)]
    io.r.pos, d.motion = prev[2], [2, 0] * 8
    d.amovel = lambda p, **kw: 0                            # 안 움직였는데 성공이라고 답함
    with pytest.raises(F.RobotFault) as e:
        io.write_stroke(st, lambda: None, previous=prev, lift=False)
    assert not e.value.can_move


def test_portrait_low_air_stops_before_paper(writer, monkeypatch):     # 낮게 들면 이탈 한계도 드는 높이까지만
    d, io = _air_io(writer, monkeypatch, [2, 2, 2, 0])
    io.r.pos = (2.0, 0.0, 1.0)

    def air(segs, **kw):
        io.r.pos = (7, 0, -2.5)                             # 경로에서 3.5 mm 아래
        return 0
    d.amoveb = air
    with pytest.raises(F.RobotFault) as e:
        io._smooth_transfer((2, 0, 1), (12, 0, 1), lambda: None, (2.5, 30.0, 100.0))
    assert '벗어나' in e.value.msg and not e.value.can_move


def test_preview_writer_keeps_pad_row(monkeypatch):
    """웹 서버의 미리보기·시간 계산(advance_pad=False)은 연습지 줄을 넘기지 않고, 노드(기본)는 넘긴다."""
    import robot_io as R
    cfg, ws = R.load_setup()
    w = R.Writer(cfg, ws)
    if not w.WT.load_pad(w.cfg):
        return
    got = []
    real = w.WT.pad_warmup
    monkeypatch.setattr(w.WT, 'pad_warmup', lambda *a, advance=True, **k: got.append(advance) or real(*a, advance=False, **k))
    d = dict(w.WARM)
    w._pad_warm(d)
    w.advance_pad = False
    w._pad_warm(d)
    assert got == [True, False]


@pytest.mark.parametrize('state,code', [(1, None), (2, None), (3, 'E4'), (5, 'E4'), (6, 'E16')])
def test_idle_fault(writer, state, code):
    f = real_io(FakeD([], state=state), writer).idle_fault()
    assert (f.code if f else None) == code and (f is None or not f.can_move)


def test_no_reply_is_e3_and_never_moves(writer):
    from dsr_robot import DsrNoReply
    d = FakeD([])
    io = real_io(d, writer)

    def dead():
        raise DsrNoReply('답 없음')
    d.get_robot_state = dead
    f = io.idle_fault()
    assert f.code == 'E3' and not f.can_move and not isinstance(f, F.CommLost)     # CommLost면 다시 붙어 이어 씀 → 안 됨


@pytest.mark.parametrize('auth,code', [(None, None), ('pc', None), ('pendant', 'E19'), ('handover', 'E19'), ('denied', 'E19')])
def test_authority_fault(writer, auth, code):
    io = real_io(FakeD([], state=1), writer)
    io.watcher = type('W', (), {'authority': auth})()
    f = io.idle_fault()
    assert (f.code if f else None) == code and (f is None or not f.can_move)


def test_authority_take(writer, monkeypatch):
    io = real_io(FakeD([], state=1), writer)
    io.watcher = type('W', (), {'authority': None})()
    with pytest.raises(F.Reject):                                  # 원래 드라이버: 기능 없음, 오류로 가지 않음
        io.authority_take()
    io._auth = {'auth_take': 1}
    io.AUTH_WAIT_S = 0.3
    again = []
    monkeypatch.setattr(io, 'reconnect', lambda: again.append(1))
    for answer, ok in (('pc', True), ('denied', False), ('requesting', False)):
        io.watcher.authority = 'pendant'
        monkeypatch.setattr(io, '_call', lambda k, a=answer: setattr(io.watcher, 'authority', a))
        if ok:
            assert '가져옴' in io.authority_take() and again == [1]      # TCP·모드를 다시 맞춤
        else:
            with pytest.raises(F.RobotFault) as e:
                io.authority_take()
            assert e.value.code == 'E19' and not e.value.can_move


def test_travel_limit_grows_with_distance(writer, monkeypatch):
    """홈 → 종이 왼쪽 끝(382 mm)은 정상인데 62.4 mm 휘어 60 mm 한계에 걸렸다 (12/16 가상). 짧은 이동은 60 mm 그대로"""
    io = real_io(FakeD([]), writer)
    io.r.D.amovejx = lambda *a, **k: 0
    io.r.D.check_motion = lambda: 0
    io.r.speeds, io.r._posx, io.r.sol = {'travel_j': (30, 60)}, (lambda *a: a), 2
    got = []
    monkeypatch.setattr(io, '_monitor_path', lambda path, check, what, lim, speed, **k: got.append(lim))
    for start, target in (((368, 67, 441), (268, 103, 74)), ((0, 0, 50), (40, 0, 50))):
        monkeypatch.setattr(io.r, 'current', lambda s=start: s)
        io._watched('travel', target, lambda: None, '공중 이동')
    assert got[0] > 80 and got[1] == 60


@pytest.mark.parametrize('why,code', [('로봇 상태가 비상정지', 'E16'), ('로봇 상태가 서보 꺼짐', 'E4'), ('로봇 상태가 복구 모드', 'E4')])
def test_reconnect_does_not_restart_a_driver_that_answers(writer, monkeypatch, why, code):
    import driver_probe as P
    io = real_io(FakeD([]), writer)
    monkeypatch.setattr(io, 'close', lambda: None)
    monkeypatch.setattr(P, 'wait_ready', lambda *a, **k: (False, f'8초 안에 준비되지 않음 ({why})'))
    monkeypatch.setattr(P, 'request_driver_restart', lambda: pytest.fail('드라이버는 멀쩡함'))
    with pytest.raises(F.RobotFault) as e:
        io.reconnect()
    assert e.value.code == code and not e.value.can_move and not io.connected


def test_place_no_reply_never_moves_again():
    """12/17: 꽂는 중 드라이버가 답하지 않으면 꽂혔는지 모름 → 다시 꽂기(PlaceFailed)도 자동 들기도 하지 않는다."""
    from dsr_robot import DsrNoReply
    f = R._place_fault(DsrNoReply('x'), None)
    assert f.code == 'E3' and not f.can_move and not isinstance(f, R.F.PlaceFailed)
    assert isinstance(R._place_fault(SystemExit('안 들어감'), None), R.F.PlaceFailed)
    e4 = R.F.RobotFault('E4', '보호정지')
    assert R._place_fault(SystemExit('x'), e4) is e4


def test_authority_call_failure_does_not_lift(monkeypatch):
    import pytest
    io = R.RealIO(log=lambda m: None)
    io._auth = {'auth_take': 1}

    def fail(key):
        raise R.F.RobotFault('E9', '실패')
    monkeypatch.setattr(io, '_call', fail)
    for auth, fn in (('pendant', io.authority_take), ('pc', io.authority_give)):
        io.watcher = type('W', (), {'authority': auth})()
        with pytest.raises(R.F.RobotFault) as e:
            fn()
        assert e.value.code == 'E19' and not e.value.can_move


def test_gripper_jitter_is_not_arm_motion():
    from types import SimpleNamespace as NS
    w = R.Watcher.__new__(R.Watcher)
    w._q, w._moved_t = None, None
    for g in (0.1, 0.2):
        w._on_arm(NS(name=['joint_1', 'rg2_finger_joint'], position=[0.5, g]))
    assert w.last_moved() is None
    w._on_arm(NS(name=['joint_1', 'rg2_finger_joint'], position=[0.6, g]))
    assert w.last_moved() is not None


def test_reconnect_keeps_connection_without_authority(writer, monkeypatch):
    """12/17: 펜던트가 제어권을 가진 채 '로봇 다시 연결'을 눌러도 연결을 끊지 않아 '제어권 가져오기'를 이어서 누를 수 있다"""
    import driver_probe as P
    io = real_io(FakeD([]), writer)
    io._srv = {'stop': 1}
    io.watcher = type('W', (), {'authority': 'pendant', 'disconnected': False})()
    monkeypatch.setattr(io, 'close', lambda: pytest.fail('연결을 끊음'))
    monkeypatch.setattr(P, 'wait_ready', lambda *a, **k: (True, '준비됨'))
    with pytest.raises(F.RobotFault) as e:
        io.reconnect()
    assert e.value.code == 'E19' and io.connected


def test_smooth_transfer_no_reply_is_e3(writer, monkeypatch):
    """12/17: 획 사이 이동 중 드라이버 무응답은 E9가 아니라 E3 ('로봇 다시 연결' 안내)"""
    from dsr_robot import DsrNoReply

    def no_reply(*a, **k):
        raise DsrNoReply('x')
    _, io = _air_io(writer, monkeypatch, [])
    monkeypatch.setattr(io, '_arrived', no_reply)
    monkeypatch.setattr(io, 'stop_motion', lambda: None)
    with pytest.raises(F.RobotFault) as e:
        io._smooth_transfer((0, 0, 1), (20, 0, 1), lambda: None)
    assert e.value.code == 'E3' and not e.value.can_move


def test_force_limit_follows_options_per_job(writer, monkeypatch):
    """12/17: 과도한 누름 한계는 options.json(관리자 창 설정)에서 작업마다 다시 읽는다. 누르는 시간은 그대로"""
    io = real_io(FakeD([]), writer)
    io.force_guard = (1.2, 0.1)
    monkeypatch.setattr(RIO_MOD, 'load_setup', lambda: (writer.cfg, writer.ws))
    monkeypatch.setattr(RIO_MOD, 'load_opts', lambda log=print: {**writer.opts, 'force_limit': 2.0})
    io.reload_writer()
    assert io.force_guard == (2.0, 0.1)


def test_line_depth_min_only_deepens_thin_picture_lines(writer):
    """12/17: 그림 가는 선 최소 깊이 → 가는 선만 깊게. 굵은 선·이름·획 수는 그대로"""
    x, y = 60.0, 60.0
    job = portrait_job(writer, [[[x, y, .3], [x + 10, y, .3], [x + 20, y, .3]], [[x, y + 10, 1.5], [x + 10, y + 10, 1.5], [x + 20, y + 10, 1.5]]])

    def deepest(v):
        w = R.Writer(writer.cfg, writer.ws, glyphs=writer.glyphs, opts={**writer.opts, 'portrait_depth_min': v})
        return [max(w.ink_z(p[0], p[1]) - p[2] for p in s[1]) for _, g in w.plan_portrait(job).chars for s in g]
    a, b = deepest(0.0), deepest(0.2)
    assert len(a) == len(b) and abs(a[0]) < 1e-6 and abs(b[0] - 0.2) < 1e-6 and a[1:] == pytest.approx(b[1:])
