#!/usr/bin/env python3
"""driver_guard.py — 두산 드라이버를 맡는 프로세스: 시작 전 검사, 순서대로 끄기, 다시 켜기.

  python3 driver_guard.py -- ros2 launch m0609_rg2_bringup bringup.launch.py mode:=real …
  python3 driver_guard.py --clean          남은 드라이버와 로봇 노드를 순서대로 끔 (scripts/stop_hanseokbot.sh)

왜 있나 (12/16): 멈춘 드라이버가 Ctrl+C 뒤에도 남아, 새로 켠 프로그램의 요청을 가로채 INIT에서 세 번 멈췄다.
  시작  남은 드라이버가 있으면: 부모를 잃은 것(껐는데 남은 것)은 끄고, 누가 쓰는 중이면 시작하지 않고 알림
  끝    로봇 노드가 먼저 끝나기를 기다린 뒤(로봇 정지 명령에 드라이버가 필요) 드라이버를 끔. 안 꺼지면 강제 종료
  SIGUSR1  드라이버만 껐다 켬 (관리자 '로봇 다시 연결')
드라이버는 자기 세션에서 돈다 → 터미널 Ctrl+C를 바로 받지 않고, 남은 자식을 세션 번호로 빠짐없이 찾는다.
"""
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import driver_probe as P

NODE_WAIT_S = 18.0                       # 로봇 노드가 정지를 부르고 끝날 시간 (hanseokbot_node finally 최대 약 11초, launch가 TERM을 보내는 15초보다 길게)
STEPS = ((signal.SIGINT, 8.0), (signal.SIGTERM, 4.0), (signal.SIGKILL, 2.0))


def say(m):
    print(f'[드라이버 관리] {m}', flush=True)


# ---------------------------------------------------------------- /proc 읽기

def procs():
    """[(pid, ppid, sid, argv, domain)] 좀비 제외"""
    out = []
    for d in Path('/proc').iterdir():
        if not d.name.isdigit():
            continue
        try:
            stat = (d / 'stat').read_text().rsplit(')', 1)[1].split()
            argv = (d / 'cmdline').read_bytes().decode(errors='replace').split('\0')[:-1]
            if stat[0] == 'Z' or not argv:
                continue
            try:
                env = (d / 'environ').read_bytes().decode(errors='replace').split('\0')
                dom = next((e.split('=', 1)[1] for e in env if e.startswith('ROS_DOMAIN_ID=')), '0')
            except OSError:
                dom = None
            out.append((int(d.name), int(stat[1]), int(stat[3]), argv, dom))
        except (OSError, IndexError, ValueError):
            continue
    return out


# bringup.launch.py가 함께 띄우는 것 전부. 본체만 보면 그리퍼 통신 등이 남는다 (12/16 실제로 4개가 남음)
DRIVER_PROGS = {'ros2_control_node', 'OnRobotRGControllerServer', 'gripper_joint_state_publisher.py', 'gripper_virtual_node.py',
                'joint_state_publisher', 'robot_state_publisher', 'spawner', 'run_emulator', 'static_transform_publisher', 'rviz2'}


def is_driver(argv):
    return '__ns:=/dsr01' in argv and any(os.path.basename(a) in DRIVER_PROGS for a in argv[:2])


def _runs(argv, script):
    """파이썬이 그 스크립트를 실행 중인가 (vim·less로 열어 둔 것은 아님)"""
    return len(argv) > 1 and os.path.basename(argv[0]).startswith('python') and os.path.basename(argv[1]) == script


def is_node(argv):
    return _runs(argv, 'hanseokbot_node.py')


def is_guard(argv):
    return _runs(argv, 'driver_guard.py') and '--' in argv


def root_of(pid, table):
    """드라이버를 띄운 가장 바깥 ros2 launch / driver_guard (없으면 자신)"""
    by = {p[0]: p for p in table}
    top, cur = pid, by.get(pid)
    while cur is not None:
        if any(os.path.basename(a) in ('ros2', 'driver_guard.py') for a in cur[3][:3]):
            top = cur[0]
        cur = by.get(cur[1])
    return top


def leftovers(table):
    """→ (부모 잃은 드라이버, 쓰는 중인 드라이버). 띄운 launch가 없으면 부모를 잃은 것."""
    lost, used = [], []
    for p in table:
        if is_driver(p[3]):
            (lost if root_of(p[0], table) == p[0] else used).append(p[0])
    return lost, used


# ---------------------------------------------------------------- 끄기

def stop_pids(find, steps=STEPS):
    """find() → 지금 남은 pid 목록. INT → TERM → KILL 순서로, 남지 않을 때까지. 다 꺼졌으면 True."""
    for sig, wait in steps:
        pids = find()
        if not pids:
            return True
        if sig != signal.SIGINT:
            say(f'안 꺼져서 {signal.Signals(sig).name}: {pids}')
        for pid in pids:
            try:
                os.kill(pid, sig)
            except ProcessLookupError:
                pass
        end = time.monotonic() + wait
        while time.monotonic() < end:
            if not find():
                return True
            time.sleep(0.2)
    return not find()


