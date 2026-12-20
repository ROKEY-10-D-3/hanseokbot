#!/usr/bin/env python3
"""hanseokbot_node.py — 한석봇 로봇 노드. hmi/tools/fake_robot.py 자리에 들어가는 진짜 노드.

설계: docs/FSM_DESIGN.md 6절 (스레드 셋), HMI 규약: hmi/INTEGRATION.md §2·§2-1, 토픽 이름: hmi_topics.py.

  받는 일꾼 (rclpy 실행기, 스레드 4개)  write_text·admin_cmd 구독, 서비스·Action(ros_api.py) → FSM 큐에 넣기만, 1초마다 상태·낙하 발행
  일하는 일꾼 (FSM 스레드)          fsm_core.HanseokFSM.run_forever — 로봇 동작은 이 스레드에서만
  지켜보는 일꾼 (감시 스레드)       real: 드라이버 상태 토픽 (robot_watch.py)

실행 (ROS 2 Jazzy, ROS_DOMAIN_ID 맞추기. 화면 쪽은 hmi/server.py(로봇 게이트웨이 포함))
  python3 ros2_ws/tools/hanseokbot_node.py                         # 가짜 로봇 동작 (기본, 드라이버 필요 없음)
  python3 ros2_ws/tools/hanseokbot_node.py --ros-args -p char_sec:=0.5
  python3 ros2_ws/tools/hanseokbot_node.py --ros-args -p robot:=real   # 실제 로봇 (sod + 브링업 필요, real_io.py)

종료: Ctrl+C 한 번. 하던 동작이 있으면 정지(move_stop)를 부르고, 쓰는 중이었으면 write_done(false).
  [확인 필요] 실제 로봇에서 Ctrl+C 뒤 정지 서비스 호출이 되는지 (rclpy 신호 처리를 끄고 init해서 되도록 했음).
"""
from __future__ import annotations

import json
import signal
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import event_log  # noqa: E402
import fsm_core as F  # noqa: E402
import hmi_topics as T  # noqa: E402


ADMIN_KO = {'home': '홈 이동', 'lift': '위로 올리기', 'pen_pick': '펜 들기', 'pen_place': '펜 꽂기', 'grip_open': '그리퍼 열기',
            'grip_close': '그리퍼 닫기', 'reconnect': '로봇 다시 연결',
            'authority_take': '제어권 가져오기', 'authority_give': '펜던트에 넘기기', 'stop': '정지'}


# ---------------------------------------------------------------- ROS와 무관한 연결부 (pytest로 확인)

class Bridge:
    """토픽 ↔ FSM 연결. publish(key, value)만 받으면 되므로 rclpy 없이 시험할 수 있다."""

    def __init__(self, publish, log=print):
        self.publish = publish
        self.log = log

    def outputs(self, reject_topic=False) -> F.Outputs:
        p = self.publish
        o = F.Outputs(
            status=lambda s: p('robot_status', s),
            progress=lambda n: p('write_progress', int(n)),
            done=lambda ok: p('write_done', bool(ok)),
            pen_dropped=lambda v: p('pen_dropped', bool(v)),
            admin_result=lambda cid, cmd, ok, msg: p('admin_result', json.dumps(
                {'id': cid, 'cmd': cmd, 'ok': bool(ok), 'msg': msg}, ensure_ascii=False)),
            log=self.log,
            detail=lambda d: p('robot_detail', json.dumps(d, ensure_ascii=False)),
        )
        if reject_topic:
            o.reject = lambda why: p('write_rejected', why)
        return o

    @staticmethod
    def on_write_text(fsm: F.HanseokFSM, data: str):
        fsm.submit_text(data)

    @staticmethod
    def on_draw_portrait(fsm, data: str):
        """/hanseokbot/draw_portrait {"id","name","total","job"} (12/15, INTEGRATION §2-2). JSON이 아니면 거절."""
        try:
            msg = json.loads(data)
            job = msg['job']
            if not isinstance(job, dict):
                raise TypeError('job이 객체가 아님')
            job.setdefault('total', msg.get('total'))
        except (ValueError, KeyError, TypeError) as e:
            fsm.out.log(f'초상화 메시지 형식 오류: {e}')
            return fsm._reject('초상화 작업 형식이 아님')
        fsm.submit_portrait(job)

    @staticmethod
    def on_admin_cmd(fsm: F.HanseokFSM, data: str):
        """{"id": n, "cmd": "home"}. JSON이 아니면 문자열 전체를 명령으로 본다 (fake_robot과 같음)."""
        try:
            m = json.loads(data)
            if not isinstance(m, dict):
                raise ValueError
        except ValueError:
            m = {'cmd': data}
        cid, cmd = m.get('id'), str(m.get('cmd') or '')
        fsm.submit_admin(cid, cmd)


