"""Pick the brush pen out of its holder (cap stays in the holder) / put it back.

  python3 ros2_ws/tools/pen_station.py pick --plan    # print the moves only, robot does not move
  python3 ros2_ws/tools/pen_station.py pick           # home → above holder → straight down → grip → pull up (uncap) → home
  python3 ros2_ws/tools/pen_station.py up --mm 100    # from where it is now, straight up 100 mm (movel, BASE +Z)
  python3 ros2_ws/tools/pen_station.py place          # home → above holder → down to place_start → step down into cap → open → up → home

Written in the team's real-robot pattern (ws_dsr/src/rokey/rokey/block_sort.py, verified on the robot):
- every move is movel (straight line, BASE frame) except home (movej to robot.yaml home_posj); no movejx/sol
- every motion's return value is checked: != 0 → stop at once (collision / protective stop)
- gripper = controller digital outputs (DO1 close, DO2 open) + wait
- pushing down with force: no set_desired_force (on the ROS2 path it does not push, block_sort note) →
  compliance on, step_mm movel steps down, read the force after each step
- TCP / tool set in MANUAL mode, then back to AUTONOMOUS

Reference pose: workspace.json poses.pen_holder = the pose holding the capped pen in the holder, read on the pendant
(BASE, TCP robot.yaml pen_station.tcp = GripperDA_v1) → x y z used as is; orientation = robot.yaml robot.orientation.
Not verified on the robot yet.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import workspace_lib as W  # noqa: E402

CONFIG = HERE.parent / 'config'


# ---------- pure part (tested) ----------
def holder_pose(ws):
    p = (ws.get('poses') or {}).get('pen_holder')
    if not p:
        raise SystemExit('workspace.json에 poses.pen_holder 없음: calibrate.py pose pen_holder 먼저')
    return p


def grip_xyz(ws):
    return [float(v) for v in holder_pose(ws)['posx'][:3]]


def check_tcp(taught, now):
    """The pose's x y z only mean the same point when moving with the TCP it was taught with."""
    if taught and now and taught != now:
        raise SystemExit(f'집기 TCP는 {now}인데 pen_holder는 TCP {taught}에서 읽은 값 → '
                         f'calibrate.py pose pen_holder로 다시 가르치세요')


def plan(step, g, ps):
    """→ list of (action, arg, note). action: home | open | close | move (arg = (x, y, z), speed name)
    | insert (arg = target z). Pure: used for --plan and tests."""
    x, y, z = g
    up = lambda d: (x, y, z + d)                                   # noqa: E731
    if step == 'pick':
        return [('home', None, '홈 (movej)'),
                ('open', None, '그리퍼 열기'),
                ('move', (up(ps['approach_mm']), 'move_speed'), f"거치대 위 {ps['approach_mm']:g} mm (movel)"),
                ('move', (up(0), 'pick_speed'), '수직으로 내려가 잡는 자세 (movel, 느리게)'),
                ('close', None, '그리퍼 닫기'),
                ('move', (up(ps['lift_mm']), 'pick_speed'), f"{ps['lift_mm']:g} mm 들어 올림 — 뚜껑은 거치대에 남음"),
                ('move', (up(ps['approach_mm']), 'move_speed'), '대기 높이로'),
                ('home', None, '홈 (movej)')]
    if step == 'place':
        return [('home', None, '홈 (movej)'),
                ('move', (up(ps['approach_mm']), 'move_speed'), f"거치대 위 {ps['approach_mm']:g} mm (movel)"),
                ('move', (up(ps['place_start_mm']), 'pick_speed'), f"뚜껑 위 {ps['place_start_mm']:g} mm까지 (movel)"),
                ('insert', z, f"순응 제어 + {ps['step_mm']:g} mm씩 내려 꽂기 (힘 {ps['place_force_n']:g} N 넘으면 멈춤) → 그리퍼 열기"),
                ('move', (up(ps['approach_mm']), 'move_speed'), '대기 높이로'),
                ('home', None, '홈 (movej)')]
    raise ValueError(step)


def insert_steps(z_from, z_to, step):
    """Commanded z after each step, from z_from down to z_to (last step shorter)."""
    out, z = [], z_from
    while z - z_to > 1e-6:
        z = max(z_to, z - step)
        out.append(round(z, 3))
    return out


