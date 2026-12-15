#!/usr/bin/env python3
"""
fake_robot.py — 실제 ROS2 환경에서 로봇 대신 토픽을 주고받는 '가짜 로봇 노드' (rclpy)

언제 쓰나
  - ROS2 + rosbridge는 있는데 로봇(M0609)이 없을 때, 화면 ↔ ROS2 연결을 끝까지 확인
  - 로봇 팀은 이 파일을 '화면이 기대하는 토픽 동작의 예시'로 보면 된다 (INTEGRATION.md 참고)

하는 일
  - /hanseokbot/write_text (std_msgs/String) 구독
  - 받으면 /hanseokbot/robot_status = 'writing' → 공백을 뺀 글자마다 /hanseokbot/write_progress (Int32: 1, 2, …)
    → /hanseokbot/write_done (Bool: true) → /hanseokbot/robot_status = 'idle'
  - 관리자 '로봇 조작': /hanseokbot/admin_cmd (String JSON {"id","cmd"}) 구독 → 몇 초 뒤
    /hanseokbot/admin_result (String JSON {"id","cmd","ok","msg"}). 쓰는 중이면 움직이는 명령은 ok=false(거절).
    정지 서비스(/dsr01/dsr_controller2/motion/move_stop)는 진짜 두산 드라이버가 제공한다. 드라이버 없이 시험할 때만
    --ros-args -p stop_service:=true 로 가짜 서비스를 띄운다 (dsr_msgs2가 설치돼 있어야 함).
  - 터미널 명령으로 이상 상황 흉내 (입력 후 Enter)
      p 붓펜 낙하 / e 로봇 오류 / f 쓰기 실패 / s 무응답 켜기·끄기 / i 정상화 / q 종료

실행 (ROS 2 Jazzy, 터미널 3개. 각 터미널에서 먼저
      source /opt/ros/jazzy/setup.bash && export ROS_DOMAIN_ID=70   ← 팀 공통 도메인. 다르면 토픽이 안 보임)
  1) ros2 launch rosbridge_server rosbridge_websocket_launch.xml
  2) cd hmi && python3 server.py
  3) cd hmi && python3 tools/fake_robot.py            # 글자당 1.5초
     python3 tools/fake_robot.py --ros-args -p char_sec:=0.5
"""
import json
import sys
import threading

import rclpy
from rclpy.node import Node
from std_msgs.msg import Bool, Int32, String

# 토픽 이름 (/hanseokbot/ 아래, 2026-12-14 확정) — static/js/config.js TOPICS, ros2_ws/tools/hmi_topics.py와 같아야 한다.
T_WRITE_TEXT = "/hanseokbot/write_text"
T_PORTRAIT = "/hanseokbot/draw_portrait"     # 붓 초상화 작업 (JSON: id, name, total, job)
T_PROGRESS = "/hanseokbot/write_progress"
T_DONE = "/hanseokbot/write_done"
T_PEN = "/hanseokbot/pen_dropped"
T_STATUS = "/hanseokbot/robot_status"
T_ADMIN_CMD = "/hanseokbot/admin_cmd"
T_ADMIN_RESULT = "/hanseokbot/admin_result"
T_REJECTED = "/hanseokbot/write_rejected"   # 움직이기 전 거절 (화면은 잠그지 않음)
SRV_STOP = "/dsr01/dsr_controller2/motion/move_stop"       # 두산 드라이버 정지 서비스 (config.js STOP_SERVICE)
ADMIN_SEC = {"home": 3.0, "lift": 1.5, "pen_pick": 6.0, "pen_place": 6.0, "grip_open": 1.0, "grip_close": 1.0}


