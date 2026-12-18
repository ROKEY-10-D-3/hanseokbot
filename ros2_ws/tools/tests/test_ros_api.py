"""ros_api.FsmHooks: 서비스·Action이 FSM 결과를 기다리는 부분 (rclpy 없이, 가짜 로봇 SimIO + 진짜 FSM)."""
import threading

import fsm_core as F
import ros_api as A
import sim_io


def _run(cfg=None):
    io = sim_io.SimIO(char_sec=0.01, warmup_sec=0, admin_sec={k: 0.0 for k in sim_io.ADMIN_SEC}, log=lambda m: None)
    got = {'admin': [], 'done': [], 'reject': [], 'status': []}
    out = F.Outputs(admin_result=lambda cid, cmd, ok, msg: got['admin'].append((cid, cmd, ok)),
                    done=got['done'].append, reject=got['reject'].append,
                    detail=lambda d: None)
    hooks = A.FsmHooks(out)
    hooks.on_status_change = got['status'].append
    fsm = F.HanseokFSM(io, out, cfg or F.Config(idle_check_s=0.0))
    stop = threading.Event()
    th = threading.Thread(target=fsm.run_forever, args=(stop,), daemon=True)
    th.start()
    for _ in range(200):
        if fsm.state == F.State.IDLE:
            break
        threading.Event().wait(0.01)
    return fsm, io, hooks, got, stop, th


def test_admin_service_waits_for_result_and_hides_srv_id_from_topic():
    fsm, io, hooks, got, stop, th = _run()
    try:
        ok, msg = hooks.admin(fsm, 'home', timeout_s=5)
        assert ok is True
        assert not any(str(c).startswith(A.SRV_CID_PREFIX) for c, _, _ in got['admin'])   # 토픽에는 안 나감
        ok, msg = hooks.admin(fsm, 'no_such_cmd', timeout_s=5)
        assert ok is False and '모르는 명령' in msg
        fsm.submit_admin(7, 'home')                         # 토픽으로 온 명령은 그대로 토픽 결과
        for _ in range(300):
            if got['admin']:
                break
            threading.Event().wait(0.01)
        assert got['admin'][-1][:2] == (7, 'home')
    finally:
        stop.set(); th.join(2)


def test_admin_timeout_returns_false():
    class Mute:                                             # 결과를 영영 안 내는 FSM
        def submit_admin(self, cid, cmd):
            pass
    hooks = A.FsmHooks(F.Outputs())
    ok, msg = hooks.admin(Mute(), 'home', timeout_s=0.05)
    assert ok is False and '결과 없음' in msg


def test_job_runs_to_done_and_reports_progress():
    fsm, io, hooks, got, stop, th = _run()
    try:
        assert hooks.start_job(fsm, 'text', '가나') is None
        j = hooks.job
        assert j['event'].wait(20)
        hooks.end_job()
        assert j['result'][0] is True and got['done'] == [True] and j['progress'] >= 1
        assert got['status']                                # 상태가 바뀔 때 RobotStatus 발행
    finally:
        stop.set(); th.join(2)


def test_job_rejected_immediately_when_not_idle():
    fsm, io, hooks, got, stop, th = _run()
    try:
        fsm._to_error(F.RobotFault('E16', '비상정지', can_move=False), job=False)
        r = hooks.start_job(fsm, 'text', '가')
        assert r is not None and r[0] is False and r[1] == 'reject' and hooks.job is None
        assert got['reject']                                # 웹 거절 토픽도 그대로
    finally:
        stop.set(); th.join(2)


def test_only_one_job_at_a_time():
    fsm, io, hooks, got, stop, th = _run()
    try:
        assert hooks.start_job(fsm, 'text', '가나다라') is None
        r = hooks.start_job(fsm, 'text', '마')
        assert r[:2] == (False, 'reject')
        hooks.job['event'].wait(20)
        hooks.end_job()
    finally:
        stop.set(); th.join(2)


