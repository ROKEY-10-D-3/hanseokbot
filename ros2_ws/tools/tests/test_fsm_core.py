"""fsm_core 단위 테스트 (FSM_DESIGN 7절 1단계): 가짜 로봇으로 상태 전이·거절 규칙·예외 주입."""
import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import fsm_core as F  # noqa: E402


class FakeIO:
    """RobotIO 가짜. faults: {동작이름: [예외, ...]} 순서대로 한 번씩 던짐."""

    def __init__(self, hand=False, faults=None, stroke_hook=None):
        self.hand = hand
        self.calls = []
        self.faults = {k: list(v) for k, v in (faults or {}).items()}
        self.stroke_hook = stroke_hook
        self.reconnect = True

    smooth_air = False

    def smooth_for(self, kind):
        return kind == 'text' and self.smooth_air

    def _f(self, name):
        self.calls.append(name)
        q = self.faults.get(name)
        if q:
            e = q.pop(0)
            if e is not None:
                raise e

    def connect(self): self._f('connect')
    def pen_in_hand(self): self.calls.append('pen_in_hand'); return self.hand

    def plan(self, text):
        self._f('plan')
        return F.Plan(text, [(c, [f'{c}1', f'{c}2']) for c in text if c != ' '])

    def plan_portrait(self, job):                     # 초상화 획 2개(획당 조각 2개) + 이름 글자, 끝 = total
        self._f('plan_portrait')
        n = len(job['portrait']['strokes'])
        groups = [(f'#{k + 1}', [f'p{k}a', f'p{k}b']) for k in range(n)]
        groups += [(c, [f'{c}1']) for c in job['name']['text']]
        marks = list(range(1, len(groups) + 1))
        marks[-1] = max(marks[-1], job.get('total') or 0)
        return F.Plan(job['name']['text'], groups, marks=marks, kind='portrait')

    def pick(self, check): self._f('pick'); self.hand = True
    def warmup(self, check): self._f('warmup')

    def write_stroke(self, stroke, check):
        self._f('stroke')
        if self.stroke_hook:
            self.stroke_hook(stroke)
        check()

    def place(self, check): self._f('place'); self.hand = False; return '바닥 12.3 N'
    def home(self, check): self._f('home'); check()
    def lift(self, mm, check): self._f('lift')
    def grip(self, close): self._f('grip_close' if close else 'grip_open'); self.hand = close and self.hand
    def lift_if_touching(self): self._f('lift_if_touching')
    def stop_motion(self): self._f('stop_motion')
    def pause_motion(self): self._f('pause_motion')
    def resume_motion(self): self._f('resume_motion')
    def wait_reconnect(self, t): self.calls.append('wait_reconnect'); return self.reconnect


class Rec:
    def __init__(self):
        self.ev = []

    def out(self, reject=False):
        o = F.Outputs(status=lambda s: self.ev.append(('status', s)),
                      progress=lambda n: self.ev.append(('progress', n)),
                      done=lambda ok: self.ev.append(('done', ok)),
                      pen_dropped=lambda v: self.ev.append(('pen', v)),
                      admin_result=lambda cid, cmd, ok, msg: self.ev.append(('admin', cid, cmd, ok, msg)))
        if reject:
            o.reject = lambda why: self.ev.append(('reject', why))
        return o

    def of(self, kind):
        return [e[1:] if len(e) > 2 else e[1] for e in self.ev if e[0] == kind]


def make(hand=False, faults=None, cfg=None, reject=False, **kw):
    io, r = FakeIO(hand, faults, **kw), Rec()
    fsm = F.HanseokFSM(io, r.out(reject), cfg or F.Config(glyphs=set('사랑해대한민국봇')))
    fsm.init()
    return fsm, io, r


def test_hmi_status_mapping():
    S = F.State
    assert F.hmi_status(S.IDLE) == 'idle'
    assert {F.hmi_status(s) for s in (S.CHECK, S.PICK, S.PREP, S.WRITE, S.PLACE, S.DONE, S.PAUSED)} == {'writing'}
    assert F.hmi_status(S.MAINT) == 'busy'
    assert {F.hmi_status(s) for s in (S.ERROR, S.RECOVER)} == {'error'} and F.hmi_status(S.INIT) is None


