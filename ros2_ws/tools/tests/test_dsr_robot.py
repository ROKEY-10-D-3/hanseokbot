"""dsr_robot 시험 (로봇·rclpy 없이): 첫 DSR 호출 전 서비스 기다리기 (PR #20 8차 실기, INIT 멈춤)."""
import sys
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import dsr_robot as R  # noqa: E402


class Cl:
    def __init__(self, name, ok=True):
        self.srv_name, self.ok, self.asked = name, ok, None

    def wait_for_service(self, timeout_sec):
        self.asked = timeout_sec
        return self.ok


def fake_D(**clients):
    return types.SimpleNamespace(**clients, movel=lambda *a: 0)


def test_waits_for_wrapper_clients():
    D = fake_D(_a=Cl('/dsr01/dsr_controller2/system/set_robot_mode'), _b=Cl('/dsr01/dsr_controller2/tcp/set_current_tcp'),
               _c=Cl('/dsr01/dsr_controller2/motion/move_line'))
    assert R.wait_dsr_clients(D, timeout_s=5) == 2            # 첫 호출 서비스만
    assert D._a.asked is not None and D._c.asked is None


def test_missing_service_raises():
    D = fake_D(_a=Cl('/dsr01/dsr_controller2/system/set_robot_mode', ok=False))
    with pytest.raises(RuntimeError, match='set_robot_mode'):
        R.wait_dsr_clients(D, timeout_s=0.1)


def test_falls_back_to_service_list():
    class Node:
        n = 0
        def get_service_names_and_types(self):
            self.n += 1
            base = [('/dsr01/dsr_controller2/system/set_robot_mode', ['x'])]
            return base if self.n < 2 else base + [('/dsr01/dsr_controller2/tcp/set_current_tcp', ['x']),
                                                   ('/dsr01/dsr_controller2/tool/set_current_tool', ['x'])]
    nd = Node()
    assert R.wait_dsr_clients(fake_D(), nd, timeout_s=5) == 3 and nd.n == 2
    assert R.wait_dsr_clients(fake_D(), None) == 0              # 확인할 방법 없음 → 그냥 진행
