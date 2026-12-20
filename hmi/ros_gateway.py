"""ros_gateway.py — 웹 서버 안의 ROS 게이트웨이 (12/18). 브라우저는 ROS를 모르고 이 서버와 WebSocket 하나로 말한다.

    [브라우저] ──WebSocket /ws/robot──▶ [server.py + Gateway] ──Action·토픽(rclpy)──▶ [hanseokbot_node]

왜: 웹 서버는 화면을 내보내야 해서 어차피 늘 켜져 있다. 그 서버가 ROS 통로까지 맡으면
    rosbridge·rosapi가 빠지고(프로세스 2개↓), 브라우저 라이브러리(roslib 1.4.1)가 못 하는 Action을 서버가 rclpy로 쓴다.

브라우저와의 약속 (static/js/ros.js가 같은 이름으로 받는다)
  서버 → 브라우저  {"evt": 이름, "arg": 값}
    status    'connected' | 'disconnected'   이 게이트웨이의 로봇 쪽 연결
    robot     'idle' | 'writing' | 'busy' | 'error'   (robot_status, 1초마다)
    detail    상세 상태 객체 (robot_detail)
    progress  끝낸 글자 수 (write_progress)
    done      true / false   이 화면이 보낸 작업의 끝
    rejected  이유 문자열    이 화면이 보낸 작업을 움직이기 전에 거절
    pen       true           붓펜 낙하 (1초마다)
  브라우저 → 서버  {"op": "write_text", "text": "..."} · {"op": "portrait", "msg": {"id","name","total","job"}}

로봇 쪽 길 (backend)
  ros  rclpy 노드 'hmi_gateway'. 노드가 Action /hanseokbot/write_job을 내면 Action으로 보내고 결과를 done·rejected로,
       없으면(빌드 안 함·옛 노드) 예전 토픽 write_text·draw_portrait로 보내고 write_done·write_rejected 토픽을 그대로 넘긴다.
       상태·상세·진행·낙하는 어느 쪽이든 토픽으로 받는다.
  sim  ROS 없이 이 프로세스 안에서 진짜 FSM 코어 + 가짜 로봇(sim_io) (예전 mock_rosbridge.py --fsm 자리). 시험·맥북용
  off  로봇 없음 (status = disconnected → 화면은 통신 끊김으로 잠금)

이름은 ros2_ws/tools/hmi_topics.py 한 곳에서 가져온다.
"""
from __future__ import annotations

import asyncio
import json
import sys
import threading
import time
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1] / "ros2_ws" / "tools"
sys.path.insert(0, str(TOOLS))
import hmi_topics as T  # noqa: E402

PEN_FRESH_S = 3.0           # 새 화면에 낙하 상태를 알려 줄 때, 마지막 true가 이보다 오래면 지난 일로 봄