def test_validate():
    cfg = F.Config(glyphs=set('사랑해대한민국'))
    assert F.validate('  사랑해   대한민국 ', cfg) == '사랑해 대한민국'
    for bad in ('', '   ', 'abc', '사랑해!', '사' * 19, '사랑봇'):
        with pytest.raises(F.Reject):
            F.validate(bad, cfg)


def test_init_pen_in_hand_lifts_then_home():
    fsm, io, r = make(hand=True)
    assert r.of('status') == ['idle']                       # INIT 동안은 아무것도 안 보냄
    assert fsm.state == F.State.IDLE and fsm.pen_at == F.PenAt.HAND
    assert io.calls[:4] == ['connect', 'pen_in_hand', 'lift', 'home']


def test_init_fail_is_error():
    fsm, io, r = make(faults={'connect': [RuntimeError('드라이버 없음')]})
    assert fsm.state == F.State.ERROR and r.of('status')[-1] == 'error'


def test_happy_path_progress_and_done():
    fsm, io, r = make()
    fsm.submit_text('사랑해 대한민국')
    assert fsm.run_once(0)
    assert r.of('progress') == [1, 2, 3, 4, 5, 6, 7]       # 공백 뺀 글자 수, 글자 끝날 때마다
    assert r.of('done') == [True]
    assert io.calls.count('pick') == 1 and io.calls.count('stroke') == 14
    assert io.calls.count('place') == 1                     # 12/15: 쓸 때마다 뽑고 꽂기 (기본 켬)
    st = r.of('status')
    assert st[-1] == 'idle' and 'writing' in st and 'busy' not in st
    assert fsm.state == F.State.IDLE and fsm.pen_at == F.PenAt.HOLDER
    fsm.submit_text('봇')                                   # 두 번째 주문도 거치대에서 다시 뽑음
    fsm.run_once(0)
    assert io.calls.count('pick') == 2 and io.calls.count('place') == 2


def test_hold_pen_when_place_after_job_off():             # 예전 방식 (12/13~12/15): 쥔 채 홈 대기
    fsm, io, r = make(cfg=F.Config(glyphs=set('봇'), place_after_job=False))
    fsm.submit_text('봇'); fsm.run_once(0)
    fsm.submit_text('봇'); fsm.run_once(0)
    assert 'place' not in io.calls and io.calls.count('pick') == 1 and fsm.pen_at == F.PenAt.HAND


def test_done_sent_before_place():
    fsm, io, r = make()
    fsm.submit_text('봇'); fsm.run_once(0)
    assert r.of('done') == [True]
    i_done = io.calls.index('home')                         # 홈 → 완료 알림 → 꽂기
    assert io.calls.index('place') > i_done and fsm.pen_at == F.PenAt.HOLDER


def test_place_retry_once_then_ok():
    fsm, io, r = make(faults={'place': [F.PlaceFailed('바닥 힘 없음')]})
    fsm.submit_text('봇'); fsm.run_once(0)
    assert io.calls.count('place') == 2 and fsm.state == F.State.IDLE and r.of('done') == [True]


def test_place_fails_twice_paper_done_robot_error():
    """꽂기가 두 번 실패하면: 종이는 다 썼으니 완료(write_done true)는 그대로, 로봇은 ERROR(E7) → 관람객 화면 잠금"""
    fsm, io, r = make(faults={'place': [F.PlaceFailed('a'), F.PlaceFailed('b')]})
    fsm.submit_text('봇'); fsm.run_once(0)
    assert r.of('done') == [True]                           # 실패 신호를 또 보내지 않음
    assert fsm.state == F.State.ERROR and fsm.error_msg.startswith('E7') and r.of('status')[-1] == 'error'
    assert fsm.pen_at == F.PenAt.HAND and fsm.record.status == 'done'


def test_reject_without_reject_topic_sends_done_false():
    fsm, io, r = make()
    fsm.submit_text('없는글자'); fsm.run_once(0)
    assert r.of('done') == [False] and fsm.state == F.State.IDLE
    assert 'pick' not in io.calls and 'stroke' not in io.calls


