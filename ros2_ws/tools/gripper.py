"""Open / close the RG2 gripper from the PC while ROS holds the robot authority (no pendant hand-over).

  python3 ros2_ws/tools/gripper.py open        # DO1 OFF, DO2 ON -> pendant gripper program: 50 mm between pads
  python3 ros2_ws/tools/gripper.py close       # DO2 OFF, DO1 ON -> 5 mm between pads (stops on what it holds)
  python3 ros2_ws/tools/gripper.py 25          # gap 25 mm between pads, through the OnRobot driver (Modbus)
  python3 ros2_ws/tools/gripper.py width       # print the current gap only

open / close: the team's block-sorting pattern (DO1 ON = grasp, DO2 ON = release, the other OFF first, 0.5 s).
The pendant's SPARK-X gripper program does the rest (rubber pads 5 mm, close 5 mm / open 50 mm).
Real robot 2026-12-12: after re-plugging the gripper, close 62.0 -> 2.7 mm and open -> 52.1 mm (driver reading
minus 2 x pad). Before the re-plug the outputs returned 0 but nothing moved (gripper fault).
mm: bringup's OnRobotRGControllerServer service /onrobot/sendCommand (SetCommand, width in 0.1 mm, RG2 max
1100); it gets gap + 2 x gripper.pad_mm. Its readings are only approximate (commanded 50 read 57.8).
Opening drops a held pen: hold it first.
"""
import os
import sys
import time

import rclpy
import yaml
from rclpy.signals import SignalHandlerOptions

CONFIG = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'config', 'robot.yaml')
RG2_MAX_MM = 110.0


def by_digital_output(node, close):
    import DR_init
    DR_init.__dsr__node = node                     # module level: no name mangling (see dsr_robot.py)
    import DSR_ROBOT2
    from DSR_ROBOT2 import set_digital_output, ON, OFF
    # The import creates the service clients; set_digital_output calls at once with no wait_for_service
    # (installed DSR_ROBOT2.py), so a call made before discovery matches the server is lost and
    # spin_until_future_complete waits forever (12/14: hung right after the _robot_id prints).
    # pen_station/calibrate do not hang because their first call (set_robot_mode) waits for its service.
    if not DSR_ROBOT2._ros2_set_digital_output.wait_for_service(timeout_sec=10.0):
        raise SystemExit('디지털 출력 서비스가 10초 안에 안 보임: 브링업(sodreal)·unset·ROS_DOMAIN_ID 확인')
    on, off = (1, 2) if close else (2, 1)
    for idx, val in ((off, OFF), (on, ON)):
        ret = set_digital_output(idx, val)
        if ret != 0:
            raise SystemExit(f'set_digital_output({idx}) 실패 (ret={ret}): 브링업·소유권 확인')
    time.sleep(0.5)
    return '닫힘' if close else '열림'


def width_now(node, timeout=5.0):
    """Current RG2 opening [mm] from /onrobot_joint_states, or None."""
    import math
    from sensor_msgs.msg import JointState
    box = {}
    sub = node.create_subscription(JointState, '/onrobot_joint_states', lambda m: box.setdefault('m', m), 1)
    end = time.monotonic() + timeout
    while 'm' not in box and time.monotonic() < end:
        rclpy.spin_once(node, timeout_sec=0.1)
    node.destroy_subscription(sub)
    if 'm' not in box:
        return None
    j = box['m'].position[0]
    L1, L3, t1, t3, dy = 0.108505, 0.055, 1.41371, 0.76794, -0.0144     # RG2 values in the driver
    return (math.cos(j + t3) * L3 + dy + L1 * math.cos(t1)) * 2 * 1000