# ---------- robot part (team block_sort.py pattern) ----------
class Station:
    def __init__(self, cfg, tcp, home_speed):
        import rclpy
        import DR_init
        from rclpy.signals import SignalHandlerOptions
        rc = cfg['robot']
        # setattr, not `DR_init.__dsr__id = ...`: inside a class body Python mangles __names (dsr_robot.py note)
        setattr(DR_init, '__dsr__id', rc['id'])
        setattr(DR_init, '__dsr__model', rc['model'])
        rclpy.init(signal_handler_options=SignalHandlerOptions.NO)
        self.node = rclpy.create_node('hanseokbot_pen_station', namespace=rc['id'])
        setattr(DR_init, '__dsr__node', self.node)
        time.sleep(3)                                    # service discovery (calibrate/dsr_robot: early calls can hang)
        import DSR_ROBOT2 as D
        from DR_common2 import posx, posj
        self.D, self.posx, self.posj = D, posx, posj
        self.ori, self.home_j = rc['orientation'], rc['home_posj']
        self.home_v = home_speed
        # set_tcp / set_tool only apply in MANUAL mode (block_sort note) → set, then back to AUTONOMOUS
        self._ok(D.set_robot_mode(D.ROBOT_MODE_MANUAL), 'set_robot_mode(MANUAL)')
        try:
            D.set_tool(rc['tool'])
            if D.set_tcp(tcp) != 0:
                spec = (cfg.get('tcps') or {}).get(tcp)
                if not spec:
                    raise SystemExit(f'set_tcp({tcp}) 실패: 펜던트에 없음')
                D.add_tcp(tcp, W.tcp_pose(spec))
                self._ok(D.set_tcp(tcp), f'set_tcp({tcp})')
        finally:
            self._ok(D.set_robot_mode(D.ROBOT_MODE_AUTONOMOUS), 'set_robot_mode(AUTONOMOUS)')
        print(f'TCP {D.get_tcp()} (기대 {tcp})')

    @staticmethod
    def _ok(ret, what):
        if ret != 0:
            raise SystemExit(f'{what} 실패 (ret={ret}) — 충돌·보호정지·알람 여부를 펜던트에서 확인')

    def where(self):
        p, _ = self.D.get_current_posx(ref=self.D.DR_BASE)
        return [round(v, 1) for v in p[:3]] if p is not None else None

    def home(self):
        v, a = self.home_v
        self._ok(self.D.movej(self.posj(*self.home_j), vel=v, acc=a), 'movej(home)')

    def move(self, xyz, vel, acc):
        self._ok(self.D.movel(self.posx(*xyz, *self.ori), vel=vel, acc=acc, ref=self.D.DR_BASE), f'movel{tuple(xyz)}')

    def step_down(self, dz, vel, acc):
        self._ok(self.D.movel(self.posx(0, 0, -dz, 0, 0, 0), vel=vel, acc=acc, ref=self.D.DR_BASE,
                              mod=self.D.DR_MV_MOD_REL), 'movel(step)')

    def gripper(self, close, wait_s=0.5):
        on, off = (1, 2) if close else (2, 1)
        self._ok(self.D.set_digital_output(off, self.D.OFF), f'set_digital_output({off})')
        self._ok(self.D.set_digital_output(on, self.D.ON), f'set_digital_output({on})')
        self.D.wait(wait_s)

    def force(self):
        f = self.D.get_tool_force(ref=self.D.DR_BASE)
        if not isinstance(f, (list, tuple)) or len(f) < 6:
            raise SystemExit('get_tool_force 실패')
        return [float(v) for v in f]

    def close(self):
        import rclpy
        self.node.destroy_node()
        rclpy.shutdown()


def insert(st, z_from, z_to, ps):
    """Compliance on → step down, check force each step (block_sort measure_height pattern).
    → (ok, reason, z_reached). Compliance stays on: open the gripper, then go up, then release (no snap)."""
    D = st.D
    st._ok(D.task_compliance_ctrl(stx=ps['place_stiffness'], time=0.5), 'task_compliance_ctrl')
    D.wait(0.5)
    f0 = st.force()
    sv, sa = ps['step_speed']
    z = z_from
    for z_next in insert_steps(z_from, z_to + ps['seat_tol_mm'], ps['step_mm']):
        st.step_down(z - z_next, sv, sa)
        z = z_next
        f = st.force()
        if max(abs(v) for v in f[:3]) >= ps['force_limit_n']:
            return False, f'힘 한계 {ps["force_limit_n"]} N', z
        if abs(f[0] - f0[0]) >= ps['lateral_limit_n'] or abs(f[1] - f0[1]) >= ps['lateral_limit_n']:
            return False, '옆 힘 (뚜껑 구멍과 xy 어긋남?)', z
        if abs(f[2] - f0[2]) >= ps['place_force_n']:
            return z <= z_to + ps['seat_tol_mm'] + 1e-6, f'누르는 힘 {abs(f[2] - f0[2]):.1f} N', z
    return True, '목표 높이 도달', z


