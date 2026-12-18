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
  robot(dict)            두산 로봇 상태 {"state": int, "mode": int, "pos": [x,y,z,a,b,c]} (poll_robot이 1초마다)
  alarm(dict)            두산 알람 {"level","group","code","msg"} (/dsr01/error)
  control_done(bool,str) 복구 명령(SetRobotControl) 결과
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
    robot = pyqtSignal(dict)
    alarm = pyqtSignal(dict)
    joints = pyqtSignal(list)          # 관절 각 [rad] ×6 (운영 화면 J1~J6)
    detail = pyqtSignal(dict)          # 로봇 노드 상세 상태 JSON (글자·획·오류)
    control_done = pyqtSignal(bool, str)
    authority = pyqtSignal(str)            # 제어권 (pc·pendant·…), 패치한 드라이버에서만 옴

    name = "?"

    def poll_robot(self):
        """두산 로봇 상태·모드·자세를 읽어 robot 시그널로 (모르면 아무것도 안 함)"""

    def robot_control(self, code):
        """SetRobotControl (2 보호정지 해제, 3 서보 켜기). 결과는 control_done으로"""
        QTimer.singleShot(0, lambda: self.control_done.emit(False, "이 연결에서는 지원하지 않음"))

    def dsr_ready(self):
        """두산 상태 서비스가 보이는지 (모르면 None)"""
        return None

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
        from rclpy.qos import DurabilityPolicy, QoSProfile
        n.create_subscription(String, config.DSR_AUTHORITY_TOPIC, lambda m: self.authority.emit(m.data),
                              QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL))
        if T.get("ROBOT_DETAIL"):
            n.create_subscription(String, T["ROBOT_DETAIL"], self._on_detail, 10)
        try:                                   # 관절 각 (두산 드라이버) → 운영 화면 J1~J6. 10 Hz로 줄여서 보냄
            from sensor_msgs.msg import JointState
            self._jt = 0.0
            n.create_subscription(JointState, config.DSR_JOINT_TOPIC, self._on_joints, 10)
        except ImportError:
            pass

        # 관리자 명령 서비스 (12/18): 노드가 서비스를 내면 이것으로, 없으면(빌드 안 함·옛 노드) admin_cmd 토픽으로
        self.AdminCommand, self.admin_client = None, None
        if T.get("ADMIN_SRV"):
            try:
                from hanseokbot_interfaces.srv import AdminCommand
                self.AdminCommand = AdminCommand
                self.admin_client = n.create_client(AdminCommand, T["ADMIN_SRV"])
            except ImportError:
                n.get_logger().info("hanseokbot_interfaces 없음 → 관리자 명령은 admin_cmd 토픽으로")

        # 정지 서비스: dsr_msgs2가 없으면(ws_dsr를 source 안 함) 앱은 켜고 정지만 못 한다고 알린다
        self.MoveStop, self.stop_client, self.stop_err = None, None, ""
        try:
            from dsr_msgs2.srv import MoveStop
            self.MoveStop = MoveStop
            self.stop_client = n.create_client(MoveStop, self.stop_service)
        except ImportError as e:
            self.stop_err = f"dsr_msgs2를 못 불러옴({e}) — ws_dsr를 source한 터미널에서 앱을 실행하세요"
            n.get_logger().error(self.stop_err)

        # 두산 상태·복구 (운영 화면 '복구'). 없으면 표시만 '모름'
        self.dsr, self._polling = {}, False
        try:
            from dsr_msgs2.msg import RobotError
            from dsr_msgs2.srv import GetCurrentPosx, GetLastAlarm, GetRobotMode, GetRobotState, SetRobotControl
            P = config.DSR_PREFIX
            self.dsr = {"state": (GetRobotState, n.create_client(GetRobotState, P + "system/get_robot_state")),
                        "mode": (GetRobotMode, n.create_client(GetRobotMode, P + "system/get_robot_mode")),
                        "pos": (GetCurrentPosx, n.create_client(GetCurrentPosx, P + "aux_control/get_current_posx")),
                        "control": (SetRobotControl, n.create_client(SetRobotControl, P + "system/set_robot_control")),
                        "last_alarm": (GetLastAlarm, n.create_client(GetLastAlarm, P + "system/get_last_alarm"))}
            self._last_alarm_done = False
            n.create_subscription(RobotError, config.DSR_ERROR_TOPIC, lambda m: self.alarm.emit(
                {"level": m.level, "group": m.group, "code": m.code,
                 "msg": " / ".join(x for x in (m.msg1, m.msg2, m.msg3) if x)}), 10)
        except ImportError:
            pass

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

    def _on_detail(self, msg):
        try:
            d = json.loads(msg.data)
            if isinstance(d, dict):
                self.detail.emit(d)
        except ValueError:
            pass

    def _on_joints(self, m):
        now = time.monotonic()
        if now - self._jt < 0.1:
            return
        self._jt = now
        names = list(m.name)
        try:
            q = [m.position[names.index(f"joint_{i}")] for i in range(1, 7)]
        except ValueError:
            q = list(m.position[:6])
        if len(q) == 6:
            self.joints.emit([float(x) for x in q])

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
        if self.admin_client is not None and self.admin_client.service_is_ready():
            fut = self.admin_client.call_async(self.AdminCommand.Request(cmd=cmd))

            def on_done(f, cid=cid, cmd=cmd):            # rclpy spin 스레드 → 시그널만 (토픽 결과와 같은 꼴)
                try:
                    r = f.result()
                    self.result.emit({"id": cid, "cmd": cmd, "ok": bool(r.ok), "msg": r.message})
                except Exception as e:
                    self.result.emit({"id": cid, "cmd": cmd, "ok": False, "msg": f"서비스 오류: {e!r}"})
            fut.add_done_callback(on_done)
            return cid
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

    def dsr_ready(self):
        return bool(self.dsr) and self.dsr["state"][1].service_is_ready()

    def poll_robot(self):
        """상태·모드·자세를 한 번에 물어 셋 다 오면 robot 시그널 (앞 요청이 끝나기 전에는 다시 안 물음)"""
        now = time.monotonic()
        # 드라이버가 멈추면 답이 영영 안 올 수 있다 → 5초 지나면 버리고 다시 묻는다 (12/16: 한 번 잃으면 끝까지 안 물었음)
        if (self._polling and now - self._poll_at < 5.0) or not self.dsr or not self._rclpy.ok():
            return
        self._read_last_alarm()
        ready = {k: v for k, v in self.dsr.items() if k in ("state", "mode", "pos") and v[1].service_is_ready()}
        if not ready:
            return
        self._polling, self._poll_at = True, now
        out, left = {}, set(ready)

        def done(key, f):
            if self._poll_at != now:              # 버린 요청의 늦은 답
                return
            try:
                r = f.result()
                out[key] = (r.robot_state if key == "state" else r.robot_mode if key == "mode"
                            else [round(v, 2) for v in list(r.task_pos_info[0].data)[:6]])
            except Exception:
                out[key] = None
            left.discard(key)
            if not left:
                self._polling = False
                self.robot.emit(out)
        for key, (typ, cli) in ready.items():
            req = typ.Request()
            if key == "pos":
                req.ref = 0                       # 베이스 좌표
            cli.call_async(req).add_done_callback(lambda f, key=key: done(key, f))

    def _read_last_alarm(self):
        """앱을 켜기 전에 난 알람도 보이게, 처음 한 번만 마지막 알람을 읽는다 (그 뒤는 /dsr01/error 토픽)"""
        if self._last_alarm_done or not self.dsr["last_alarm"][1].service_is_ready():
            return
        self._last_alarm_done = True
        typ, cli = self.dsr["last_alarm"]

        def done(f):
            try:
                a = f.result().log_alarm
                if a.index:
                    self.alarm.emit({"level": a.level, "group": a.group, "code": a.index,
                                     "msg": " / ".join(x for x in a.param if x), "last": True})
            except Exception:
                pass
        cli.call_async(typ.Request()).add_done_callback(done)

    def robot_control(self, code):
        if not self.dsr or not self.dsr["control"][1].service_is_ready():
            return QTimer.singleShot(0, lambda: self.control_done.emit(False, "set_robot_control 서비스가 보이지 않음"))
        typ, cli = self.dsr["control"]
        req = typ.Request()
        req.robot_control = int(code)

        def on_done(f):
            try:
                ok = bool(f.result().success)
                self.control_done.emit(ok, "성공" if ok else "success=false (펜던트에서 확인)")
            except Exception as e:
                self.control_done.emit(False, f"오류: {e!r}")
        cli.call_async(req).add_done_callback(on_done)

    def shutdown(self):
        if self._rclpy.ok():
            self.executor.shutdown(timeout_sec=1.0)
            self.node.destroy_node()
            self._rclpy.shutdown()
        self.thread.join(timeout=2.0)


