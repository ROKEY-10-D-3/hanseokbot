"""robot_watch.py — 감시 일꾼 Watcher (토픽만 읽고 깃발만 세운다). robot_io.py에서 나눔 (2026-12-18 리팩토링, 동작 같음)."""
from __future__ import annotations

import math
import threading
import time

import fsm_core as F
import hmi_topics as T


# ---------------------------------------------------------------- 감시 일꾼

class Watcher:
    """토픽만 읽고 '멈춰야 함' 깃발만 세운다 (서비스는 부르지 않음, FSM_DESIGN 6절).
    - /onrobot_joint_states: 그리퍼 폭 (구독 하나를 계속 둠). 쥔 폭보다 drop_mm 넘게 줄면 붓펜 낙하(E6)
    - 드라이버 끊김 토픽: 받으면 disconnected = True (FSM은 다음 동작 실패로 E3을 만남) [토픽 이름·타입 확인 필요]
    """
    pen_range = None                       # RealIO.connect가 robot.yaml gripper.pen_gap_mm로 채움 (범위 밖 = 빠짐, #31)
    drop_hold_s = 0.3                      # 낙하 조건이 이 시간 넘게 이어질 때만 E6 (폭 토픽 한 번 튄 값으로 멈추지 않게, 12/15)
    _bad_since = None

    def __init__(self, node, drop_mm=1.5, joint_topic='/onrobot_joint_states',
                 disconnect_topic=f'{T.DSR_NS}/robot_disconnection'):
        self.node = node
        self.drop_mm = drop_mm
        self._w = None
        self._t = 0.0
        self.held_gap = None
        self.disconnected = False
        self.fsm = None
        self._lock = threading.Lock()
        self._q = self._moved_t = None
        try:
            from sensor_msgs.msg import JointState as _JS
            node.create_subscription(_JS, f'{T.DSR_NS}/joint_states', self._on_arm, 10)
        except ImportError:
            pass
        try:
            from sensor_msgs.msg import JointState
            node.create_subscription(JointState, joint_topic, self._on_joint, 10)
        except ImportError:
            node.get_logger().warn('sensor_msgs 없음: 그리퍼 폭 감시 끔')
        try:
            from dsr_msgs2.msg import RobotDisconnection        # [확인 필요] 타입 이름
            node.create_subscription(RobotDisconnection, disconnect_topic, self._on_disc, 10)
        except Exception as e:  # noqa: BLE001
            node.get_logger().warn(f'끊김 토픽 구독 못 함 ({e}) — 끊김은 서비스 응답 없음으로만 앎')

        try:
            from rclpy.qos import DurabilityPolicy, QoSProfile
            from std_msgs.msg import String
            node.create_subscription(String, T.AUTHORITY_TOPIC, self._on_authority,
                                     QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL))
        except ImportError:
            pass

    authority = None                       # 제어권: None(드라이버가 알려 주지 않음)·pc·pendant·requesting·denied·handover

    def _on_authority(self, msg):
        self.authority = msg.data

    def attach(self, fsm):
        self.fsm = fsm

    MOVED_RAD = 0.0005                     # 이만큼 넘게 바뀌면 '움직임' (약 0.03°, 멈춰 있을 때 흔들림보다 크게) [확인 필요: 실기 잡음]

    def _on_arm(self, msg):
        q = {k: v for k, v in zip(msg.name, msg.position) if not k.startswith('rg2_')}   # 그리퍼 폭 떨림은 팔 움직임이 아님
        if self._q is None or any(abs(v - self._q.get(k, v)) > self.MOVED_RAD for k, v in q.items()):
            if self._q is not None:
                self._moved_t = time.monotonic()
            self._q = q

    def last_moved(self):
        """팔 관절이 마지막으로 움직인 시각(monotonic). 모르면 None (dsr_robot.BoundedRclpy)"""
        return self._moved_t

    @staticmethod
    def joint_to_width(j):
        L1, L3, t1, t3, dy = 0.108505, 0.055, 1.41371, 0.76794, -0.0144     # gripper.width_now와 같은 RG2 값
        return (math.cos(j + t3) * L3 + dy + L1 * math.cos(t1)) * 2 * 1000

    def width(self, max_age=2.0):
        with self._lock:
            if self._w is None or time.monotonic() - self._t > max_age:
                return None
            return self._w

    def _on_joint(self, msg):
        if not msg.position:
            return
        w = self.joint_to_width(msg.position[0])
        with self._lock:
            self._w, self._t = w, time.monotonic()
        self.check_drop(w)

    def check_drop(self, w, pad=5.0, now=None):
        fsm, held = self.fsm, self.held_gap
        if fsm is None or held is None or fsm.pen_at != F.PenAt.HAND or fsm.pen_dropped:
            self._bad_since = None
            return
        g = w - 2 * pad
        # 붓펜 범위(robot.yaml gripper.pen_gap_mm)가 있으면 범위 밖일 때만 빠짐 (빠지면 빈손 2.7 mm까지 닫힘).
        # '쥔 폭보다 drop_mm 줄면' 규칙은 범위를 모를 때만: 쥔 채 붓펜이 조금 밀려 폭이 1.5 mm 줄어도 낙하로 뜨던 것 (12/15)
        if self.pen_range is not None:
            bad = not (self.pen_range[0] <= g <= self.pen_range[1])
        else:
            bad = g < held - self.drop_mm
        if not bad:
            self._bad_since = None
            return
        now = time.monotonic() if now is None else now
        if self._bad_since is None:                        # 처음 본 이상한 값: 이어지는지 본다
            self._bad_since = now
            return
        if now - self._bad_since < self.drop_hold_s:
            return
        self._bad_since = None
        self.held_gap = None
        try:
            import pen_state as PST
            PST.save('empty', 'hanseokbot_node', f'붓펜 빠짐: 폭 {held:.1f} → {g:.1f} mm')
        except Exception:  # noqa: BLE001
            pass
        fsm.raise_fault(F.RobotFault('E6', f'붓펜 낙하 (폭 {held:.1f} → {g:.1f} mm)'))

    def _on_disc(self, msg):
        self.disconnected = True
        if self.fsm is not None:
            self.fsm.raise_fault(F.CommLost('드라이버 끊김 토픽'))