def run(st, steps, g, ps):
    x, y, z = g
    speeds = {'move_speed': ps['move_speed'], 'pick_speed': ps['pick_speed']}
    for act, arg, note in steps:
        print(f'- {note}')
        if act == 'home':
            st.home()
        elif act == 'open':
            st.gripper(close=False)
        elif act == 'close':
            st.gripper(close=True)
        elif act == 'move':
            xyz, sp = arg
            st.move(xyz, *speeds[sp])
        elif act == 'insert':
            place_insert(st, z + ps['place_start_mm'], arg, ps)
        print(f'  지금 {st.where()}')


def place_insert(st, z_from, z_to, ps):
    """insert → open (pen stays) or keep holding on failure → back off 3 mm → release compliance (block_sort order:
    releasing while pressed makes the arm snap to the commanded pose)."""
    ok, why, zr = False, '중단', z_from
    try:
        ok, why, zr = insert(st, z_from, z_to, ps)
        print(f'  {why}: z {zr:.2f} (목표 {z_to:.2f})')
        if ok:
            st.gripper(close=False)
        st.D.movel(st.posx(0, 0, 3.0, 0, 0, 0), vel=ps['step_speed'][0], acc=ps['step_speed'][1],
                   ref=st.D.DR_BASE, mod=st.D.DR_MV_MOD_REL)
    finally:
        st.D.release_compliance_ctrl()
    if not ok:
        raise SystemExit(f'꽂기 실패({why}): 붓펜을 쥔 채 멈춤, 목표보다 {zr - z_to:.1f} mm 위 → 펜 밀림·뚜껑 위치 확인')


def move_up(cfg, ps, mm):
    """Straight up from the current pose (relative movel, BASE +Z), orientation unchanged."""
    if not 0 < mm <= 300:
        raise SystemExit('--mm 는 0~300')
    st = Station(cfg, ps.get('tcp') or cfg['robot']['tcp'], ps['home_speed'])
    try:
        print(f'지금 {st.where()} → 위로 {mm:g} mm')
        v, acc = ps['pick_speed']
        st._ok(st.D.movel(st.posx(0, 0, mm, 0, 0, 0), vel=v, acc=acc, ref=st.D.DR_BASE, mod=st.D.DR_MV_MOD_REL),
               f'movel(+{mm:g} mm)')
        print(f'완료: 지금 {st.where()}')
    finally:
        st.close()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('step', choices=['pick', 'place', 'up'])
    ap.add_argument('--mm', type=float, default=100.0, help='up: 위로 올릴 거리 [mm]')
    ap.add_argument('--plan', action='store_true', help='로봇을 움직이지 않고 순서·좌표만 출력')
    a = ap.parse_args()
    cfg = yaml.safe_load((CONFIG / 'robot.yaml').read_text())
    ps = cfg['pen_station']
    if a.step == 'up':
        return move_up(cfg, ps, a.mm)
    ws = W.load(CONFIG / 'workspace.json')
    tcp = ps.get('tcp') or cfg['robot']['tcp']
    hp = holder_pose(ws)
    g, taught_tcp = grip_xyz(ws), hp.get('tcp_at_measure')
    check_tcp(taught_tcp, tcp)
    steps = plan(a.step, g, ps)
    print(f"{a.step}: BASE 좌표, TCP {tcp}, 잡는 자세 ({g[0]:.1f}, {g[1]:.1f}, {g[2]:.1f}), "
          f"자세 A B C = {cfg['robot']['orientation']}")
    if a.plan:
        for act, arg, note in steps:
            where = f" → ({arg[0][0]:.1f}, {arg[0][1]:.1f}, {arg[0][2]:.1f})" if act == 'move' else ''
            print(f'- {note}{where}')
        return
    st = Station(cfg, tcp, ps['home_speed'])
    try:
        print(f'지금 {st.where()}')
        run(st, steps, g, ps)
        print('완료')
    finally:
        st.close()                                       # no auto-home: after a failure, look first


if __name__ == '__main__':
    main()