class SimLink(LinkBase):
    """ROS 없이 화면 확인용. fake_robot.py와 같은 규칙(쓰는 중·동작 중 거절, busy 상태)"""
    name = "시뮬레이션 (ROS 없음)"
    SEC = {"home": 3.0, "lift": 1.5, "pen_pick": 6.0, "pen_place": 6.0, "grip_open": 1.0, "grip_close": 1.0,
           "reconnect": 2.0, "authority_take": 1.0, "authority_give": 0.5}

    def __init__(self, speed=1.0):
        super().__init__()
        self.speed = speed
        self.state = "idle"
        self.job = None            # QTimer (관리자 동작)
        self.silent = False        # True면 결과를 안 보냄 (응답 없음 시험)
        self.beat = QTimer(self, interval=1000, timeout=lambda: self.status.emit(self.state))
        self.beat.start()
        self._sim_job = None
        self.jbeat = QTimer(self, interval=300, timeout=self._sim_tick)
        self.jbeat.start()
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
            if self.state == "writing" and self._sim_job:
                self._sim_job["paused"] = cmd == "pause"
                self._emit_job()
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
            if cmd.startswith("authority"):
                self.authority.emit("pc" if cmd.endswith("take") else "handover")
                self._set("idle" if cmd.endswith("take") else "error")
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

    # 두산 상태 흉내: 대기(1). '보호정지 흉내'로 5, 복구 명령으로 다시 1
    dsr_state = 1

    def dsr_ready(self):
        return True

    def poll_robot(self):
        self.robot.emit({"state": self.dsr_state, "mode": 1, "pos": [367.0, 6.5, 420.0, 0.0, 180.0, 0.0]})

    def announce(self):
        self.authority.emit("pc")

    def robot_control(self, code):
        def finish():
            to = {(5, 2): 1, (3, 3): 1, (9, 4): 8, (10, 5): 8, (8, 7): 1}.get((self.dsr_state, code))
            ok = to is not None
            if ok:
                self.dsr_state = to
            self.control_done.emit(ok, "성공 (시뮬레이션)" if ok else "지금 상태에서는 해당 없음 (시뮬레이션)")
        QTimer.singleShot(300, finish)

    def sim_safe_stop(self):
        self._cancel(); self.dsr_state = 5
        self.alarm.emit({"level": 3, "group": 2, "code": 3210,
                         "msg": "Exceed safety joint limit velocity[J1] (시뮬레이션)"})

    def call_stop(self):
        self._cancel()
        self._set("idle")
        QTimer.singleShot(200, lambda: self.stop_done.emit(True, "정지 서비스 응답: 성공 (시뮬레이션)"))

    # 시뮬레이션 전용: 이상 상황 흉내 (메뉴에서 부름)
    HOME_Q = [0.0, 0.0, 1.5708, 0.0, 1.5708, 0.0]

    def _sim_tick(self):
        """가짜 관절 각 (쓰는 중·동작 중이면 조금씩 흔들림) + 쓰는 중 상세 상태"""
        import math
        t = time.monotonic()
        q = list(self.HOME_Q)
        if self.state in ("writing", "busy"):
            q[0] += 0.25 * math.sin(t * 0.8)
            q[1] += 0.20 * math.sin(t * 0.6)
            q[4] += 0.15 * math.sin(t * 0.9)
        self.joints.emit(q)
        if self.state == "writing" and self._sim_job:
            j = self._sim_job
            if not j["paused"]:
                j["stroke"] = min(j["strokes"], j["stroke"] + 1)
            self._emit_job()

    def _emit_job(self):
        self.detail.emit({**self._sim_job, "state": "WRITE", "status": "writing",
                          "chars": self._sim_job["stroke"] // 4, "error": ""})

    def sim_writing(self):
        self._cancel(); self._set("writing")
        self._sim_job = {"text": "사랑해", "stroke": 0, "strokes": 12, "paused": False}
        self._emit_job()

    def sim_error(self):
        self._cancel()
        if self._sim_job:
            self.detail.emit({"state": "ERROR", "status": "error", "text": "", "stroke": 0, "strokes": 0, "chars": 0,
                              "error": "E9 획 끝 들기: 목표에서 493.5 mm 떨어져 멈춤 (시뮬레이션)", "paused": False})
        self._sim_job = None
        self._set("error")

    def sim_idle(self):
        self._set("idle"); self.pen.emit(False)

    def sim_pen(self):
        self._cancel(); self._set("error"); self.pen.emit(True)
