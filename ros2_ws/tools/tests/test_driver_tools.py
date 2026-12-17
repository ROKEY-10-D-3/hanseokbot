"""driver_guard·driver_probe·BoundedRclpy (12/16 멈춘 드라이버 사고). ROS 없이 돈다."""
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
import driver_guard as G  # noqa: E402
import driver_probe as P  # noqa: E402
from dsr_robot import BoundedRclpy, DsrNoReply  # noqa: E402


class Fut:
    def __init__(self, done_at, clock):
        self.at, self.clock = done_at, clock

    def done(self):
        return self.clock() >= self.at


def bounded(moved, done_at, limit=10.0):
    now = [0.0]

    class Real:
        x = 7

        def spin_until_future_complete(self, node, fut, ex=None, timeout_sec=None):
            now[0] += timeout_sec
    b = BoundedRclpy(Real(), lambda: moved(now[0]), limit_s=limit, clock=lambda: now[0])
    assert b.x == 7                                            # 나머지 rclpy 기능은 그대로
    b.spin_until_future_complete(None, Fut(done_at, lambda: now[0]))
    return now[0]


def test_bounded_wait():
    assert bounded(lambda t: None, 3.0) == 3.0
    assert bounded(lambda t: t if t < 60 else 60.0, 62.0) == 62.0      # 60초 걸리는 동기 이동: 움직이는 동안은 기다림
    with pytest.raises(DsrNoReply):
        bounded(lambda t: None, 1e9)
    with pytest.raises(DsrNoReply):
        bounded(lambda t: min(t, 5.0), 1e9)                           # 5초에 멈춘 뒤 답이 없음


def test_probe_decide():
    assert not P.decide([])[0] and not P.decide([1])[0] and not P.decide([1, None])[0]
    assert P.decide([None, 3, 1, 1])[0]
    assert '비상정지' in P.decide([1, 6])[1]


DRV = ['/opt/ros/jazzy/lib/controller_manager/ros2_control_node', '--ros-args', '-r', '__ns:=/dsr01']


def test_gripper_helpers_count_as_driver():
    """12/16: 본체는 꺼졌는데 그리퍼 통신 등 4개가 남았고 '남은 것 없음'이라고 했음"""
    ns = ['--ros-args', '-r', '__ns:=/dsr01']
    assert G.is_driver(['/usr/bin/python3', '/x/OnRobotRGControllerServer', *ns])
    assert G.is_driver(['/opt/ros/jazzy/lib/robot_state_publisher/robot_state_publisher', *ns])
    assert not G.is_driver(['/usr/bin/python3', '/x/joint_state_publisher', '--ros-args'])      # 다른 로봇


def test_leftovers():
    table = [(10, 1, 10, ['bash'], '70'), (20, 10, 10, ['/usr/bin/python3', '/opt/ros/jazzy/bin/ros2', 'launch'], '70'),
             (21, 20, 10, DRV, '70'), (30, 1, 30, DRV, '70'), (40, 1, 40, ['x/ros2_control_node', '__ns:=/other'], '70')]
    assert G.leftovers(table) == ([30], [21])
    assert G.root_of(21, table) == 20


def test_request_restart_needs_real_guard(tmp_path, monkeypatch):
    f = tmp_path / 'p'
    monkeypatch.setattr(P, 'pidfile', lambda: f)
    assert P.request_driver_restart() is False
    f.write_text(str(os.getpid()))                            # 번호가 다른 프로그램의 것이면 신호를 보내지 않음
    assert P.request_driver_restart() is False


def guard_run(tmp_path, child):
    env = {**os.environ, 'ROS_DOMAIN_ID': '177'}
    prog = f'import driver_guard as G; G.leftovers = lambda t: ([], []); G.STEPS = ((2, 1.0), (15, 1.0), (9, 1.0)); ' \
           f'import sys; sys.exit(G.Guard([sys.executable, "-c", {child!r}]).run())  # driver_guard.py'
    return subprocess.Popen([sys.executable, '-c', prog], cwd=TOOLS, env=env, stdout=subprocess.PIPE, text=True)


STUBBORN = ('import signal,subprocess,sys,time,os; signal.signal(2, signal.SIG_IGN); signal.signal(15, signal.SIG_IGN); '
            'open(os.environ["OUT"],"a").write(f"{os.getpid()}\\n"); time.sleep(60)')


def test_guard_kills_hung_driver_and_restarts(tmp_path, monkeypatch):
    out = tmp_path / 'pids'
    monkeypatch.setenv('OUT', str(out))
    p = guard_run(tmp_path, STUBBORN)

    def pids(n):
        end = time.monotonic() + 10
        while time.monotonic() < end:
            got = out.read_text().split() if out.exists() else []
            if len(got) >= n:
                return [int(x) for x in got]
            time.sleep(0.05)
        raise AssertionError('드라이버가 안 켜짐')
    first = pids(1)[0]
    p.send_signal(signal.SIGUSR1)                              # 다시 켜기
    second = pids(2)[1]
    assert not Path(f'/proc/{first}').exists()
    p.send_signal(signal.SIGINT)
    assert p.wait(15) == 0
    assert not Path(f'/proc/{second}').exists()                # INT·TERM을 무시해도 남지 않음


def test_only_running_node_counts():
    """12/17: 파일을 편집기로 열어 둔 것까지 로봇 노드로 보고 껐음"""
    assert G.is_node(['python3', 'ros2_ws/tools/hanseokbot_node.py', '--ros-args'])
    assert not G.is_node(['vim', 'hanseokbot_node.py']) and not G.is_node(['less', '/x/hanseokbot_node.py'])
    assert G.is_guard(['python3', '/x/driver_guard.py', '--', 'ros2']) and not G.is_guard(['python3', 'driver_guard.py', '--clean'])


def test_clean_leaves_other_domain(monkeypatch):
    table = [(5, 1, 5, ['python3', '/x/hanseokbot_node.py'], '99'), (6, 1, 6, ['python3', '/x/hanseokbot_node.py'], '70'),
             (7, 1, 7, ['python3', '/x/driver_guard.py', '--', 'ros2'], '70'), (8, 7, 8, DRV, '70')]
    killed = []

    def kill(pid, sig):
        killed.append(pid)
        table[:] = [p for p in table if p[0] != pid and not (pid == 7 and p[0] == 8)]
    monkeypatch.setattr(G, 'procs', lambda: list(table))
    monkeypatch.setattr(G.os, 'kill', kill)
    assert G.clean() == 0
    assert killed == [6, 7] and [p[0] for p in table] == [5]          # 노드 → 드라이버 관리(드라이버를 끄고 나감), 연습용은 그대로