def in_session(sid):
    return [p[0] for p in procs() if p[2] == sid]


def nodes(domain):
    return [p[0] for p in procs() if is_node(p[3]) and p[4] == domain]


def wait_node_gone(domain, timeout=NODE_WAIT_S):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if not nodes(domain):
            return True
        time.sleep(0.1)
    return False


class Guard:
    def __init__(self, cmd):
        self.cmd, self.proc = cmd, None
        self.quit = self.restart = False
        self.domain = os.environ.get('ROS_DOMAIN_ID', '0')

    def start(self):
        self.proc = subprocess.Popen(self.cmd, start_new_session=True)

    def stop(self):
        if self.proc is None:
            return True
        sid = self.proc.pid
        # 먼저 바깥 launch에만 INT → 자식을 순서대로 정리. 그래도 남으면 세션 전체에 TERM·KILL
        if self.proc.poll() is None:
            self.proc.send_signal(signal.SIGINT)
            try:
                self.proc.wait(STEPS[0][1])
            except subprocess.TimeoutExpired:
                pass
        ok = stop_pids(lambda: (self.proc.poll(), in_session(sid))[1], STEPS[1:])
        if not ok:
            say(f'⚠ 끝까지 안 꺼짐: {in_session(sid)}')
        return ok

    def run(self):
        lost, used = leftovers(procs())
        if lost:
            say(f'이전에 남은 드라이버를 끕니다: {lost}')
            stop_pids(lambda: leftovers(procs())[0])
        if used:
            say(f'❌ 다른 두산 드라이버가 이미 켜져 있습니다 (pid {used}). 그 터미널에서 Ctrl+C로 끄거나 '
                'scripts/stop_hanseokbot.sh 를 실행한 뒤 다시 켜세요.')
            return 1
        signal.signal(signal.SIGINT, lambda *_: setattr(self, 'quit', True))
        signal.signal(signal.SIGTERM, lambda *_: setattr(self, 'quit', True))
        signal.signal(signal.SIGUSR1, lambda *_: setattr(self, 'restart', True))
        pf = P.pidfile()
        pf.write_text(str(os.getpid()))
        code = 0
        try:
            self.start()
            while not self.quit:
                if self.restart:
                    self.restart = False
                    say('드라이버를 다시 켭니다')
                    if not self.stop():
                        code = 1
                        break
                    self.start()
                if self.proc.poll() is not None:
                    say(f'드라이버가 스스로 꺼짐 (코드 {self.proc.returncode})')
                    code = 1
                    break
                time.sleep(0.2)
            if self.quit and not wait_node_gone(self.domain):
                say('로봇 노드가 아직 안 끝났지만 드라이버를 끕니다')
        finally:
            self.stop()
            try:
                pf.unlink()
            except OSError:
                pass
        say('드라이버 종료 확인')
        return code


def clean():
    """남은 것 모두 끄기: 로봇 노드 → 드라이버 관리 → 바깥 launch → 드라이버. 사용자가 직접 부를 때만.
    로봇 노드는 실제 도메인(70)과 켜져 있는 드라이버의 도메인 것만: 다른 도메인의 연습용은 두고 간다."""
    doms = {'70'} | {p[4] for p in procs() if is_driver(p[3]) and p[4] is not None}
    # 노드가 쓰던 동작을 정지하고 끝낼 시간을 준다 (hanseokbot_node finally 최대 약 11초)
    stop_pids(lambda: [p[0] for p in procs() if is_node(p[3]) and p[4] in doms], ((signal.SIGINT, 15.0), *STEPS[1:]))
    # 터미널의 launch는 혼자 받은 INT를 자식에게 넘기지 않는다 → 드라이버 관리에 직접. 드라이버를 끄고 나가면 launch도 끝남
    stop_pids(lambda: [p[0] for p in procs() if is_guard(p[3])], ((signal.SIGINT, 20.0),))

    def outer():
        t = procs()
        return sorted({root_of(p[0], t) for p in t if is_driver(p[3])})
    if outer():
        stop_pids(outer, ((signal.SIGINT, 25.0),))
    ok = stop_pids(lambda: [p[0] for p in procs() if is_driver(p[3])], STEPS[1:])
    say('남은 드라이버 없음' if ok else '⚠ 드라이버가 안 꺼짐: 로봇 컨트롤러 연결을 확인하세요')
    return 0 if ok else 1


if __name__ == '__main__':
    av = sys.argv[1:]
    if av == ['--clean']:
        sys.exit(clean())
    if len(av) < 2 or av[0] != '--':
        sys.exit('사용법: driver_guard.py -- <드라이버 실행 명령> | --clean')
    sys.exit(Guard(av[1:]).run())