def test_reject_with_reject_topic():
    fsm, io, r = make(reject=True)
    fsm.submit_text('없는글자'); fsm.run_once(0)
    assert r.of('done') == [] and len(r.of('reject')) == 1 and fsm.state == F.State.IDLE


def test_plan_reject_e12():
    fsm, io, r = make(faults={'plan': [F.Reject('여백 밖')]})
    fsm.submit_text('봇'); fsm.run_once(0)
    assert r.of('done') == [False] and fsm.state == F.State.IDLE


def test_admin_busy_then_idle():
    fsm, io, r = make()
    fsm.submit_admin(1, 'home'); fsm.run_once(0)
    assert r.of('admin') == [(1, 'home', True, '홈 도착')]
    st = r.of('status')
    assert st[-2:] == ['busy', 'idle']


def test_text_while_admin_queued_rejected():                  # 거절 규칙 3 (QA P1)
    fsm, io, r = make()
    fsm.submit_admin(1, 'pen_pick')
    fsm.submit_text('봇')
    assert r.of('done') == [False]
    fsm.run_once(0)
    assert fsm.run_once(0) is False                         # 쓰기는 큐에 안 들어감
    assert 'stroke' not in io.calls


def test_admin_while_writing_rejected_but_control_accepted():
    fsm, io, r = make()
    fsm.submit_text('봇')
    fsm.submit_admin(2, 'home')
    assert r.of('admin') == [(2, 'home', False, '작업 중')]
    fsm.submit_admin(3, 'nope')
    assert r.of('admin')[-1][2] is False


def test_second_text_while_writing_ignored():
    fsm, io, r = make()
    fsm.submit_text('봇'); fsm.submit_text('사랑')
    assert r.of('done') == []
    fsm.run_once(0)
    assert fsm.run_once(0) is False and r.of('done') == [True]


def test_grasp_retry_once_then_ok():                          # E1: 한 번 다시
    fsm, io, r = make(faults={'pick': [F.GraspFailed()]})
    fsm.submit_text('봇'); fsm.run_once(0)
    assert io.calls.count('pick') == 2 and r.of('done') == [True]


def test_grasp_fails_twice_error():
    fsm, io, r = make(faults={'pick': [F.GraspFailed(), F.GraspFailed()]})
    fsm.submit_text('봇'); fsm.run_once(0)
    assert r.of('done') == [False] and fsm.state == F.State.ERROR and fsm.error_msg.startswith('E1')


def test_no_pen_no_retry():                                   # E2: 다시 안 함
    fsm, io, r = make(faults={'pick': [F.NoPen()]})
    fsm.submit_text('봇'); fsm.run_once(0)
    assert io.calls.count('pick') == 1 and fsm.state == F.State.ERROR


def test_collision_no_lift():                                 # E4: 보호정지 뒤 움직이지 않음
    fsm, io, r = make(hand=True, faults={'stroke': [None, F.RobotFault('E4', '보호정지', can_move=False)]})
    fsm.submit_text('봇'); fsm.run_once(0)
    assert fsm.state == F.State.ERROR and r.of('done') == [False]
    after = io.calls[io.calls.index('stroke'):]
    assert 'stop_motion' in after and 'lift_if_touching' not in after


def test_over_press_lifts_first():                            # E5: 들기 먼저
    fsm, io, r = make(hand=True, faults={'stroke': [F.RobotFault('E5', '과도한 누름')]})
    fsm.submit_text('봇'); fsm.run_once(0)
    assert fsm.state == F.State.ERROR and 'lift_if_touching' in io.calls


def test_comm_lost_pause_and_resume_same_stroke():           # E3 → PAUSED → 같은 획부터
    fsm, io, r = make(hand=True, faults={'stroke': [None, F.CommLost()]})
    seen = []
    io.stroke_hook = seen.append
    fsm.submit_text('봇'); fsm.run_once(0)
    assert r.of('done') == [True] and io.calls.count('stroke') == 3
    assert seen == ['봇1', '봇2']                           # 실패한 획은 hook 전에 끊김 → 다시 씀
    assert 'wait_reconnect' in io.calls and 'lift_if_touching' in io.calls
    assert 'error' not in r.of('status')                       # PAUSED 동안 writing 유지