def test_status_change_sent_only_when_changed():
    hooks = A.FsmHooks(F.Outputs(detail=lambda d: None))
    sent = []
    hooks.on_status_change = sent.append
    d = {'state': 'IDLE', 'pen': 'holder', 'error': '', 'stroke': 0, 'strokes': 0, 'paused': False}
    for _ in range(5):
        hooks.out.detail(dict(d))                           # 1초 방송이 같은 값을 계속 보내도
    assert len(sent) == 1
    hooks.out.detail(dict(d, state='CHECK'))
    assert len(sent) == 2


# ---------------------------------------------------------------- 12/18 최종 검토에서 찾은 경합 (재현 → 고침)

def test_late_reject_from_fsm_thread_ends_the_job():
    """글자 검사·경로 계산 거절은 FSM 스레드에서 늦게 난다 → Action이 30분 기다리지 않고 바로 거절로 끝나야 함."""
    fsm, io, hooks, got, stop, th = _run()
    try:
        assert hooks.start_job(fsm, 'text', 'abc!@#') is None      # 받음 (검사는 FSM 스레드에서)
        j = hooks.job
        assert j['event'].wait(5)
        hooks.end_job()
        assert j['result'][:2] == (False, 'reject') and got['reject']
    finally:
        stop.set(); th.join(2)


def test_late_reject_without_reject_topic_goes_through_done():
    io = sim_io.SimIO(char_sec=0.01, warmup_sec=0, admin_sec={k: 0.0 for k in sim_io.ADMIN_SEC}, log=lambda m: None)
    done = []
    out = F.Outputs(done=done.append)                               # reject 토픽 없음 → FSM이 done(False)
    hooks = A.FsmHooks(out)
    fsm = F.HanseokFSM(io, out, F.Config(idle_check_s=0.0))
    stop = threading.Event()
    th = threading.Thread(target=fsm.run_forever, args=(stop,), daemon=True); th.start()
    try:
        for _ in range(200):
            if fsm.state == F.State.IDLE:
                break
            threading.Event().wait(0.01)
        assert hooks.start_job(fsm, 'text', 'abc!@#') is None
        j = hooks.job
        assert j['event'].wait(5) and j['result'][0] is False and done == [False]
        hooks.end_job()
    finally:
        stop.set(); th.join(2)


def test_action_does_not_take_result_of_web_job():
    """웹 토픽 작업이 쓰는 중이면 Action 주문은 거절되고, 웹 작업의 done(True)를 제 것으로 받지 않는다."""
    fsm, io, hooks, got, stop, th = _run()
    try:
        assert fsm.submit_text('가나다라마바사') is True                 # 웹 작업
        r = hooks.start_job(fsm, 'text', '가')
        assert r[:2] == (False, 'reject') and hooks.job is None
    finally:
        stop.set(); th.join(2)


def test_long_admin_commands_one_at_a_time_short_ones_pass():
    class Slow:                                                     # 결과를 안 내는 FSM (긴 명령이 걸린 상태 흉내)
        def __init__(self):
            self.cmds = []

        def submit_admin(self, cid, cmd):
            self.cmds.append(cmd)
    hooks, fsm = A.FsmHooks(F.Outputs()), Slow()
    t = threading.Thread(target=hooks.admin, args=(fsm, 'pen_place', 0.5)); t.start()
    threading.Event().wait(0.05)
    ok, msg = hooks.admin(fsm, 'home', timeout_s=0.1)
    assert ok is False and '앞 관리자 명령' in msg and 'home' not in fsm.cmds
    hooks.admin(fsm, 'pause', timeout_s=0.05)                       # 짧은 명령은 긴 명령 도중에도 FSM까지 감
    assert 'pause' in fsm.cmds
    t.join()
    hooks.admin(fsm, 'home', timeout_s=0.05)                        # 긴 명령이 끝나면 다시 받음
    assert 'home' in fsm.cmds