class Gateway:
    """브라우저 WebSocket 여러 개 ↔ 로봇 쪽 길 하나. 로봇 쪽 콜백(다른 스레드)은 emit()만 부른다."""

    def __init__(self, backend="ros", log=print, sim_char_sec=1.5):
        self.backend = backend
        self.log = log
        self.sim_char_sec = sim_char_sec
        self.clients = set()
        self.loop = None
        self.link = "disconnected"
        self.last = {"robot": None, "detail": None}
        self.pen_at = 0.0
        self._impl = None

    # ---------------------------------------------------------------- 시작·끝 (server.py lifespan)
    def start(self, loop):
        self.loop = loop
        self.link, self.last, self.pen_at = "disconnected", {"robot": None, "detail": None}, 0.0   # 다시 켤 때 지난 값 버림
        self._impl = None
        if self.backend == "ros":
            self._impl = _RosLink(self)
        elif self.backend == "sim":
            self._impl = _SimLink(self)
        if self._impl is not None:
            try:
                self._impl.start()
            except Exception as e:  # noqa: BLE001  ROS가 없는 PC 등: 서버는 켜고 화면은 '통신 끊김'으로
                self.log(f"게이트웨이 로봇 연결 실패 ({self.backend}): {e!r}")
                self._impl = None
        self.log(f"게이트웨이: {self.backend}, 로봇 쪽 {self.link}")

    def stop(self):
        if self._impl is not None:
            self._impl.stop()

    # ---------------------------------------------------------------- 로봇 쪽 → 브라우저
    def emit(self, evt, arg):
        """어느 스레드에서 불러도 된다. 마지막 값을 기억해 새로 연결한 화면에 바로 보낸다."""
        if evt == "status":
            self.link = arg
        elif evt in self.last:
            self.last[evt] = arg
        elif evt == "pen" and arg:
            self.pen_at = time.monotonic()
        if self.loop is None:
            return
        data = json.dumps({"evt": evt, "arg": arg}, ensure_ascii=False)
        try:
            self.loop.call_soon_threadsafe(self._send_all, data)
        except RuntimeError:          # 루프가 이미 닫힘 (끄는 중)
            pass

    def emit_to(self, ws, evt, arg):
        """한 화면에만 (작업을 보낸 화면의 '거절'). ws가 없거나 이미 끊겼으면 모두에게 (예전처럼)."""
        if ws is None or self.loop is None:
            return self.emit(evt, arg)
        data = json.dumps({"evt": evt, "arg": arg}, ensure_ascii=False)

        def one():
            if ws in self.clients:
                asyncio.ensure_future(self._send(ws, data))
            else:
                self._send_all(data)
        try:
            self.loop.call_soon_threadsafe(one)
        except RuntimeError:
            pass

    def _send_all(self, data):
        for ws in list(self.clients):
            asyncio.ensure_future(self._send(ws, data))

    async def _send(self, ws, data):
        try:
            await ws.send_text(data)
        except Exception:  # noqa: BLE001  끊긴 화면
            self.clients.discard(ws)

    def snapshot(self):
        """새로 연결한 화면에 보낼 지금 상태 (순서: 연결 → 상세 → 상태, 상세를 먼저 보내야 잠금 문구가 맞음)."""
        out = [("status", self.link)]
        if self.last["detail"] is not None:
            out.append(("detail", self.last["detail"]))
        if self.last["robot"] is not None:
            out.append(("robot", self.last["robot"]))
        if self.pen_at and time.monotonic() - self.pen_at < PEN_FRESH_S:
            out.append(("pen", True))
        return out

    # ---------------------------------------------------------------- 브라우저 → 로봇 쪽
    def handle(self, msg, origin=None):
        """브라우저가 보낸 것 하나. 보냈으면 True. origin = 보낸 화면(WebSocket): 거절은 그 화면에만 (12/18 검토:
        둘째 화면·두 번 누름의 거절이 쓰는 중인 화면까지 처음으로 보내던 것)."""
        if self._impl is None or self.link != "connected":
            return False
        self.origin = origin
        op = msg.get("op")
        if op == "write_text":
            return self._impl.write_text(str(msg.get("text") or ""))
        if op == "portrait":
            m = msg.get("msg")
            if not isinstance(m, dict) or not isinstance(m.get("job"), dict):
                self.emit_to(origin, "rejected", "초상화 작업 형식이 아님")
                return False
            job = dict(m["job"])
            job.setdefault("total", m.get("total"))
            name = (job.get("name") or {}).get("text", "") if isinstance(job.get("name"), dict) else ""
            return self._impl.portrait(job, name, m)
        return False

    def sim_key(self, key):
        """--robot sim 고장 흉내 (예전 mock_rosbridge 키). p 낙하 · e 보호정지 · c 통신 끊김 · n 펜 없음 · g 집기 실패 ·
        r 거절 · x 비상정지 켜기/끄기 · h 1초 상태 멈춤/재개 · o 관리자 홈 이동(오류 풀기) · s 상태 로그. sim이 아니거나 모르는 키면 False"""
        return isinstance(self._impl, _SimLink) and self._impl.key(key)

    def job_failed(self, message):
        """Action 실패: 화면이 잠금 문구를 고르게 오류 이유를 상세에 먼저 넣고 done(false) (12/16 순서 약속)."""
        d = dict(self.last["detail"] or {})
        if message and not d.get("error"):
            d["error"] = message
            self.emit("detail", d)
        self.emit("done", False)