def test_comm_lost_timeout_error():
    fsm, io, r = make(hand=True, faults={'stroke': [F.CommLost()]})
    io.reconnect = False
    fsm.submit_text('봇'); fsm.run_once(0)
    assert fsm.state == F.State.ERROR and r.of('done') == [False]


def test_pen_dropped_watch_flag():                            # E6: 감시 깃발 → 1초마다 낙하
    fsm, io, r = make(hand=True)
    fsm.submit_text('사랑')
    io.stroke_hook = lambda s: s == '사2' and fsm.raise_fault(F.RobotFault('E6', '붓펜 낙하'))
    fsm.run_once(0)
    assert fsm.state == F.State.ERROR and r.of('done') == [False] and r.of('progress') == []          # 깃발은 그 획 끝 확인에서 걸려 '사' 완료 전 멈춤
    assert fsm.pen_dropped and r.of('pen') == [True]
    fsm.heartbeat()
    assert r.of('pen') == [True, True] and r.of('status')[-1] == 'error'
    fsm.run_once(0)                                         # 깃발로 넣은 'fault' 일은 조용히 소비
    assert fsm.state == F.State.ERROR


def test_fault_while_idle():
    fsm, io, r = make(hand=True)
    fsm.raise_fault(F.RobotFault('E6', '붓펜 낙하'))
    fsm.run_once(0)
    assert fsm.state == F.State.ERROR and fsm.pen_dropped


def test_error_admin_keeps_error_until_home():               # RECOVER → IDLE은 홈 복귀 (FSM_DESIGN 1절)
    fsm, io, r = make(faults={'pick': [F.NoPen()]})
    fsm.submit_text('봇'); fsm.run_once(0)
    assert fsm.state == F.State.ERROR
    fsm.submit_text('봇')                                   # 오류 중 쓰기 → 거절
    assert r.of('done')[-1] is False
    fsm.submit_admin(1, 'lift'); fsm.run_once(0)
    assert fsm.state == F.State.ERROR and r.of('admin')[-1][2] is True
    fsm.submit_admin(2, 'home'); fsm.run_once(0)
    assert fsm.state == F.State.IDLE and fsm.error_msg == ''


def test_stop_while_idle_noop():
    fsm, io, r = make()
    fsm.submit_admin(9, 'stop')
    assert r.of('admin') == [(9, 'stop', True, '멈출 동작 없음')] and fsm.state == F.State.IDLE


def test_stop_during_write_goes_error():                      # 정지: 남은 순서 버리고 ERROR, 스스로 안 움직임
    fsm, io, r = make(hand=True)
    fsm.submit_text('사랑')
    io.stroke_hook = lambda s: s == '사1' and fsm.submit_admin(5, 'stop')
    fsm.run_once(0)
    assert fsm.state == F.State.ERROR and r.of('done') == [False]
    assert (5, 'stop', True, '남은 동작 버림') in r.of('admin')
    assert io.calls.count('stroke') == 1 and 'lift_if_touching' not in io.calls
    assert 'stop_motion' in io.calls


def test_pause_resume_threaded():
    fsm, io, r = make(hand=True)
    fsm.submit_text('사랑')
    gate = threading.Event()

    def hook(s):
        if s == '사1':
            fsm.submit_admin(1, 'pause')
            gate.set()
    io.stroke_hook = hook
    t = threading.Thread(target=fsm.run_once, args=(1,))
    t.start()
    assert gate.wait(2)
    for _ in range(100):
        if 'pause_motion' in io.calls:
            break
        time.sleep(0.01)
    assert 'pause_motion' in io.calls and r.of('status')[-1] == 'writing'
    fsm.submit_admin(2, 'resume')
    t.join(2)
    assert not t.is_alive()
    assert r.of('done') == [True]
    cmds = [(a[1], a[2]) for a in r.of('admin')]
    assert ('pause', True) in cmds and ('resume', True) in cmds
    assert io.calls.index('pause_motion') < io.calls.index('resume_motion')