class GapWatch:
    """Keeps one subscription to /onrobot_joint_states (driver: 50 Hz) and remembers the newest gap between the
    rubber pads [mm]; read() returns it if it is fresh. For watching the pen while writing (E6, 12/15): one
    subscription for the whole run instead of a new one per check (width_now)."""

    def __init__(self, node, pad_mm):
        from sensor_msgs.msg import JointState
        self.node, self.pad = node, pad_mm
        self.last = None                                   # (monotonic time, gap)
        self.sub = node.create_subscription(JointState, '/onrobot_joint_states', self._cb, 5)

    def _cb(self, m):
        import math
        j = m.position[0]
        L1, L3, t1, t3, dy = 0.108505, 0.055, 1.41371, 0.76794, -0.0144     # RG2 values in the driver (width_now)
        w = (math.cos(j + t3) * L3 + dy + L1 * math.cos(t1)) * 2 * 1000
        self.last = (time.monotonic(), w - 2 * self.pad)

    def read(self, max_age=0.5, wait=0.0):
        """Newest gap if not older than max_age s (spins the node briefly; waits up to `wait` s for a first one)."""
        end = time.monotonic() + wait
        while True:
            rclpy.spin_once(self.node, timeout_sec=0.0)
            if self.last and time.monotonic() - self.last[0] <= max_age:
                return self.last[1]
            if time.monotonic() >= end:
                return None
            time.sleep(0.02)


def by_modbus(node, cmd):
    from onrobot_rg_msgs.srv import SetCommand
    cli = node.create_client(SetCommand, '/onrobot/sendCommand')
    if not cli.wait_for_service(timeout_sec=10.0):
        raise SystemExit('/onrobot/sendCommand 없음: 브링업(sodreal)과 디스커버리 서버 설정 확인')
    fut = cli.call_async(SetCommand.Request(command=cmd))
    rclpy.spin_until_future_complete(node, fut, timeout_sec=5.0)
    res = fut.result()
    if res is None or not res.success:
        raise SystemExit(f'그리퍼 명령 실패: {getattr(res, "message", "응답 없음")}')
    time.sleep(2.0)                                # the service returns before the fingers stop


def record_pen_state(arg, gap, gw):
    """붓펜 상태 기록 (pen_state.py, 12/15 예외 처리): open → 안 쥐고 있음(쥐고 있었다면 떨어뜨림).
    close·폭 지정 → 폭을 읽으면 폭으로, 못 읽으면 '모름' (손으로 붓펜을 넣었으면 pen_station_tilt.py state held)."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import pen_state as PST
    if arg == 'open':
        PST.save('empty', 'gripper.py open', '그리퍼 엶')
        return
    st = PST.from_gap(gap, tuple(gw.get('pen_gap_mm', (5.0, 30.0))))
    PST.save(st or 'unknown', f'gripper.py {arg}', '폭 ' + ('못 읽음' if gap is None else f'{gap:.1f} mm'))
    if st is None:
        print('  붓펜 상태를 "모름"으로 기록 (폭을 못 읽음) → 붓펜을 쥐었으면: python3 ros2_ws/tools/pen_station.py state held')


def main():
    args = [x for x in sys.argv[1:] if x != '--dio']          # --dio kept for old commands (now the default)
    if len(args) != 1:
        raise SystemExit(__doc__)
    arg = args[0]
    cfg = yaml.safe_load(open(CONFIG)); rc = cfg['robot']
    gw = cfg.get('gripper') or {}
    pad2 = 2 * gw.get('pad_mm', 0.0)
    import DR_init
    DR_init.__dsr__id, DR_init.__dsr__model = rc['id'], rc['model']
    rclpy.init(signal_handler_options=SignalHandlerOptions.NO)
    node = rclpy.create_node('hanseokbot_gripper', namespace=rc['id'])
    try:
        time.sleep(2.0)                            # let discovery finish before the first service call
        before = width_now(node)
        show = lambda w: '읽기 실패' if w is None else f'{w - pad2:.1f} mm'
        if arg == 'width':
            print(f'현재 고무 사이 폭 {show(before)}'); return
        if arg in ('open', 'close'):
            by_digital_output(node, arg == 'close')
        else:
            mm = float(arg) + pad2
            if not 0 <= mm <= RG2_MAX_MM:
                raise SystemExit(f'드라이버 폭 {mm} mm는 0~{RG2_MAX_MM:g} mm 밖')
            by_modbus(node, str(int(round(mm * 10))))
        after = width_now(node)
        print(f'{arg}: 고무 사이 폭 {show(before)} → {show(after)}')
        record_pen_state(arg, None if after is None else after - pad2, gw)
        if before is not None and after is not None and abs(after - before) < 1.0 and arg != 'width':
            print('  폭이 안 바뀜: 이미 그 폭이거나 그리퍼가 명령을 안 받음 (전원·케이블·펜던트 OnRobot 설정 확인)')
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()
