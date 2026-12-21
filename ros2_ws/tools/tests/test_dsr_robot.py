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
                                                   ('/dsr01/dsr_controller2/tool/set_current_tool', ['x']),
                                                   ('/dsr01/dsr_controller2/tool/get_current_tool', ['x']),
                                                   ('/dsr01/dsr_controller2/system/get_robot_system', ['x'])]
    nd = Node()
    assert R.wait_dsr_clients(fake_D(), nd, timeout_s=5) == 5 and nd.n == 2
    assert R.wait_dsr_clients(fake_D(), None) == 0              # 확인할 방법 없음 → 그냥 진행


@pytest.mark.parametrize('names,ret,expected', [
    (['Tool Weight', 'Tool Weight'], 0, []),
    (['', 'Tool Weight'], 0, ['Tool Weight']),
])
def test_select_registered_tool(names, ret, expected):
    calls = []
    d = fake_D(get_robot_system=lambda: 0, get_tool=iter(names).__next__,
               set_tool=lambda name: calls.append(name) or ret)
    R.select_tool(d, 'Tool Weight')
    assert calls == expected


@pytest.mark.parametrize('system,names,ret,reason', [
    (-1, [], 0, '구분 조회 실패'), (0, [-1], 0, '공구 조회 실패'),
    (0, [''], -1, '공구 선택 실패'), (0, ['', ''], 0, '조회 불일치'),
])
def test_invalid_tool_blocks_real_initialization(system, names, ret, reason):
    d = fake_D(get_robot_system=lambda: system, get_tool=iter(names).__next__, set_tool=lambda name: ret)
    with pytest.raises(RuntimeError, match=reason):
        R.select_tool(d, 'Tool Weight')


def test_virtual_controller_without_tool():
    R.select_tool(fake_D(get_robot_system=lambda: 1, set_tool=lambda name: -1), 'Tool Weight')