def test_resume_without_pause():
    fsm, io, r = make()
    fsm.submit_admin(1, 'resume')
    assert r.of('admin') == [(1, 'resume', False, '일시정지 상태 아님')]


def test_grip_open_unknown_pen_then_pick_on_next_job():
    fsm, io, r = make(hand=True)
    fsm.submit_admin(1, 'grip_open'); fsm.run_once(0)
    assert fsm.pen_at == F.PenAt.UNKNOWN
    fsm.submit_text('봇'); fsm.run_once(0)
    assert 'pick' in io.calls and r.of('done') == [True]


def test_job_record_updates_each_stroke():
    recs = []
    io, r = FakeIO(hand=True), Rec()
    fsm = F.HanseokFSM(io, r.out(), F.Config(), on_record=lambda rec: recs.append((rec.done_strokes, rec.status)))
    fsm.init()
    fsm.submit_text('봇'); fsm.run_once(0)
    assert recs == [(0, 'running'), (1, 'running'), (2, 'running'), (2, 'done')]


def test_run_forever_thread():
    io, r = FakeIO(hand=True), Rec()
    fsm = F.HanseokFSM(io, r.out(), F.Config())
    stop = threading.Event()
    t = threading.Thread(target=fsm.run_forever, args=(stop,))
    t.start()
    for _ in range(100):
        if fsm.state == F.State.IDLE:
            break
        time.sleep(0.01)
    fsm.submit_text('봇')
    for _ in range(200):
        if r.of('done'):
            break
        time.sleep(0.01)
    stop.set(); t.join(2)
    assert r.of('done') == [True]


class UnknownIO(FakeIO):
    def pen_in_hand(self):
        self.calls.append('pen_in_hand')
        return None


def test_unknown_pen_without_width_does_not_pick():           # 폭을 못 읽으면 함부로 집지 않음
    io, r = UnknownIO(), Rec()
    fsm = F.HanseokFSM(io, r.out(), F.Config())
    fsm.init()
    assert fsm.pen_at == F.PenAt.UNKNOWN and fsm.state == F.State.IDLE
    fsm.submit_text('봇'); fsm.run_once(0)
    assert 'pick' not in io.calls and fsm.state == F.State.ERROR and fsm.error_msg.startswith('E14')
    fsm.submit_admin(1, 'pen_pick'); fsm.run_once(0)          # 관리자가 집으면 위치를 앎
    fsm.submit_admin(2, 'home'); fsm.run_once(0)
    fsm.submit_text('봇'); fsm.run_once(0)
    assert r.of('done')[-1] is True and io.calls.count('pick') == 1


# ------------------------------------------------ 붓 초상화 (12/15, /hanseokbot/draw_portrait)
def pjob(total=None):
    j = {'portrait': {'strokes': [[[30, 30, 1.0]], [[40, 40, 1.0]]]}, 'name': {'text': '봇봇', 'cells': []}}
    if total:
        j['total'] = total
    return j


def test_portrait_progress_marks_and_done():
    fsm, io, r = make()
    io.smooth_air = True  # 초상화에는 글씨 전용 인자를 보내지 않는다
    fsm.submit_portrait(pjob(total=5))
    assert fsm.run_once(0)
    assert r.of('progress') == [1, 2, 3, 5]               # 마지막은 job total까지 채움
    assert r.of('done') == [True] and fsm.state == F.State.IDLE
    assert io.calls.count('stroke') == 6 and 'plan' not in io.calls and 'plan_portrait' in io.calls
    assert io.calls.count('pick') == 1 and io.calls.count('place') == 1   # 초상화도 같은 규칙 (뽑고 꽂기)


def test_portrait_bad_job_rejected():
    fsm, io, r = make(reject=True)
    fsm.submit_portrait({'name': {'text': '봇'}})          # portrait 없음
    fsm.run_once(0)
    assert len(r.of('reject')) == 1 and 'stroke' not in io.calls and fsm.state == F.State.IDLE


