"""ros_api.py — 관리자용 ROS 2 정석 통신: 서비스 AdminCommand · Action WriteJob · 상태 메시지 RobotStatus (12/18).

기존 토픽(hmi_topics.py)은 그대로 둔다. 웹 화면은 웹 서버 게이트웨이(hmi/ros_gateway.py)가 이 Action으로 보낸다.
  /hanseokbot/admin       서비스 AdminCommand   짧은 관리자 명령 (토픽 admin_cmd + admin_result 를 요청·응답 하나로)
  /hanseokbot/write_job   Action WriteJob       글씨·초상화 한 작업 (요청 → 진행 → 결과, 취소 = 정지)
  /hanseokbot/status      토픽 RobotStatus      바뀔 때만 발행 + 마지막 값 유지(TRANSIENT_LOCAL) — 1초 방송은 기존 robot_status

원칙
  - 로봇은 FSM 스레드 하나만 움직인다. 여기 콜백은 FSM 큐에 넣고 결과 신호를 기다리기만 한다.
  - 기다리는 콜백은 ReentrantCallbackGroup, 실행기는 MultiThreadedExecutor(스레드 수 고정, EXECUTOR_THREADS).
    기다리는 동안에도 1초 상태 발행·구독이 돈다 (단일 스레드면 화면이 5초 뒤 잠김).
  - hanseokbot_interfaces 를 못 불러오면(colcon 빌드·source 안 함) 아무것도 만들지 않고 토픽만으로 돈다.

FsmHooks는 rclpy 없이 시험한다 (tests/test_ros_api.py).
"""
from __future__ import annotations

import itertools
import threading
import time

import hmi_topics as T

SRV_ADMIN = T.srv('admin')                 # 이름은 hmi_topics.py 한 곳에서
ACTION_WRITE = T.action('write_job')
TOPIC_STATUS = T.STATUS_TOPIC[0]

EXECUTOR_THREADS = 6            # Action 1 + 긴 관리자 명령 1 + 짧은 명령(정지·일시정지·재개) 3 + 타이머·구독 1. 고정
SRV_CID_PREFIX = 'srv:'         # 서비스로 온 명령의 id. 이 id의 결과는 admin_result 토픽에 다시 내보내지 않는다
ADMIN_TIMEOUT_S = 90.0          # 관리자 창 config.ADMIN_CMD_TIMEOUT_S 와 같은 값
ADMIN_TIMEOUT_BY_CMD = {'pen_place': 300.0, 'pen_pick': 120.0, 'reconnect': 180.0, 'authority_take': 200.0}
SHORT_CMDS = ('stop', 'pause', 'resume')    # 긴 명령 도중에도 받는다. 기다리는 한도 SHORT_TIMEOUT_S
SHORT_TIMEOUT_S = 10.0
JOB_TIMEOUT_S = 1800.0          # 한 작업이 이보다 길면 결과를 못 받은 것으로 끝냄 (로봇은 FSM이 계속 지킨다)
WAIT_STEP_S = 0.2               # 작업을 기다리며 취소·진행을 보는 간격


def admin_timeout_s(cmd):
    if cmd in SHORT_CMDS:
        return SHORT_TIMEOUT_S
    return ADMIN_TIMEOUT_BY_CMD.get(cmd, ADMIN_TIMEOUT_S)


