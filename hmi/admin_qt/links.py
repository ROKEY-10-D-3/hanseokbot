"""links.py — 앱과 로봇 사이의 연결 두 가지 (같은 시그널·메서드)

RosLink  rclpy로 ROS2와 직접 통신. rclpy는 별도 스레드에서 spin하고, 콜백은 Qt 시그널만 emit한다.
         Qt는 다른 스레드에서 emit된 시그널을 받는 쪽(메인 스레드)의 이벤트 루프로 넘겨 처리하므로
         화면 위젯은 언제나 메인 스레드에서만 만진다.
SimLink  ROS 없이 화면만 확인할 때(--sim). 앱 안에서 fake_robot.py와 같은 동작을 흉내 낸다.

시그널
  status(str)            robot_status (idle / writing / busy / error)
  result(dict)           admin_result JSON {"id","cmd","ok","msg"}
  progress(int) done(bool) pen(bool)   관람객 작업 표시용
  stop_done(bool, str)   정지 서비스 응답 (성공 여부, 설명)
"""
import itertools
import json
import threading
import time

from PyQt5.QtCore import QObject, QTimer, pyqtSignal

from . import config

_ids = itertools.count(int(time.time() * 1000))   # 웹과 같은 꼴(ms 시각)의 명령 id, 같은 실행 안에서 겹치지 않게


class LinkBase(QObject):
    status = pyqtSignal(str)
    result = pyqtSignal(dict)
    progress = pyqtSignal(int)
    done = pyqtSignal(bool)
    pen = pyqtSignal(bool)
    stop_done = pyqtSignal(bool, str)

    name = "?"

    def send_cmd(self, cmd):
        """명령을 보내고 id를 돌려준다. 못 보내면 None"""
        raise NotImplementedError

    def call_stop(self):
        """정지 서비스를 부른다. 결과는 stop_done 시그널로"""
        raise NotImplementedError

    def listeners(self):
        """admin_cmd를 구독하는 노드 수 (모르면 -1)"""
        return -1

    def stop_ready(self):
        """정지 서비스가 보이는지 (모르면 None)"""
        return None

    def shutdown(self):
        pass


class RosLink(LinkBase):
    name = "ROS 2 (rclpy)"

    def __init__(self, topics=None, stop_service=None):
        super().__init__()
        import rclpy
        from rclpy.executors import SingleThreadedExecutor
        from rclpy.node import Node
        from std_msgs.msg import Bool, Int32, String

        self._rclpy, self._String = rclpy, String
        T = dict(config.TOPICS, **(topics or {}))
        self.topics = T
        self.stop_service = stop_service or config.STOP_SERVICE
        rclpy.init()
        self.node = Node("hanseokbot_admin_qt")
        n = self.node
        self.pub_cmd = n.create_publisher(String, T["ADMIN_CMD"], 10)
        n.create_subscription(String, T["ADMIN_RESULT"], self._on_result, 10)
        n.create_subscription(String, T["ROBOT_STATUS"], lambda m: self.status.emit(m.data), 10)
        n.create_subscription(Int32, T["WRITE_PROGRESS"], lambda m: self.progress.emit(m.data), 10)
        n.create_subscription(Bool, T["WRITE_DONE"], lambda m: self.done.emit(m.data), 10)
        n.create_subscription(Bool, T["PEN_DROPPED"], lambda m: self.pen.emit(m.data), 10)

        # 정지 서비스: dsr_msgs2가 없으면(ws_dsr를 source 안 함) 앱은 켜고 정지만 못 한다고 알린다
        self.MoveStop, self.stop_client, self.stop_err = None, None, ""
        try:
            from dsr_msgs2.srv import MoveStop
            self.MoveStop = MoveStop
            self.stop_client = n.create_client(MoveStop, self.stop_service)
        except ImportError as e:
            self.stop_err = f"dsr_msgs2를 못 불러옴({e}) — ws_dsr를 source한 터미널에서 앱을 실행하세요"
            n.get_logger().error(self.stop_err)

        self.executor = SingleThreadedExecutor()
        self.executor.add_node(n)
        self.thread = threading.Thread(target=self._spin, name="rclpy-spin", daemon=True)
        self.thread.start()

    def _spin(self):
        try:
            self.executor.spin()
        except Exception as e:  # shutdown 중 나오는 예외는 무시 (ExternalShutdownException 등)
            if self._rclpy.ok():
                self.node.get_logger().error(f"spin 중단: {e!r}")

    def _on_result(self, msg):
        try:
            r = json.loads(msg.data)
            if not isinstance(r, dict):
                raise ValueError
        except ValueError:
            r = {"msg": msg.data}
        self.result.emit(r)

    def send_cmd(self, cmd):
        if not self._rclpy.ok():
            return None
        cid = next(_ids)
        self.pub_cmd.publish(self._String(data=json.dumps({"id": cid, "cmd": cmd})))
        return cid

    def listeners(self):
        # /admin_cmd를 구독하는 노드 수 = 명령을 받을 로봇 노드가 살아 있는지 (ros2 topic echo도 1개로 셈)
        return self.pub_cmd.get_subscription_count() if self._rclpy.ok() else 0

    def stop_ready(self):
        return bool(self.stop_client and self.stop_client.service_is_ready())

    def call_stop(self):
        # 바로 알 수 있는 실패도 이벤트 루프 다음 차례에 알린다 (부른 쪽이 준비를 마친 뒤 받도록)
        if self.stop_client is None:
            return self._fail_soon(self.stop_err)
        if not self.stop_client.service_is_ready():
            return self._fail_soon(f"정지 서비스 {self.stop_service} 가 보이지 않음 (드라이버·이름공간 확인)")
        req = self.MoveStop.Request()
        req.stop_mode = config.STOP_MODE
        fut = self.stop_client.call_async(req)

        # 이 콜백은 rclpy spin 스레드에서 불린다. 위젯을 직접 만지지 않고 시그널만 emit →
        # Qt가 메인 스레드 이벤트 루프로 넘겨 app.on_stop_done을 부른다 (스레드 안전).
        def on_done(f):
            try:
                ok = bool(f.result().success)
                self.stop_done.emit(ok, "정지 서비스 응답: 성공" if ok else "정지 서비스 응답: success=false")
            except Exception as e:
                self.stop_done.emit(False, f"정지 서비스 오류: {e!r}")
        fut.add_done_callback(on_done)

    def _fail_soon(self, msg):
        QTimer.singleShot(0, lambda: self.stop_done.emit(False, msg))

    def shutdown(self):
        if self._rclpy.ok():
            self.executor.shutdown(timeout_sec=1.0)
            self.node.destroy_node()
            self._rclpy.shutdown()
        self.thread.join(timeout=2.0)