def test_portrait_plan_reject():
    fsm, io, r = make(faults={'plan_portrait': [F.Reject('여백에 닿음')]})
    fsm.submit_portrait(pjob()); fsm.run_once(0)
    assert r.of('done') == [False] and 'pick' not in io.calls


def test_portrait_while_writing_ignored_and_admin_rejected():
    fsm, io, r = make(reject=True)
    fsm.submit_text('봇')
    fsm.submit_portrait(pjob())                            # 글씨 주문이 줄에 있으면 무시 (글씨와 같은 규칙)
    fsm.run_once(0)
    assert io.calls.count('plan_portrait') == 0
    fsm.submit_admin(1, 'home')
    fsm.submit_portrait(pjob())                            # 관리자 동작 대기 중이면 거절
    assert r.of('reject')[-1] == '관리자 동작 중'


def test_portrait_stop_goes_error():
    fsm, io, r = make(hand=True)
    fsm.submit_portrait(pjob())
    io.stroke_hook = lambda s: s == 'p0a' and fsm.submit_admin(5, 'stop')
    fsm.run_once(0)
    assert fsm.state == F.State.ERROR and r.of('done') == [False] and io.calls.count('stroke') == 1


def test_detail_has_exact_stroke_on_fault():                # #29 요청: PyQt 획 단위 오류 = 노드가 정확한 자리를 보냄
    fsm, io, r = make(hand=True, faults={'stroke': [None, None, None, F.RobotFault('E9', '목표에서 3 mm 떨어져 멈춤')]})
    fsm.submit_text('사랑')
    fsm.run_once(0)
    d = fsm.detail()
    assert fsm.state == F.State.ERROR and d['error'].startswith('E9')
    assert (d['char'], d['char_index'], d['char_stroke'], d['char_strokes'], d['stroke'], d['strokes']) == \
        ('랑', 1, 2, 2, 4, 4)
    fsm.submit_admin(1, 'home'); fsm.run_once(0)
    assert fsm.state == F.State.IDLE and 'char' not in fsm.detail()


def test_detail_no_stroke_when_fault_before_writing():
    fsm, io, r = make(faults={'pick': [F.NoPen()]})
    fsm.submit_text('봇'); fsm.run_once(0)
    assert fsm.state == F.State.ERROR and 'char_stroke' not in fsm.detail()


def test_detail_has_stroke_progress_per_char():             # 12/15: 관람객 화면 획별 진행 (robot_detail cur_char_*)
    f = F.HanseokFSM.__new__(F.HanseokFSM)
    f._char_strokes = [3, 2]
    assert f._char_progress(0) == {'cur_char': 0, 'cur_char_stroke': 0, 'cur_char_strokes': 3}
    assert f._char_progress(4) == {'cur_char': 1, 'cur_char_stroke': 1, 'cur_char_strokes': 2}
    assert f._char_progress(5) == {}


def test_admin_pick_refused_when_already_holding():          # 12/15: 쥔 채 '펜 들기' → 그리퍼를 열어 떨어뜨리던 것
    fsm, io, r = make(hand=True)
    io.calls.clear()
    fsm.submit_admin(1, 'pen_pick'); fsm.run_once(0)
    (cid, cmd, ok, msg), = r.of('admin')
    assert (cid, cmd, ok) == (1, 'pen_pick', False) and '이미' in msg
    assert 'pick' not in io.calls and fsm.state == F.State.IDLE


def test_admin_place_refused_when_empty():
    fsm, io, r = make(hand=False)
    io.calls.clear()
    fsm.submit_admin(1, 'pen_place'); fsm.run_once(0)
    (cid, cmd, ok, msg), = r.of('admin')
    assert ok is False and 'place' not in io.calls and fsm.state == F.State.IDLE


def test_smooth_air_only_links_strokes_in_same_text_job():
    fsm, io, r = make()
    io.smooth_air = True
    calls = []
    io.write_stroke = lambda stroke, check, previous, lift: calls.append((stroke, previous, lift))
    for _ in range(2):
        fsm.submit_text('봇')
        fsm.run_once(0)
    assert calls == [('봇1', None, False), ('봇2', '봇1', True)] * 2
    assert r.of('done') == [True, True]


