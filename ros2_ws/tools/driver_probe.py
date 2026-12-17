#!/usr/bin/env python3
"""driver_probe.py — 두산 드라이버가 '떠 있다'가 아니라 '실제로 대답한다'를 확인한다.

  python3 driver_probe.py --timeout 90     준비되면 0, 시간 안에 안 되면 1 (bringup_all.launch.py가 로봇 노드를 켜기 전에 부름)

읽기만 한다 (get_robot_state). 로봇은 움직이지 않는다. 첫 요청의 응답을 잃는 일이 있어(12/11, 12/15) 요청마다 2초만 기다리고 다시 묻는다.
"""
import argparse
import os
import signal
import sys
import time
from pathlib import Path

import hmi_topics as T

SRV_STATE = f'{T.DSR_SRV}/system/get_robot_state'
STANDBY = 1
NO_REPLY = '두산 드라이버가 응답하지 않음'
NAMES = {0: '초기화 중', 1: '대기', 2: '움직이는 중', 3: '서보 꺼짐', 4: '직접 교시', 5: '보호정지', 6: '비상정지',
         7: '홈 이동 중', 8: '복구 모드', 9: '보호정지 2', 10: '서보 꺼짐 2', 15: '준비 안 됨'}


def pidfile():
    return Path(f"/tmp/hanseokbot_driver_{os.getuid()}_{os.environ.get('ROS_DOMAIN_ID', '0')}.pid")


def decide(states, need=2):
    """지금까지 받은 상태 목록(없음 = None) → (준비됨?, 이유). 연속 need번 '대기'라야 준비된 것으로 본다."""
    if not states or states[-1] is None:
        return False, NO_REPLY
    if states[-1] != STANDBY:
        return False, f'로봇 상태가 {NAMES.get(states[-1], states[-1])}'
    return (len(states) >= need and all(s == STANDBY for s in states[-need:])), '대기 상태 확인 중'


def wait_ready(timeout_s=90.0, log=print, reply_s=2.0):
    """→ (준비됨?, 이유). rclpy가 이미 켜져 있으면 그대로 쓰고 노드만 잠깐 만든다."""
    import rclpy
    from dsr_msgs2.srv import GetRobotState
    from rclpy.executors import SingleThreadedExecutor
    own = not rclpy.ok()
    if own:
        rclpy.init()
    node = rclpy.create_node('hanseokbot_driver_probe')
    ex = SingleThreadedExecutor()
    ex.add_node(node)
    cli = node.create_client(GetRobotState, SRV_STATE)
    t0, states, said = time.monotonic(), [], None
    try:
        while True:
            s = None
            if cli.wait_for_service(timeout_sec=1.0):
                fut = cli.call_async(GetRobotState.Request())
                ex.spin_until_future_complete(fut, timeout_sec=reply_s)
                if fut.done() and fut.result() is not None:
                    s = int(fut.result().robot_state)
                else:
                    cli.remove_pending_request(fut)
            states.append(s)
            ok, why = decide(states)
            if ok:
                return True, '준비됨'
            if why != said:
                log(f'드라이버 기다림: {why}')
                said = why
            if time.monotonic() - t0 > timeout_s:
                return False, f'{timeout_s:.0f}초 안에 준비되지 않음 ({why})'
            time.sleep(0.3)
    finally:
        ex.shutdown()
        node.destroy_node()
        if own:
            rclpy.shutdown()


def request_driver_restart():
    """driver_guard에 드라이버를 다시 켜 달라고 알림 (SIGUSR1). bringup_all로 띄운 게 아니면 False."""
    try:
        pid = int(pidfile().read_text())
        cmd = Path(f'/proc/{pid}/cmdline').read_bytes()
    except (OSError, ValueError):
        return False
    if b'driver_guard.py' not in cmd:
        return False
    os.kill(pid, signal.SIGUSR1)
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--timeout', type=float, default=90.0)
    a = ap.parse_args()
    try:
        ok, why = wait_ready(a.timeout, log=lambda m: print(m, flush=True))
    except KeyboardInterrupt:
        return 130
    print(f"두산 드라이버 {'응답 확인: 로봇 노드를 켭니다' if ok else '준비 실패: ' + why}", flush=True)
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