def sim_command(fsm: F.HanseokFSM, io, key: str, log=print):
    """시험용 (키보드 명령은 12/17에 뺌): 글자 하나 → 감시 깃발 / 다음 동작 실패 흉내. 처리했으면 True."""
    if key == 'p':
        fsm.raise_fault(F.RobotFault('E6', '붓펜 낙하 (흉내)'))
    elif key == 'e':
        fsm.raise_fault(F.RobotFault('E4', '보호정지 (흉내)', can_move=False))
    elif key == 'c':
        io.comm_lost_next()
    elif key == 'n':
        io.fail_next('pick', F.NoPen())
    elif key == 'g':
        io.fail_next('pick', F.GraspFailed())
    elif key == 'r':
        io.fail_next('plan', F.Reject('거절 흉내'))
    elif key == 'x':
        io.estop = not io.estop
        log(f'비상정지 흉내: {"누름" if io.estop else "풂"}')
    elif key == 's':
        log(f'상태 {fsm.state.value}, 펜 {fsm.pen_at.value}, 오류 {fsm.error_msg or "-"}')
    else:
        return False
    return True


def load_glyph_set():
    """노드 쪽 글자 검사 (INTEGRATION 약속 5): 채택 글자 데이터에 있는 글자. 못 읽으면 None(검사는 plan에 맡김)."""
    try:
        import write_text as WT
        return set(WT.load_glyphs())
    except Exception as e:  # noqa: BLE001
        print(f'글자 데이터를 못 읽음 ({e}) → 글자 검사는 경로 계산 때 함')
        return None


# ---------------------------------------------------------------- rclpy 노드

class StatusBeat:
    """1초 상태 발행 지킴이 (실행기 타이머 콜백). FSM 스레드와 상관없이 돈다.
    - fsm.heartbeat()가 예외를 내도 삼킨다: 타이머 콜백에서 예외가 나면 실행기(spin)가 멈춰 발행이 끊긴다.
    - 실제 간격이 STATUS_GAP_WARN_S보다 길면 경고: 실행기가 다른 콜백에 막혔다는 뜻 (화면 잠금 5초 전에 알기).
    ⚠ 이 발행을 없애거나 주기를 늘리면 화면이 '로봇 응답 없음'으로 계속 잠긴다 → hmi/static/js/config.js
      ROBOT_STATUS_STALE_MS도 같이 볼 것 (hmi/INTEGRATION.md §2 약속 6)."""

    def __init__(self, fsm, warn=print, clock=time.monotonic, gap_warn_s=None):
        self.fsm, self.warn, self.clock = fsm, warn, clock
        self.gap_warn_s = T.STATUS_GAP_WARN_S if gap_warn_s is None else gap_warn_s
        self.last = None
        self.count = 0
        self.t0 = clock()
        self.init_warned = False

    def __call__(self):
        now = self.clock()
        if self.last is not None and now - self.last > self.gap_warn_s:
            self.warn(f'상태 발행 간격 {now - self.last:.1f}초 (기준 {T.STATUS_PERIOD_S:g}초): 실행기가 막혔음. '
                      '5초 넘으면 화면이 로봇 응답 없음으로 잠김')
        self.last = now
        if not self.init_warned and getattr(self.fsm, 'state', None) == F.State.INIT and now - self.t0 > T.INIT_WARN_S:
            self.init_warned = True          # 12/15 실기: 드라이버 첫 요청 응답을 잃으면 INIT에서 멈춤 (화면은 응답 없음 잠금)
            self.warn(f'{now - self.t0:.0f}초째 INIT(드라이버 연결 중): 드라이버가 답하지 않으면 '
                      '잠시 뒤 오류로 바뀜 → 관리자 "로봇 다시 연결"')
        try:
            self.fsm.heartbeat()
            self.count += 1
        except Exception as e:  # noqa: BLE001
            self.warn(f'상태 발행 실패: {e!r}')


def gripper_watch_warnings(watch, find_spec=None):
    """그리퍼 폭 감시가 꺼져 있는지 알리는 문장들 (8차 실기 12/15: OnRobot 드라이버가 pymodbus 없이 죽어
    /onrobot_joint_states가 안 나왔는데 노드는 조용했음). watch=None이면 시작 때 검사(pymodbus 설치 여부)만."""
    import importlib.util
    find_spec = find_spec or importlib.util.find_spec
    out = []
    if watch is None:
        if find_spec('pymodbus') is None:
            out.append('pymodbus 없음: OnRobot 그리퍼 드라이버가 시작 못 해 /onrobot_joint_states가 안 나올 수 있음 '
                       '→ 붓펜 낙하 감시(E6) 꺼짐. 설치 방법: ros2_ws/README.md "그리퍼 드라이버(pymodbus)"')
    elif watch.width(max_age=float('inf')) is None:
        out.append(f'{T.GRIP_WATCH_CHECK_S:g}초 동안 /onrobot_joint_states 안 옴 → 그리퍼 폭·붓펜 낙하 감시(E6) 꺼짐, '
                   '펜 위치는 기록 파일(ros2_ws/state/pen_state.json)로 판단. 드라이버 로그에서 pymodbus 오류 확인')
    return out