class FsmHooks:
    """FSM 출력(Outputs)에 끼워 서비스·Action이 결과를 기다리게 한다. 원래 출력(토픽 발행)은 그대로 부른다."""

    def __init__(self, out):
        self.out = out
        self._ids = itertools.count(1)
        self._admin = {}                         # cid → [Event, (ok, msg)]
        self._lock = threading.Lock()
        self._long = threading.Semaphore(1)      # 긴 관리자 명령은 한 번에 하나 (실행기 스레드가 바닥나지 않게)
        self.job = None                          # 지금 기다리는 Action 작업 (한 번에 하나)
        self.on_status_change = None             # RobotStatus 발행 (바뀔 때만)
        self._last_detail = None
        self._wrap()

    # ---------------------------------------------------------------- 출력 끼우기
    def _wrap(self):
        o = self.out
        admin_result, done, progress, reject, detail = o.admin_result, o.done, o.progress, o.reject, o.detail

        def _admin_result(cid, cmd, ok, msg):
            with self._lock:
                w = self._admin.get(cid)
            if w is not None:
                w[1] = (bool(ok), str(msg))
                w[0].set()
            if not (isinstance(cid, str) and cid.startswith(SRV_CID_PREFIX)):
                admin_result(cid, cmd, ok, msg)

        def _done(ok):
            j = self.job
            if j is not None and (j['submitting'] or j['submitted']) and j['result'] is None:
                j['result'] = (bool(ok), '' if ok else 'fail', '')
                j['event'].set()
            done(ok)

        def _progress(n):
            j = self.job
            if j is not None:
                j['progress'] = int(n)
            progress(n)

        def _reject(why):
            j = self.job
            if j is not None and (j['submitting'] or j['submitted']) and j['result'] is None:
                j['result'] = (False, 'reject', str(why))
                j['event'].set()
            reject(why)

        def _detail(d):
            j = self.job
            if j is not None:
                j['detail'] = d
            if detail is not None:
                detail(d)
            key = (d.get('state'), d.get('pen'), d.get('error'), d.get('stroke'), d.get('strokes'), d.get('paused'))
            if key != self._last_detail:        # 같은 내용이면 다시 안 보냄 (1초 방송은 robot_status가 맡음)
                self._last_detail = key
                if self.on_status_change is not None:
                    self.on_status_change(d)

        o.admin_result, o.done, o.progress, o.detail = _admin_result, _done, _progress, _detail
        if reject is not None:                   # 없으면 FSM이 done(False)를 부르고 위 _done 훅이 받는다
            o.reject = _reject

    # ---------------------------------------------------------------- 서비스: 관리자 명령
    def admin(self, fsm, cmd, timeout_s=None):
        """명령 하나를 FSM에 넣고 결과를 기다린다 → (ok, message). 실행기 스레드(재진입 그룹)에서 부른다."""
        long_cmd = cmd not in SHORT_CMDS
        if long_cmd and not self._long.acquire(blocking=False):
            return False, '앞 관리자 명령을 처리하는 중 (끝난 뒤 다시)'
        cid = f'{SRV_CID_PREFIX}{next(self._ids)}'
        w = [threading.Event(), (False, '')]
        with self._lock:
            self._admin[cid] = w
        try:
            fsm.submit_admin(cid, cmd)
            t = admin_timeout_s(cmd) if timeout_s is None else timeout_s
            if not w[0].wait(t):
                return False, f'{int(t)}초 안에 결과 없음 (로봇 노드 로그 확인)'
            return w[1]
        finally:
            with self._lock:
                self._admin.pop(cid, None)
            if long_cmd:
                self._long.release()

    # ---------------------------------------------------------------- Action: 글씨·초상화 작업
    def start_job(self, fsm, kind, text, portrait=None):
        """작업을 넣는다. 바로 거절되면 (False, 'reject', 이유), 넣었으면 None. 그 뒤 job["event"]를 기다리고 end_job()."""
        with self._lock:
            if self.job is not None:
                return False, 'reject', '다른 작업을 기다리는 중'
            self.job = j = {'event': threading.Event(), 'result': None, 'progress': 0, 'detail': None,
             'submitting': True, 'submitted': False, 't0': time.monotonic()}
        taken = fsm.submit_portrait(portrait) if kind == 'portrait' else fsm.submit_text(text)
        if not taken:                            # FSM이 이 주문을 받지 않음 (바로 거절 또는 쓰는 중이라 무시, E10)
            self.job = None
            r = j['result']                      # 그 사이 들어온 다른 작업의 done은 버리고 거절 이유만 쓴다
            return r if r is not None and r[1] == 'reject' else (False, 'reject', '다른 작업 중')
        j['submitted'] = True                    # 받은 뒤로는 done·reject가 이 주문 것 (FSM은 한 번에 한 주문)
        j['submitting'] = False
        return None                              # 받자마자 끝났어도 결과는 job['result']에 있고 event가 켜져 있다

    def end_job(self):
        self.job = None


