#!/usr/bin/env python3
"""
fake_robot.py — 실제 ROS2 환경에서 로봇 대신 토픽을 주고받는 '가짜 로봇 노드' (rclpy)

언제 쓰나
  - ROS2 + rosbridge는 있는데 로봇(M0609)이 없을 때, 화면 ↔ ROS2 연결을 끝까지 확인
  - 로봇 팀은 이 파일을 '화면이 기대하는 토픽 동작의 예시'로 보면 된다 (INTEGRATION.md 참고)

하는 일
  - /TEMP_write_text (std_msgs/String) 구독
  - 받으면 /TEMP_robot_status = 'writing' → 공백을 뺀 글자마다 /TEMP_write_progress (Int32: 1, 2, …)
    → /TEMP_write_done (Bool: true) → /TEMP_robot_status = 'idle'
  - 터미널 명령으로 이상 상황 흉내 (입력 후 Enter)
      p 붓펜 낙하 / e 로봇 오류 / f 쓰기 실패 / s 무응답 켜기·끄기 / i 정상화 / q 종료

실행 (ROS 2 Jazzy, 터미널 3개. 각 터미널에서 먼저
      source /opt/ros/jazzy/setup.bash && export ROS_DOMAIN_ID=70   ← 팀 공통 도메인. 다르면 토픽이 안 보임)
  1) ros2 launch rosbridge_server rosbridge_websocket_launch.xml
  2) cd hmi && python3 server.py
  3) cd hmi && python3 tools/fake_robot.py            # 글자당 1.5초
     python3 tools/fake_robot.py --ros-args -p char_sec:=0.5
"""
import sys
import threading

import rclpy
from rclpy.node import Node
from std_msgs.msg import Bool, Int32, String

# TODO(통합): 토픽명 입력 — static/js/config.js 의 TOPICS와 같아야 한다.
T_WRITE_TEXT = "/TEMP_write_text"
T_PROGRESS = "/TEMP_write_progress"
T_DONE = "/TEMP_write_done"
T_PEN = "/TEMP_pen_dropped"
T_STATUS = "/TEMP_robot_status"


class FakeRobot(Node):
    """글자를 받으면 정해진 간격으로 진행률과 완료를 보내는 가짜 로봇"""

    def __init__(self):
        super().__init__("hanseokbot_fake_robot")
        self.declare_parameter("char_sec", 1.5)
        self.pub_progress = self.create_publisher(Int32, T_PROGRESS, 10)
        self.pub_done = self.create_publisher(Bool, T_DONE, 10)
        self.pub_pen = self.create_publisher(Bool, T_PEN, 10)
        self.pub_status = self.create_publisher(String, T_STATUS, 10)
        self.create_subscription(String, T_WRITE_TEXT, self.on_text, 10)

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
        self.stop_job()
        self.chars = [c for c in text if not c.isspace()]   # 진행률은 공백을 뺀 글자 수
        self.done_n = 0
        self.status("writing")
        sec = self.get_parameter("char_sec").value
        self.timer = self.create_timer(sec, self.step)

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