class FakeRobot(Node):
    """글자를 받으면 정해진 간격으로 진행률과 완료를 보내는 가짜 로봇"""

    def __init__(self):
        super().__init__("hanseokbot_fake_robot")
        self.declare_parameter("char_sec", 1.5)
        self.pub_progress = self.create_publisher(Int32, T_PROGRESS, 10)
        self.pub_done = self.create_publisher(Bool, T_DONE, 10)
        self.pub_pen = self.create_publisher(Bool, T_PEN, 10)
        self.pub_status = self.create_publisher(String, T_STATUS, 10)
        self.pub_rejected = self.create_publisher(String, T_REJECTED, 10)
        self.create_subscription(String, T_WRITE_TEXT, self.on_text, 10)
        self.declare_parameter("stroke_sec", 0.3)
        self.create_subscription(String, T_PORTRAIT, self.on_portrait, 10)
        self.pub_admin = self.create_publisher(String, T_ADMIN_RESULT, 10)
        self.create_subscription(String, T_ADMIN_CMD, self.on_admin, 10)
        self.admin_timer = None
        self.declare_parameter("stop_service", False)
        if self.get_parameter("stop_service").value:
            from dsr_msgs2.srv import MoveStop   # 없으면 여기서 오류: 드라이버 패키지를 source 했는지 확인
            self.create_service(MoveStop, SRV_STOP, self.on_stop_srv)
            self.get_logger().info(f"가짜 정지 서비스 {SRV_STOP}")

        self.chars = []         # 남은 작업: 쓸 글자들
        self.done_n = 0
        self.silent = False
        self.timer = None
        self.state = "idle"
        self.pen_dropped = False
        self.status("idle")
        self.create_timer(1.0, self.heartbeat)   # 1초마다 상태를 다시 보냄 (새로 켠 화면도 바로 알 수 있게, 놓친 메시지 보완)
        self.get_logger().info(f"대기 중: {T_WRITE_TEXT} 를 기다립니다")

    def heartbeat(self):
        """1초마다: 로봇 상태, 그리고 붓펜이 떨어진 상태면 낙하 신호를 계속 보냄"""
        self.status(self.state)
        if self.pen_dropped:
            self.pub_pen.publish(Bool(data=True))

    def status(self, s):
        self.state = s
        self.pub_status.publish(String(data=s))

    def on_text(self, msg):
        """화면에서 글자를 받음 → 작업 시작"""
        text = msg.data
        self.get_logger().info(f"[수신] '{text}'")
        if self.admin_timer is not None:                    # 관리자 동작 중에는 쓰기 거절 (실제 노드도 이렇게)
            self.get_logger().warn("  관리자 동작 중이라 쓰기 거절 → write_rejected")
            self.pub_rejected.publish(String(data="관리자 동작 중"))
            return
        self.stop_job()
        self.chars = [c for c in text if not c.isspace()]   # 진행률은 공백을 뺀 글자 수
        self.done_n = 0
        self.status("writing")
        sec = self.get_parameter("char_sec").value
        self.timer = self.create_timer(sec, self.step)

    def on_portrait(self, msg):
        """붓 초상화 작업 → 획(+이름 글자)마다 진행률 1…total (실제 로봇: ros2_ws/tools/draw_portrait.py run())"""
        try:
            m = json.loads(msg.data)
            total = int(m["total"])
        except (ValueError, KeyError, TypeError):
            self.get_logger().warn("  초상화 JSON이 아님 → write_done(false)")
            self.pub_done.publish(Bool(data=False))
            return
        self.get_logger().info(f"[수신] 초상화 이름 '{m.get('name')}', 진행률 끝 {total}")
        if self.admin_timer is not None:
            self.pub_done.publish(Bool(data=False))
            return
        self.stop_job()
        self.chars = [None] * total
        self.done_n = 0
        self.status("writing")
        self.timer = self.create_timer(self.get_parameter("stroke_sec").value, self.step)

    def step(self):
        """타이머마다 한 글자씩 '쓴' 것으로 하고 진행률 발행"""
        if self.silent:
            return
        if self.done_n < len(self.chars):
            self.done_n += 1
            self.pub_progress.publish(Int32(data=self.done_n))
            self.get_logger().info(f"  진행 {self.done_n}/{len(self.chars)}")
            return
        self.stop_job()
        self.pub_done.publish(Bool(data=True))
        self.status("idle")
        self.get_logger().info("  완료 → /write_done = true")

    def admin_result(self, cid, cmd, ok, msg):
        self.pub_admin.publish(String(data=json.dumps({"id": cid, "cmd": cmd, "ok": ok, "msg": msg}, ensure_ascii=False)))
        self.get_logger().info(f"  관리자 결과 {cmd}: {'완료' if ok else '실패'} {msg}")

    def cancel_admin(self):
        if self.admin_timer is not None:
            self.destroy_timer(self.admin_timer)
            self.admin_timer = None

    def on_admin(self, msg):
        """관리자 명령 (실제 노드가 해야 할 검사의 예시: 작업 중이면 거절, 하나씩만)"""
        try:
            m = json.loads(msg.data)
        except ValueError:
            m = {"cmd": msg.data}
        cid, cmd = m.get("id"), m.get("cmd")
        self.get_logger().info(f"[관리자] {cmd}")
        if cmd == "stop":
            self.stop_job(); self.cancel_admin(); self.status("idle")
            return self.admin_result(cid, cmd, True, "남은 동작 취소")
        if cmd in ("pause", "resume"):
            return self.admin_result(cid, cmd, True, "일시정지" if cmd == "pause" else "재개")
        if cmd not in ADMIN_SEC:
            return self.admin_result(cid, cmd, False, f"모르는 명령 {cmd}")
        if self.state in ("writing", "busy") or self.admin_timer is not None:
            return self.admin_result(cid, cmd, False, "작업 중이라 거절")

        def finish():
            self.cancel_admin()
            self.status("idle")
            self.admin_result(cid, cmd, True, "완료")
        self.status("busy")                      # 관리자 동작 중: 화면은 복귀·관람객 전송을 막는다
        self.admin_timer = self.create_timer(ADMIN_SEC[cmd], finish)

    def on_stop_srv(self, req, res):
        self.get_logger().warn(f"[정지 서비스] stop_mode={getattr(req, 'stop_mode', '?')}")
        self.stop_job(); self.cancel_admin()
        res.success = True
        return res

    def stop_job(self):
        if self.timer is not None:
            self.destroy_timer(self.timer)
            self.timer = None

    def command(self, cmd):
        """터미널 명령 처리"""
        if cmd == "p":
            self.stop_job(); self.pen_dropped = True; self.pub_pen.publish(Bool(data=True)); self.status("error")
            self.get_logger().warn("붓펜 낙하 발행 (i로 정상화할 때까지 1초마다 반복)")
        elif cmd == "e":
            self.stop_job(); self.status("error"); self.get_logger().warn("로봇 상태 error 발행")
        elif cmd == "f":
            self.stop_job(); self.pub_done.publish(Bool(data=False)); self.status("idle"); self.get_logger().warn("쓰기 실패 발행")
        elif cmd == "s":
            self.silent = not self.silent; self.get_logger().info(f"무응답 모드: {'켬' if self.silent else '끔'}")
        elif cmd == "i":
            self.pen_dropped = False; self.pub_pen.publish(Bool(data=False)); self.status("idle"); self.get_logger().info("정상화(idle)")
        elif cmd:
            print("명령: p(붓펜 낙하) e(오류) f(실패) s(무응답) i(정상화) q(종료)")


def main():
    rclpy.init()
    node = FakeRobot()
    print("명령: p(붓펜 낙하) e(오류) f(실패) s(무응답) i(정상화) q(종료) + Enter")

    def read_keys():
        for line in sys.stdin:
            cmd = line.strip().lower()
            if cmd == "q":
                rclpy.shutdown()
                return
            node.command(cmd)

    threading.Thread(target=read_keys, daemon=True).start()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, Exception):
        pass
    finally:
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == "__main__":
    main()