def test_smooth_portrait_links_all_strokes():              # 12/16: 초상화는 자기 옵션으로 (이름 글자까지 이음)
    fsm, io, r = make()
    io.smooth_for = lambda kind: kind == 'portrait'
    calls = []
    io.write_stroke = lambda stroke, check, previous, lift: calls.append((previous, stroke, lift))
    fsm.submit_portrait(pjob(total=5))
    fsm.run_once(0)
    assert calls[0][0] is None and all(b[0] == a[1] for a, b in zip(calls, calls[1:]))
    assert [c[2] for c in calls] == [False] * (len(calls) - 1) + [True] and r.of('done') == [True]


def test_join_counts_each_stroke_and_resumes_after_comm_loss():
    fsm, io, r = make()
    io.join_for = lambda kind: kind == 'text'
    calls, cut = [], [True]

    def joined(strokes, check, done, *, previous=None):
        calls.append((list(strokes), previous))
        if len(strokes) == 1:
            return 0, previous                               # 하나는 못 이음 → write_stroke
        done()
        if cut and cut.pop():
            raise F.CommLost('끊김')
        done()
        return 2, 'prev'
    io.write_joined = joined
    single = []
    io.write_stroke = lambda s, check, previous, lift: single.append((s, previous, lift))
    fsm.submit_text('사랑')
    fsm.run_once(0)
    assert calls == [(['사1', '사2', '랑1', '랑2'], None), (['사2', '랑1', '랑2'], None), (['랑2'], 'prev')]
    assert single == [('랑2', 'prev', True)]
    assert r.of('progress') == [1, 2] and r.of('done') == [True]


def test_smooth_air_stop_before_next_stroke():
    fsm, io, r = make(hand=True)
    io.smooth_air = True
    written = []

    def write(stroke, check, previous, lift):
        if previous is not None:
            fsm.submit_admin(17, 'stop')
            check()
        written.append(stroke)

    io.write_stroke = write
    fsm.submit_text('사랑')
    fsm.run_once(0)
    assert written == ['사1'] and fsm.state == F.State.ERROR
    assert 'stop_motion' in io.calls and 'lift_if_touching' not in io.calls
    assert r.of('done') == [False] and fsm.error_msg.startswith('E17')
    assert (17, 'stop', True, '남은 동작 버림') in r.of('admin')


def test_stop_during_pause_never_resumes():
    fsm, io, r = make(hand=True)
    io.stroke_hook = lambda s: fsm.submit_admin(1, 'pause')

    def pause():
        io.calls.append('pause_motion')
        fsm.submit_admin(2, 'stop')

    io.pause_motion = pause
    fsm.submit_text('봇')
    fsm.run_once(0)
    assert 'resume_motion' not in io.calls and 'stop_motion' in io.calls
    assert fsm.state == F.State.ERROR and r.of('done') == [False]
    assert io.calls.count('stroke') == 1 and 'place' not in io.calls


def test_stop_as_home_finishes_blocks_done_and_place():
    fsm, io, r = make(hand=True)
    io.home = lambda check: fsm.submit_admin(3, 'stop')
    fsm.submit_text('봇')
    fsm.run_once(0)
    assert r.of('done') == [False] and 'place' not in io.calls
    assert fsm.state == F.State.ERROR and 'stop_motion' in io.calls


# ---------------------------------------------------------------- 12/16 쉬는 중 상태 확인 · 다시 연결

def _idle_fsm(tmp=None):
    import sim_io
    io = sim_io.SimIO(char_sec=0.01, warmup_sec=0, admin_sec={k: 0.0 for k in sim_io.ADMIN_SEC}, log=lambda m: None)
    got = {'status': [], 'reject': [], 'admin': []}
    out = F.Outputs(status=got['status'].append, reject=got['reject'].append,
                    admin_result=lambda cid, cmd, ok, msg: got['admin'].append((cmd, ok, msg)))
    f = F.HanseokFSM(io, out, F.Config(idle_check_s=0.0))
    f.init()
    return f, io, got