class SimLink(LinkBase):
    """ROS 없이 화면 확인용. fake_robot.py와 같은 규칙(쓰는 중·동작 중 거절, busy 상태)"""
    name = "시뮬레이션 (ROS 없음)"
    SEC = {"home": 3.0, "lift": 1.5, "pen_pick": 6.0, "pen_place": 6.0, "grip_open": 1.0, "grip_close": 1.0}

    def __init__(self, speed=1.0):
        super().__init__()
        self.speed = speed
        self.state = "idle"
        self.job = None            # QTimer (관리자 동작)
        self.silent = False        # True면 결과를 안 보냄 (응답 없음 시험)
        self.beat = QTimer(self, interval=1000, timeout=lambda: self.status.emit(self.state))
        self.beat.start()
        QTimer.singleShot(0, lambda: self.status.emit(self.state))

    def _set(self, s):
        self.state = s
        self.status.emit(s)

    def _reply(self, cid, cmd, ok, msg):
        if not self.silent:
            self.result.emit({"id": cid, "cmd": cmd, "ok": ok, "msg": msg})

    def send_cmd(self, cmd):
        cid = next(_ids)
        QTimer.singleShot(50, lambda: self._handle(cid, cmd))
        return cid

    def _handle(self, cid, cmd):
        if cmd == "stop":
            self._cancel(); self._set("idle")
            return self._reply(cid, cmd, True, "남은 동작 취소")
        if cmd in ("pause", "resume"):
            return self._reply(cid, cmd, True, "일시정지" if cmd == "pause" else "재개")
        if cmd not in self.SEC:
            return self._reply(cid, cmd, False, f"모르는 명령 {cmd}")
        if self.state in ("writing", "busy") or self.job:
            return self._reply(cid, cmd, False, "작업 중이라 거절")
        self._set("busy")

        def finish():
            self.job = None
            self._set("idle")
            self._reply(cid, cmd, True, "완료")
        self.job = QTimer(self, singleShot=True, timeout=finish)
        self.job.start(int(self.SEC[cmd] * 1000 / self.speed))

    def _cancel(self):
        if self.job:
            self.job.stop()
            self.job = None

    def listeners(self):
        return 1

    def stop_ready(self):
        return True

    def call_stop(self):
        self._cancel()
        self._set("idle")
        QTimer.singleShot(200, lambda: self.stop_done.emit(True, "정지 서비스 응답: 성공 (시뮬레이션)"))

    # 시뮬레이션 전용: 이상 상황 흉내 (메뉴에서 부름)
    def sim_writing(self):
        self._cancel(); self._set("writing")

    def sim_error(self):
        self._cancel(); self._set("error")

    def sim_idle(self):
        self._set("idle"); self.pen.emit(False)

    def sim_pen(self):
        self._cancel(); self._set("error"); self.pen.emit(True)