def make_ros_api(node, fsm, hooks, log=print):
    """서비스·Action·상태 토픽을 node에 만든다. interfaces가 없으면 None (토픽만으로 돈다)."""
    try:
        from hanseokbot_interfaces.action import WriteJob
        from hanseokbot_interfaces.msg import RobotStatus
        from hanseokbot_interfaces.srv import AdminCommand
    except ImportError as e:
        log(f'hanseokbot_interfaces 없음 ({e}) → 서비스·Action 없이 토픽만 (colcon build 뒤 install/setup.bash를 source하면 켜짐)')
        return None
    import json

    from rclpy.action import ActionServer, CancelResponse, GoalResponse
    from rclpy.callback_groups import ReentrantCallbackGroup
    from rclpy.qos import DurabilityPolicy, QoSProfile

    group = ReentrantCallbackGroup()
    status_pub = node.create_publisher(RobotStatus, TOPIC_STATUS,
                                       QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL))

    def publish_status(d):
        m = RobotStatus()
        m.stamp = node.get_clock().now().to_msg()
        m.hmi_state = str(d.get('status') or '')
        m.fsm_state = str(d.get('state') or '')
        m.pen_at = str(d.get('pen') or '')
        m.job_text = str(d.get('text') or '')
        m.stroke, m.strokes = int(d.get('stroke') or 0), int(d.get('strokes') or 0)
        m.error_code = str(d.get('code') or '')
        m.error_message = str(d.get('error') or '')
        m.paused = bool(d.get('paused'))
        status_pub.publish(m)
    hooks.on_status_change = publish_status

    def on_admin(req, res):
        res.ok, res.message = hooks.admin(fsm, req.cmd.strip())
        return res
    srv = node.create_service(AdminCommand, SRV_ADMIN, on_admin, callback_group=group)

    def on_goal(goal):
        if hooks.job is not None:
            return GoalResponse.REJECT                     # 한 번에 하나
        if goal.kind not in ('text', 'portrait'):
            return GoalResponse.REJECT
        return GoalResponse.ACCEPT

    def on_cancel(_goal_handle):
        return CancelResponse.ACCEPT

    def execute(gh):
        g = gh.request
        res = WriteJob.Result()
        t0 = time.monotonic()
        portrait = None
        if g.kind == 'portrait':
            try:
                portrait = json.loads(g.portrait_json)
                if not isinstance(portrait, dict):
                    raise TypeError
            except (ValueError, TypeError):
                gh.abort()
                res.ok, res.code, res.message = False, 'reject', '초상화 작업 형식이 아님'
                return res
        early = hooks.start_job(fsm, g.kind, g.text, portrait)
        if early is not None:
            gh.abort()
            res.ok, res.code, res.message = early
            return res
        j, last, cancelled = hooks.job, None, False
        try:
            while not j['event'].wait(WAIT_STEP_S):
                if gh.is_cancel_requested and not cancelled:
                    cancelled = True
                    fsm.submit_admin(None, 'stop')        # 관리자 정지와 같음 → write_done(false)로 끝남
                d = j['detail'] or {}
                fb = (d.get('state'), d.get('stroke'), d.get('strokes'), j['progress'])
                if fb != last:                            # 바뀔 때만 진행 보냄
                    last = fb
                    f = WriteJob.Feedback()
                    f.fsm_state = str(fb[0] or '')
                    f.stroke, f.strokes, f.progress = int(fb[1] or 0), int(fb[2] or 0), int(fb[3] or 0)
                    f.total = len(g.text.replace(' ', '')) if g.kind == 'text' else 0
                    gh.publish_feedback(f)
                if time.monotonic() - t0 > JOB_TIMEOUT_S:
                    j['result'] = (False, 'timeout', f'{int(JOB_TIMEOUT_S)}초 안에 끝나지 않음')
                    break
        finally:
            hooks.end_job()
        ok, code, msg = j['result']
        if ok:
            gh.succeed()
        elif cancelled:
            gh.canceled()
            code, msg = 'cancel', '취소(정지)'
        else:
            gh.abort()
            if not msg:
                msg = str((j['detail'] or {}).get('error') or '작업 실패')
        res.ok, res.code, res.message, res.elapsed_s = ok, code, msg, float(time.monotonic() - t0)
        return res

    act = ActionServer(node, WriteJob, ACTION_WRITE, execute_callback=execute, goal_callback=on_goal,
                       cancel_callback=on_cancel, callback_group=group)
    log(f'서비스 {SRV_ADMIN}, Action {ACTION_WRITE}, 상태 {TOPIC_STATUS} 켬')
    return {'service': srv, 'action': act, 'status': status_pub}