def test_estop_while_idle_goes_to_error_and_recovers():
    f, io, got = _idle_fsm()
    f.run_once(timeout=0.01)
    assert f.state == F.State.IDLE
    io.estop = True
    f.run_once(timeout=0.01)
    assert f.state == F.State.ERROR and 'E16' in f.error_msg and got['status'][-1] == 'error'
    assert 'lift_if_touching' not in io.calls                  # 스스로 움직이지 않음
    f.submit_text('가')
    assert got['reject']                                       # 오류 중에는 글을 받지 않음
    f.submit_admin(1, 'reconnect')
    f.run_once(timeout=0.01)
    assert got['admin'][-1][:2] == ('reconnect', False) and f.state == F.State.ERROR
    io.estop = False
    f.submit_admin(2, 'reconnect')
    f.run_once(timeout=0.01)
    assert got['admin'][-1][:2] == ('reconnect', True) and f.state == F.State.ERROR     # 홈 이동 전까지는 오류 유지
    f.submit_admin(3, 'home')
    f.run_once(timeout=0.01)
    assert f.state == F.State.IDLE and not f.error_msg


def test_job_queued_just_before_fault_does_not_run():
    f, io, got = _idle_fsm()
    f.submit_text('가')                                        # 받은 직후
    f._to_error(F.RobotFault('E16', '비상정지', can_move=False), job=False)
    f.run_once(timeout=0.01)
    assert 'pick' not in io.calls and 'stroke' not in io.calls and got['reject']


def test_reconnect_only_in_error():
    f, io, got = _idle_fsm()
    f.submit_admin(1, 'reconnect')
    assert got['admin'][-1][:2] == ('reconnect', False)


def test_authority_give_locks_until_taken_and_homed():
    """펜던트에 넘기면 쓰기가 막히고, 가져오기만으로는 안 풀리고 홈까지 가야 풀린다 (12/16)"""
    import sim_io
    got = []
    io = sim_io.SimIO(admin_sec={'home': 0}, log=lambda m: None)
    out = F.Outputs(admin_result=lambda *a: got.append(a))
    fsm = F.HanseokFSM(io, out, F.Config(idle_check_s=0))
    fsm.init()

    def do(cmd):
        fsm.submit_admin(1, cmd)
        fsm.run_once(timeout=0.01)
    do('authority_give')
    fsm.run_once(timeout=0.01)
    assert fsm.state == F.State.ERROR and fsm.error_msg.startswith('E19')
    do('authority_take')
    assert fsm.state == F.State.ERROR and got[-1][2]
    do('home')
    fsm.run_once(timeout=0.01)
    assert fsm.state == F.State.IDLE


def test_reason_comes_before_write_failed():
    """관람객 화면은 첫 사유로 잠근다: 오류 상태가 write_done(false)보다 먼저 나가야 '작성 실패'로 뭉개지지 않음 (12/17)"""
    fsm, io, r = make(faults={'stroke': [F.RobotFault('E16', '비상정지', can_move=False)]})
    fsm.submit_text('봇')
    fsm.run_once(0)
    assert r.ev.index(('status', 'error')) < r.ev.index(('done', False)) and r.of('done') == [False]


def test_write_failed_is_sent_even_if_error_handling_breaks():
    fsm, io, r = make(faults={'stroke': [F.RobotFault('E16', '비상정지', can_move=False)]})

    def broken(f, at):
        raise RuntimeError('기록 실패')
    fsm.out.error = broken
    fsm.submit_text('봇')
    try:
        fsm.run_once(0)
    except RuntimeError:
        pass
    assert r.of('done') == [False]


def test_no_motion_while_pendant_may_take_over():
    """12/17: 펜던트에 넘기는 중에는 움직이는 관리자 명령을 거절 (가져온 뒤에만)"""
    fsm = make()[0] if isinstance(make(), tuple) else make()
    fsm.io.authority_fault = lambda: F.RobotFault('E19', '펜던트에 제어권을 넘기는 중', can_move=False)
    for cmd in ('home', 'lift', 'pen_pick', 'pen_place'):
        with pytest.raises(F.Reject):
            fsm._do_admin(cmd)