def main(argv=None):
    import rclpy
    from rclpy.executors import MultiThreadedExecutor
    from rclpy.node import Node
    from rclpy.signals import SignalHandlerOptions
    from std_msgs.msg import Bool, Int32, String

    MSG = {'std_msgs/String': String, 'std_msgs/Int32': Int32, 'std_msgs/Bool': Bool}

    # 신호 처리를 끄면 Ctrl+C가 KeyboardInterrupt로만 오고 rclpy 컨텍스트는 살아 있어, 종료 전에 정지를 부를 수 있다
    # (dsr_robot.py·pen_station.py와 같은 방식). [확인 필요: 실기]
    rclpy.init(args=argv, signal_handler_options=SignalHandlerOptions.NO)
    node = Node('hanseokbot_node')
    node.declare_parameter('robot', 'sim')               # sim / real
    node.declare_parameter('smooth_air', False)
    node.declare_parameter('char_sec', 1.5)              # sim: 글자당 초 (fake_robot과 같음)
    node.declare_parameter('place_after_job', True)      # 쓸 때마다 뽑고 꽂기 (12/15 사용자 결정). false면 쥔 채 홈 대기
    node.declare_parameter('reject_topic', True)         # 거절 전용 토픽 /hanseokbot/write_rejected (2026-12-14 결정). false면 write_done(false)
    robot = node.get_parameter('robot').value
    log = node.get_logger().info

    outs = ['write_progress', 'write_done', 'pen_dropped', 'robot_status', 'admin_result', 'robot_detail']
    if node.get_parameter('reject_topic').value:
        outs.append('write_rejected')
    pubs = {k: node.create_publisher(MSG[T.TOPICS[k][1]], T.name(k), 10) for k in outs}

    def publish(key, value):
        pubs[key].publish(MSG[T.TOPICS[key][1]](data=value))

    bridge = Bridge(publish, log=log)
    out = bridge.outputs(reject_topic='write_rejected' in pubs)
    cfg = F.Config(glyphs=load_glyph_set(), place_after_job=bool(node.get_parameter('place_after_job').value))

    if robot == 'real':
        import real_io                                    # 3단계: 실제 로봇 동작 (DSR 노드는 따로 만든다)
        import robot_watch
        watch = robot_watch.Watcher(node)                    # 그리퍼 폭·드라이버 끊김 토픽 → 깃발 (받는 일꾼 스레드에서 콜백)
        for m in gripper_watch_warnings(None):
            node.get_logger().warning(m)
        grip_check = {}

        def _check_grip_watch():                          # 한 번만: 폭이 안 오면 경고
            grip_check['t'].cancel()
            for m in gripper_watch_warnings(watch):
                node.get_logger().warning(m)
        grip_check['t'] = node.create_timer(T.GRIP_WATCH_CHECK_S, _check_grip_watch)
        io = real_io.RealIO(log=log, watcher=watch)
        io.smooth_air = node.get_parameter('smooth_air').value is True
        log('글씨 획 사이 부드러운 이동: ' + ('늘 켬 (실행 명령 smooth_air:=true)' if io.smooth_air else '설정 탭(options.json smooth_air)을 따름'))
    elif robot == 'sim':
        import sim_io
        import path_planner
        glyphs = {}

        def stroke_counts(text):                          # 화면 미리보기와 같은 글자 획 수 (연습에서도 획이 맞게 그려짐)
            if not glyphs:
                import write_text as WT
                glyphs.update(WT.load_glyphs())
            cfg_, ws_ = path_planner.load_setup()
            w = path_planner.Writer(cfg_, ws_, glyphs=glyphs, opts=path_planner.load_opts(lambda m: None))
            return [len(strokes) for _, strokes in w.plan(text).chars]
        io = sim_io.SimIO(char_sec=float(node.get_parameter('char_sec').value), log=log, stroke_counts=stroke_counts)
        watch = None
    else:
        raise SystemExit(f'robot 파라미터는 sim / real (받은 값 {robot!r})')

    # 사건 기록 (관리자 '기록 > 사건'): 관리자 창이 꺼져 있어도 무슨 일·원인·할 일이 남게 노드가 쓴다 (12/16)
    ev = event_log.EventLog(warn=node.get_logger().warning)
    mode = {'real': '로봇', 'sim': '가짜 로봇'}[robot]
    ev.add('system', 'info', f'로봇 노드 시작 ({mode})')
    out.error = ev.error
    publish_result = out.admin_result

    def admin_result(cid, cmd, ok, msg):
        if cmd in ADMIN_KO and not (cmd == 'stop' and cid is None):     # 노드를 끌 때 스스로 부르는 정지는 뺌
            ev.admin(ADMIN_KO[cmd], ok, msg)
        publish_result(cid, cmd, ok, msg)
    out.admin_result = admin_result
    import ros_api
    hooks = ros_api.FsmHooks(out)                         # 서비스·Action이 결과를 기다리게 출력에 끼움 (토픽 발행은 그대로)
    fsm = F.HanseokFSM(io, out, cfg, on_record=ev.record)
    if robot == 'real':
        from dsr_msgs2.msg import RobotError
        node.create_subscription(RobotError, T.DSR_ERROR_TOPIC, lambda m: ev.alarm(
            m.level, m.code, ' / '.join(x for x in (m.msg1, m.msg2, m.msg3) if x)), 10)
    if watch is not None:
        watch.attach(fsm)

    node.create_subscription(String, T.name('write_text'), lambda m: Bridge.on_write_text(fsm, m.data), 10)
    node.create_subscription(String, T.name('admin_cmd'), lambda m: Bridge.on_admin_cmd(fsm, m.data), 10)
    node.create_subscription(String, T.name('draw_portrait'), lambda m: Bridge.on_draw_portrait(fsm, m.data), 10)
    # ⚠ 1초 상태 발행: 화면은 5초 안 오면 잠근다 (config.js ROBOT_STATUS_STALE_MS). 지우거나 주기를 늘리지 말 것
    node.create_timer(T.STATUS_PERIOD_S, StatusBeat(fsm, warn=node.get_logger().warning))

    ros_api.make_ros_api(node, fsm, hooks, log=log)      # 서비스 /hanseokbot/admin · Action /hanseokbot/write_job (interfaces 있을 때)

    stop_now = lambda: None  # noqa: E731
    if robot == 'real':                       # 끌 때 쓰는 정지: FSM이 긴 이동·꽂기 안에 있어도 바로 나가게 따로 부른다 (12/17)
        from dsr_msgs2.srv import MoveStop
        stop_cli = node.create_client(MoveStop, T.SRV_STOP)

        def stop_now():
            if stop_cli.service_is_ready():
                stop_cli.call_async(MoveStop.Request(stop_mode=1))      # DR_QSTOP (화면 정지 버튼과 같은 값)

    stop = threading.Event()
    worker = threading.Thread(target=fsm.run_forever, args=(stop,), name='fsm', daemon=True)
    worker.start()
    log(f'hanseokbot_node 시작 (robot={robot}): {T.name("write_text")}, {T.name("admin_cmd")} 기다림')

    # 터미널 키 명령은 없앰 (12/17 사용자: 키보드 조작 없음). sim 고장 흉내는 sim_command()로 시험에서만

    # 멀티스레드 실행기: 서비스·Action 콜백이 결과를 기다리는 동안에도 1초 상태 발행·구독이 돈다.
    # 로봇을 움직이는 것은 여전히 FSM 스레드 하나. 스레드 수는 고정 (ros_api.EXECUTOR_THREADS)
    ex = MultiThreadedExecutor(num_threads=ros_api.EXECUTOR_THREADS)
    ex.add_node(node)
    try:
        while rclpy.ok() and not stop.is_set():
            ex.spin_once(timeout_sec=0.2)
    except KeyboardInterrupt:
        signal.signal(signal.SIGINT, signal.SIG_IGN)     # launch가 Ctrl+C를 한 번 더 보내도 아래 정지 처리는 끝까지 (12/18 가상 MSI)
        try:
            log('Ctrl+C: 하던 동작이 있으면 정지하고 끝냄')
        except Exception:  # noqa: BLE001  (rclpy가 이미 꺼졌으면 로그만 못 남김)
            pass
    finally:
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        fsm.submit_admin(None, 'stop')                    # 하던 일이 있으면 E17 → stop_motion, 쓰는 중이면 write_done(false)
        for i in range(80):                               # 동작이 멈추고 결과를 발행할 시간 (최대 8초). 꽂기는 여러 단계라 1초마다 다시
            if not fsm._busy_kind:
                break
            if i % 10 == 0:
                stop_now()
            ex.spin_once(timeout_sec=0.1)
        stop.set()
        worker.join(timeout=3.0)
        if hasattr(io, 'close'):
            io.close()
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main(sys.argv)