class _RosLink:
    """rclpy 노드 'hmi_gateway' (자기 스레드에서 spin). 서버 프로세스에 rclpy.init은 여기 한 번."""

    def __init__(self, gw):
        self.gw = gw
        self.use_action = False
        self.job_via = None        # 지금 작업을 보낸 길 'action'|'topic' (끝 알림을 그 길에서만 받음, 12/18 검토)
        self.goal = None

    def start(self):
        import rclpy
        from rclpy.executors import SingleThreadedExecutor
        from rclpy.node import Node
        from std_msgs.msg import Bool, Int32, String
        self.rclpy, self.String = rclpy, String
        from rclpy.signals import SignalHandlerOptions
        if not rclpy.ok():                 # Ctrl+C는 웹 서버(uvicorn)가 받고 shutdown에서 끈다
            rclpy.init(args=None, signal_handler_options=SignalHandlerOptions.NO)
        n = self.node = Node("hmi_gateway")
        gw = self.gw
        sub = lambda key, typ, fn: n.create_subscription(typ, T.name(key), fn, 10)  # noqa: E731
        sub("robot_status", String, lambda m: gw.emit("robot", m.data))
        sub("robot_detail", String, self._on_detail)
        sub("write_progress", Int32, lambda m: gw.emit("progress", int(m.data)))
        sub("pen_dropped", Bool, lambda m: gw.emit("pen", bool(m.data)))
        sub("write_done", Bool, lambda m: None if self.job_via == "action" else gw.emit("done", bool(m.data)))
        sub("write_rejected", String,
            lambda m: None if self.job_via == "action" else gw.emit_to(getattr(gw, "origin", None), "rejected", m.data))
        self.pub_text = n.create_publisher(String, T.name("write_text"), 10)
        self.pub_portrait = n.create_publisher(String, T.name("draw_portrait"), 10)
        self.action = None
        try:
            from hanseokbot_interfaces.action import WriteJob
            from rclpy.action import ActionClient
            self.WriteJob = WriteJob
            self.action = ActionClient(n, WriteJob, T.action("write_job"))
        except ImportError:
            n.get_logger().info("hanseokbot_interfaces 없음 → 작업은 토픽으로 보냄")
        self.ex = SingleThreadedExecutor()
        self.ex.add_node(n)
        self._stop = threading.Event()
        self.th = threading.Thread(target=self._spin, name="gateway-ros", daemon=True)
        self.th.start()
        gw.emit("status", "connected")

    def _spin(self):
        last_check = 0.0
        while not self._stop.is_set() and self.rclpy.ok():
            try:
                self.ex.spin_once(timeout_sec=0.2)
            except Exception as e:  # noqa: BLE001
                self.gw.log(f"게이트웨이 spin 오류: {e!r}")
            now = time.monotonic()
            if self.action is not None and now - last_check > 1.0:      # 노드가 Action을 내는지 1초마다 (노드 재시작 대비)
                last_check = now
                self.use_action = self.action.server_is_ready()

    def _on_detail(self, m):
        try:
            d = json.loads(m.data)
        except ValueError:
            return
        if isinstance(d, dict):
            self.gw.emit("detail", d)

    def write_text(self, text):
        if self.use_action:
            return self._send_goal(kind="text", text=text)
        self.job_via = "topic"
        self.pub_text.publish(self.String(data=text))
        return True

    def portrait(self, job, name, raw):
        if self.use_action:
            return self._send_goal(kind="portrait", text=name, portrait_json=json.dumps(job, ensure_ascii=False))
        self.job_via = "topic"
        self.pub_portrait.publish(self.String(data=json.dumps(raw, ensure_ascii=False)))
        return True

    def _send_goal(self, **fields):
        goal = self.WriteJob.Goal(**fields)
        gw = self.gw
        origin = getattr(gw, "origin", None)
        self.job_via = "action"
        fut = self.action.send_goal_async(goal)

        def on_accept(f):
            try:
                h = f.result()
            except Exception as e:  # noqa: BLE001
                return gw.emit_to(origin, "rejected", f"로봇 노드 응답 오류: {e!r}")
            if not h.accepted:
                return gw.emit_to(origin, "rejected", "로봇이 다른 작업 중")
            h.get_result_async().add_done_callback(on_result)

        def on_result(f):
            try:
                r = f.result().result
            except Exception as e:  # noqa: BLE001
                return gw.job_failed(f"결과를 받지 못함: {e!r}")
            if r.ok:
                gw.emit("done", True)
            elif r.code == "reject":
                gw.emit_to(origin, "rejected", r.message)
            else:
                gw.job_failed(r.message)
        fut.add_done_callback(on_accept)
        return True

    def stop(self):
        self._stop.set()
        self.th.join(timeout=2.0)
        try:
            self.node.destroy_node()
            if self.rclpy.ok():
                self.rclpy.shutdown()
        except Exception:  # noqa: BLE001
            pass


class _SimLink:
    """ROS 없이: 진짜 FSM 코어 + 가짜 로봇. hanseokbot_node.Bridge와 같은 연결이라 토픽 순서·내용이 노드와 같다."""

    def __init__(self, gw):
        self.gw = gw

    def start(self):
        import fsm_core as F
        import hanseokbot_node as N
        import sim_io
        gw = self.gw
        evt = {"robot_status": "robot", "write_progress": "progress", "write_done": "done",
               "pen_dropped": "pen", "write_rejected": "rejected"}

        def pub(key, value):
            if key == "robot_detail":
                gw.emit("detail", json.loads(value))
            elif key in evt:
                gw.emit(evt[key], value)
        self.io = sim_io.SimIO(char_sec=gw.sim_char_sec, log=lambda m: None)
        self.fsm = F.HanseokFSM(self.io, N.Bridge(pub, log=lambda m: None).outputs(reject_topic=True), F.Config())
        self._stop = threading.Event()
        self.silent = False
        threading.Thread(target=self.fsm.run_forever, args=(self._stop,), name="gateway-sim", daemon=True).start()
        threading.Thread(target=self._beat, name="gateway-sim-beat", daemon=True).start()
        gw.emit("status", "connected")

    def _beat(self):                       # 노드의 1초 상태 발행과 같음 (StatusBeat)
        while not self._stop.wait(T.STATUS_PERIOD_S):
            if self.silent:                # 'h': 로봇 노드가 죽은 상황 흉내
                continue
            try:
                self.fsm.heartbeat()
            except Exception:  # noqa: BLE001
                pass

    def key(self, key):
        import hanseokbot_node as N
        if key == "h":
            self.silent = not self.silent
            return True
        if key == "o":                     # 관리자 '홈 이동' 흉내: 오류를 풀고 대기로 (PyQt sim 창은 이 FSM과 따로라서, 12/19)
            self.fsm.submit_admin(None, "home")
            return True
        return N.sim_command(self.fsm, self.io, key, log=self.gw.log)

    def write_text(self, text):
        self.fsm.submit_text(text)
        return True

    def portrait(self, job, name, raw):
        self.fsm.submit_portrait(job)
        return True

    def stop(self):
        self._stop.set()
