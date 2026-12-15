"""Pick the brush pen out of its holder (cap stays in the holder) / put it back.

기본은 기울여 깊게 잡기 (2026-12-15, robot.yaml tilt_grip: 자세 A 90, B 180 − 30, C 90, 잡는 손끝 z 105.87).
--vertical = 예전 수직 잡기 (poses.pen_holder 그대로). 쥐는 방식은 write_text·calibrate pen·zero와 같아야 함.

  python3 ros2_ws/tools/pen_station.py pick --plan    # print the moves only, robot does not move
  python3 ros2_ws/tools/pen_station.py pick           # home → above holder → straight down → grip → pull up (uncap) → home
  python3 ros2_ws/tools/pen_station.py up --mm 100    # from where it is now, straight up 100 mm (movel, BASE +Z)
  python3 ros2_ws/tools/pen_station.py home           # movej to robot.yaml home_posj (gripper unchanged)
  python3 ros2_ws/tools/pen_station.py home --mm 50   # first straight up 50 mm, then home (near paper / holder)
  python3 ros2_ws/tools/pen_station.py place          # home → above holder → fast down to cap mouth + clear → force-push into cap → open → up → home

Written in the team's real-robot pattern (ws_dsr/src/rokey/rokey/block_sort.py, verified on the robot):
- every move is movel (straight line, BASE frame) except home (movej to robot.yaml home_posj); no movejx/sol
- every motion's return value is checked: != 0 → stop at once (collision / protective stop)
- gripper = controller digital outputs (DO1 close, DO2 open) + wait
- pushing the pen into its cap (place): compliance + set_desired_force, one continuous push (2026-12-13).
  block_sort notes set_desired_force does not push on the ROS2 path, but our calibrate.py workspace touch_down uses
  the same calls and found all 5 points on the real robot (2026-12-11), so it is used here. The earlier 0.5 mm movel
  steps were slow and jerky (60 stops) and judged "seated" by the commanded z, so the pen was released in the air.
  Seated = BOTTOM FORCE: the measured z stops and the push force rises (the pen is all the way in), and that z is
  within seat_below_mm below / seat_above_mm above the grip z (a check, not the rule: writing presses the pen up
  in the gripper, so it bottoms out lower — 2026-12-14). The gripper opens while the pen is still pressed, then the
  force is released (releasing first sprang the arm up and pulled the pen out of the cap, 2026-12-14).
  The earlier rule "measured z <= grip z + 0.3" released before the force rose (peak 5 N with 20 N commanded).
- TCP / tool set in MANUAL mode, then back to AUTONOMOUS

Reference pose: workspace.json poses.pen_holder = the pose holding the capped pen in the holder, read on the pendant
(BASE, TCP robot.yaml robot.tcp = GripperDA_v1, the one TCP of every script) → x y z used as is; orientation = robot.yaml robot.orientation.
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
import pen_state as PST  # noqa: E402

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


def plan(step, g, ps, old=False):
    """→ list of (action, arg, note). action: home | open | close | move (arg = (x, y, z), speed name)
    | insert (arg = target z). Pure: used for --plan and tests. old: place --old (only the insert note differs)."""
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
                ('move', (up(place_start(ps)), 'pick_speed'),
                 f"펜 끝이 뚜껑 입구 {ps['place_clear_mm']:g} mm 위 = 잡는 높이 +{place_start(ps):g} mm (movel)"),
                ('insert', z, f"순응 + 힘 제어로 한 번에 꽂기 (아래로 {ps['place_force_n']:g} N) → "
                              + (f"[이전 방식] 더 안 내려가고 힘이 +{ps['seat_force_n']:g} N 오르면 바닥, 잡는 높이 "
                                 f"±{OLD_SEAT_WINDOW_MM:g} mm 안이면 힘 해제 → 그리퍼 열기" if old else
                                 f"잡는 높이 −{ps['seat_below_mm']:g}~+{ps['seat_above_mm']:g} mm 안에서 힘이 "
                                 f"+{ps['seat_force_n']:g} N 오르면 바로 바닥 → 누른 채 그리퍼 열기 → 힘 해제")),
                ('move', (up(ps['approach_mm']), 'move_speed'), '대기 높이로'),
                ('home', None, '홈 (movej)')]
    raise ValueError(step)


def place_start(ps):
    """Height above the grip z where the fast movel ends: the pen tip is place_clear_mm above the cap mouth."""
    return ps['cap_depth_mm'] + ps['place_clear_mm']


def _still(hist, now, window_s, mm):
    """True when the measured z moved less than mm over the last window_s (needs that much history)."""
    old = [z for t, z in hist if now - t >= window_s]
    return bool(old) and old[-1] - hist[-1][1] < mm


OLD_SEAT_WINDOW_MM = 2.0   # place --old: the 12/13 rule (seat_window_mm 2.0, ± the same both ways)


def insert_state(hist, dfz, z_seat, ps, now, old=False):
    """Judge one sample of the force push (bottom-force rule, 2026-12-13; window split 2026-12-14).
    hist = [(t, measured z), ...] so far; dfz = downward force rise since the push started [N].
    The window is asymmetric: writing presses the pen up inside the gripper, so a fully seated pen bottoms out
    BELOW the taught grip z (12/14: seated pen judged too_deep at −2.07 mm with ±2.0, force +12.1 N). Bottom force
    is checked first, so a pen that reached the cap bottom is not failed for sitting low.
    Seated does NOT wait for "stopped" inside the window (12/14 2nd try: force rose to 18.2 N but z kept going
    down to −4.01 mm — the pen slid up between the fingers once the cap bottom pushed back, so "stopped" never
    came). Inside the window the force rise alone means the bottom: open at once before it slips further.
    → 'seated'   : dfz ≥ seat_force_n with z within z_seat − seat_below_mm … z_seat + seat_above_mm
      'blocked'  : stopped with force but more than seat_above_mm ABOVE the seat (pen on the cap rim / stuck)
      'too_deep' : more than seat_below_mm BELOW the seat (pen slipped a lot in the gripper / no cap)
      'stalled'  : stopped without the force rise for stall_s
      'moving'
    old=True: the 12/13 rule kept for before/after videos (place --old): ± OLD_SEAT_WINDOW_MM and too_deep
    checked BEFORE the bottom force."""
    z = hist[-1][1]
    if old:
        if z < z_seat - OLD_SEAT_WINDOW_MM:
            return 'too_deep'
        if dfz >= ps['seat_force_n'] and _still(hist, now, ps['seat_still_s'], ps['seat_still_mm']):
            return 'seated' if z <= z_seat + OLD_SEAT_WINDOW_MM else 'blocked'
        return 'stalled' if _still(hist, now, ps['stall_s'], ps['stall_mm']) else 'moving'
    lo, hi = z_seat - ps['seat_below_mm'], z_seat + ps['seat_above_mm']
    if dfz >= ps['seat_force_n']:
        if lo <= z <= hi:
            return 'seated'
        if z > hi and _still(hist, now, ps['seat_still_s'], ps['seat_still_mm']):
            return 'blocked'
    if z < lo:
        return 'too_deep'
    if _still(hist, now, ps['stall_s'], ps['stall_mm']):
        return 'stalled'
    return 'moving'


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

    def z(self):
        p, _ = self.D.get_current_posx(ref=self.D.DR_BASE)
        if p is None:
            raise SystemExit('get_current_posx 실패')
        return float(p[2])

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

    def gap(self, pad_mm, timeout=2.0):
        """Gap between the rubber pads [mm] from the OnRobot driver, None if it does not publish."""
        import gripper as G
        w = G.width_now(self.node, timeout)
        return None if w is None else w - 2 * pad_mm

    def close(self):
        import rclpy
        self.node.destroy_node()
        rclpy.shutdown()


def insert(st, z_seat, ps, old=False):
    """Compliance (z soft) + desired force straight down, watching the MEASURED z (calibrate touch_down order:
    compliance → force → watch). → (ok, reason, z_measured, peak_n). Compliance AND the desired force stay on when
    it returns: the caller opens the gripper while the pen is still pressed, then releases the force
    (place_insert). On an exception the force is released here."""
    D = st.D
    st._ok(D.set_ref_coord(D.DR_BASE), 'set_ref_coord(DR_BASE)')
    st._ok(D.task_compliance_ctrl(stx=ps['place_stiffness'], time=0.3), 'task_compliance_ctrl')
    force_on, peak, z = False, 0.0, st.z()
    rows = []                                            # every sample → ros2_ws/logs/place_<time>.csv
    try:
        D.wait(0.3)
        f0 = st.force()
        force_on = True
        st._ok(D.set_desired_force(fd=[0, 0, -ps['place_force_n'], 0, 0, 0], dir=[0, 0, 1, 0, 0, 0],
                                   time=0.2, mod=D.DR_FC_MOD_REL), 'set_desired_force')
        t0 = time.monotonic()
        hist = []
        while True:
            now, z, f = time.monotonic(), st.z(), st.force()
            hist.append((now, z))
            peak = max(peak, *(abs(v) for v in f[:3]))
            dfz = abs(f[2] - f0[2])                                        # sign as calibrate touch_down (abs)
            state = insert_state(hist, dfz, z_seat, ps, now, old)
            rows.append((now - t0, z, z - z_seat, f[0], f[1], f[2], dfz, state))
            if max(abs(v) for v in f[:3]) >= ps['force_limit_n']:
                return False, f'힘 한계 {ps["force_limit_n"]} N', z, peak
            if abs(f[0] - f0[0]) >= ps['lateral_limit_n'] or abs(f[1] - f0[1]) >= ps['lateral_limit_n']:
                return False, '옆 힘 (뚜껑 구멍과 xy 어긋남?)', z, peak
            if state == 'seated':
                return True, f'바닥에 닿음 (힘 +{dfz:.1f} N)', z, peak
            if state == 'blocked':
                return False, f"잡는 높이보다 {z - z_seat:.1f} mm 위에서 막힘 (뚜껑 가장자리에 걸림?)", z, peak
            if state == 'too_deep':
                return False, f"잡는 높이보다 {z_seat - z:.1f} mm 더 내려감 (펜이 그리퍼 안에서 밀림? 뚜껑 없음?)", z, peak
            if state == 'stalled':
                return False, f"{ps['stall_s']:g}초 동안 힘 없이 안 내려감", z, peak
            if now - t0 > ps['timeout_s']:
                return False, f"시간 초과 {ps['timeout_s']:g}초", z, peak
            time.sleep(ps['interval_s'])
    except BaseException:
        if force_on:
            D.release_force(time=ps['release_force_s'])
        raise
    finally:
        write_place_log(rows, z_seat, ps, old)


def write_place_log(rows, z_seat, ps, old, logdir=None):
    """Push samples → CSV (t_s, z, z − grip z, fx, fy, fz, fz rise, state). Shows whether the pen slid in the
    gripper: force up but z still going down. → path, or None when there are no samples."""
    if not rows:
        return None
    logdir = Path(logdir) if logdir else HERE.parent / 'logs'
    logdir.mkdir(parents=True, exist_ok=True)
    path = logdir / f"place_{time.strftime('%Y%m%d_%H%M%S')}{'_old' if old else ''}.csv"
    with open(path, 'w', encoding='utf-8') as fh:
        fh.write(f"# grip_z: {z_seat:.2f}\n# mode: {'old' if old else 'new'}\n"
                 f"# place_force_n: {ps['place_force_n']}\n# seat_force_n: {ps['seat_force_n']}\n"
                 f"# window_mm: {'±%g' % OLD_SEAT_WINDOW_MM if old else '-%g/+%g' % (ps['seat_below_mm'], ps['seat_above_mm'])}\n"
                 f"# stiffness: {ps['place_stiffness']}\n")
        fh.write('t_s,z,dz,fx,fy,fz,dfz,state\n')
        for r in rows:
            fh.write(f'{r[0]:.3f},{r[1]:.3f},{r[2]:+.3f},{r[3]:.2f},{r[4]:.2f},{r[5]:.2f},{r[6]:.2f},{r[7]}\n')
    print(f'  꽂기 기록 {path} ({len(rows)}개 샘플)')
    return path


def run(st, steps, g, ps, old=False, pen=None):
    """pen = {'pad': pad mm, 'range': (lo, hi)} → the pen state record follows what the gripper does (pick: 'held'
    right after the fingers close; place: 'empty' right after they open on a seated pen)."""
    x, y, z = g
    speeds = {'move_speed': ps['move_speed'], 'pick_speed': ps['pick_speed']}
    holding = pen is not None and not any(act == 'close' for act, _, _ in steps)   # place: 쥔 채 시작
    for act, arg, note in steps:
        print(f'- {note}')
        if act == 'home':
            st.home()
        elif act == 'open':
            st.gripper(close=False)
        elif act == 'close':
            st.gripper(close=True)
            if pen is not None:
                gap = st.gap(pen['pad'])
                if gap is not None and PST.from_gap(gap, pen['range']) != 'held':
                    PST.save('empty', 'pen_station pick', f'닫은 뒤 폭 {gap:.1f} mm: 빈손으로 닫힘')
                    raise SystemExit(f'집기 실패 (E2 펜 없음): 닫은 뒤 고무 사이 {gap:.1f} mm — 붓펜 범위 '
                                     f'{pen["range"][0]:g}~{pen["range"][1]:g} mm 밖. 거치대에 붓펜이 있는지 확인')
                PST.save('held', 'pen_station pick', '그리퍼 닫음' + ('' if gap is None else f' (폭 {gap:.1f} mm)'))
                holding = True
        elif act == 'move':
            xyz, sp = arg
            st.move(xyz, *speeds[sp])
        elif act == 'insert':
            place_insert(st, arg, ps, old, record=pen is not None)
            holding = False                               # 꽂고 엶 (실패면 위에서 SystemExit)
        if holding and act in ('move', 'home'):          # E6 (12/15): 쥔 채 움직인 뒤마다 붓펜이 그대로인지
            gap = st.gap(pen['pad'], timeout=1.0)
            if PST.dropped(gap, pen['range']):
                PST.save('empty', 'pen_station', f'붓펜 빠짐: {note} 뒤 폭 {gap:.1f} mm')
                raise SystemExit(f'붓펜이 빠짐 (E6): "{note}" 뒤 고무 사이 {gap:.1f} mm — 붓펜 범위 '
                                 f'{pen["range"][0]:g}~{pen["range"][1]:g} mm 밖. 여기서 멈춤 (거치대·책상 확인)')
        print(f'  지금 {st.where()}')


def place_insert(st, z_seat, ps, old=False, record=False):
    """insert (force still on) → (seated) open the gripper WHILE PRESSED, then release the force / (failed) keep
    holding, release the force slowly → back off 3 mm → release compliance.
    old=True (place --old, for before/after videos): the 12/13 code — ±2 mm rule, release the force at once
    (time 0) BEFORE opening the gripper, open with the default 0.5 s wait.
    Why open first (2026-12-14): during the push the commanded pose stays at the cap mouth (+18 mm) and the arm is
    held down by the force against the compliance spring (z 500 N/m × ~18 mm ≈ 9 N). Releasing the force springs
    the arm back up toward the commanded pose (block_sort note), and with the fingers still closed that pulled the
    pen out of the cap again (cap left open). With the fingers open the spring-back leaves the pen in the cap."""
    D = st.D
    ok, why, zr, peak, force_on = False, '중단', None, 0.0, False
    try:
        ok, why, zr, peak = insert(st, z_seat, ps, old)
        force_on = True
        if old:
            st._ok(D.release_force(time=0.0), 'release_force')         # old order: force off while still gripping
            force_on = False
        print(f'  {why}: 실제 z {zr:.2f} (잡는 높이 {z_seat:.2f}, 차이 {zr - z_seat:+.2f} mm), 최대 힘 {peak:.1f} N')
        if old:
            if ok:
                st.gripper(close=False)
                if record:
                    PST.save('empty', 'pen_station place', '꽂고 그리퍼 엶')
        else:
            if ok:
                st.gripper(close=False, wait_s=ps['place_open_wait_s'])      # still pressed: the pen stays seated
                if record:
                    PST.save('empty', 'pen_station place', '꽂고 그리퍼 엶')
                print(f"  누른 채 그리퍼 열고 {ps['place_open_wait_s']:g}초 대기 → 힘 해제")
            st._ok(D.release_force(time=ps['release_force_s']), 'release_force')   # time ≤ 1 s (installed wrapper)
            force_on = False
            D.wait(ps['release_force_s'])
        zu = st.z()
        print(f'  힘 해제 뒤 z {zu:.2f} (꽂힌 z에서 {zu - zr:+.2f} mm — 순응 스프링으로 튀어 오른 양)')
        D.movel(st.posx(0, 0, 3.0, 0, 0, 0), vel=30, acc=60, ref=D.DR_BASE, mod=D.DR_MV_MOD_REL)
    finally:
        if force_on:
            D.release_force(time=ps['release_force_s'])
        D.release_compliance_ctrl()
    if not ok:
        raise SystemExit(f'꽂기 실패({why}): 붓펜을 쥔 채 멈춤 → 펜 밀림·뚜껑 위치 확인')


def move_up(cfg, ps, mm):
    """Straight up from the current pose (relative movel, BASE +Z), orientation unchanged."""
    if not 0 < mm <= 300:
        raise SystemExit('--mm 는 0~300')
    st = Station(cfg, cfg['robot']['tcp'], ps['home_speed'])
    try:
        print(f'지금 {st.where()} → 위로 {mm:g} mm')
        v, acc = ps['pick_speed']
        st._ok(st.D.movel(st.posx(0, 0, mm, 0, 0, 0), vel=v, acc=acc, ref=st.D.DR_BASE, mod=st.D.DR_MV_MOD_REL),
               f'movel(+{mm:g} mm)')
        print(f'완료: 지금 {st.where()}')
    finally:
        st.close()


def go_home(cfg, ps, lift_mm=None, plan_only=False):
    """Joint move to robot.yaml home_posj (movej, pen_station.home_speed). With lift_mm, first straight up that
    much (relative movel, BASE +Z) so the joint path does not start next to the paper or the holder.
    The gripper is not touched: a held pen stays held."""
    if lift_mm is not None and not 0 < lift_mm <= 300:
        raise SystemExit('--mm 는 0~300')
    v, acc = ps['home_speed']
    steps = ([f'위로 {lift_mm:g} mm (movel)'] if lift_mm else []) + \
            [f"홈 {cfg['robot']['home_posj']} (movej {v:g}°/s, 그리퍼는 그대로)"]
    if plan_only:
        for s in steps:
            print(f'- {s}')
        return
    st = Station(cfg, cfg['robot']['tcp'], ps['home_speed'])
    try:
        print(f'지금 {st.where()}')
        if lift_mm:
            print(f'- {steps[0]}')
            pv, pa = ps['pick_speed']
            st._ok(st.D.movel(st.posx(0, 0, lift_mm, 0, 0, 0), vel=pv, acc=pa, ref=st.D.DR_BASE,
                              mod=st.D.DR_MV_MOD_REL), f'movel(+{lift_mm:g} mm)')
        print(f'- {steps[-1]}')
        st.home()
        print(f'완료: 지금 {st.where()}')
    finally:
        st.close()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('step', choices=['pick', 'place', 'up', 'home', 'state'])
    ap.add_argument('value', nargs='?', choices=list(PST.STATES),
                    help='state 뒤에: held(붓펜을 쥐고 있음) / empty(안 쥐고 있음) / unknown — 사람이 보고 정함. 빼면 지금 기록만 보여 줌')
    ap.add_argument('--mm', type=float, default=None,
                    help='up: 위로 올릴 거리 [mm] (기본 100) / home: 홈 가기 전에 먼저 위로 올릴 거리 (기본 안 올림)')
    ap.add_argument('--plan', action='store_true', help='로봇을 움직이지 않고 순서·좌표만 출력')
    ap.add_argument('--old', action='store_true',
                    help='place: 12/13 이전 방식으로 꽂기 (전/후 비교 영상용) — 판정 ±2 mm(깊음 먼저 검사), '
                         '힘을 먼저 풀고 그리퍼 열기. 붓펜이 들려 뚜껑에서 빠질 수 있음')
    ap.add_argument('--vertical', action='store_true',
                    help='예전 수직 잡기 (자세 robot.orientation, 잡는 z = poses.pen_holder). 기본은 기울여 깊게 잡기 '
                         '(robot.yaml tilt_grip, 2026-12-15부터)')
    ap.add_argument('--tilt', type=float, default=None,
                    help='그리퍼 기울기 [deg, 0~45] (기본 robot.yaml tilt_grip.tilt_deg = 30): 자세 A 90, B 180 − tilt, C 90')
    ap.add_argument('--grip-z', type=float, default=None,
                    help='기울여 잡는 손끝(TCP) z [mm] (기본 robot.yaml tilt_grip.grip_z_mm = 105.87)')
    a = ap.parse_args()
    if a.step == 'state':                         # 붓펜 상태 보기·정하기 (로봇 안 움직임, 12/15 예외 처리)
        if a.value:
            d = PST.save(a.value, 'state 명령(사람)', '사람이 보고 정함')
            print(f"붓펜 상태를 '{a.value}'({PST.LABEL[a.value]})로 기록 ({d['time']}, {PST.STATE_FILE})")
        else:
            d = PST.load()
            print(f"붓펜 상태: {d['state']} ({PST.LABEL[d['state']]}) — {d.get('time') or '-'} {d.get('by') or ''} "
                  f"{d.get('note') or ''}".rstrip())
        return
    if a.value:
        raise SystemExit('held/empty/unknown 값은 state 명령에만 씁니다')
    if a.old and a.step != 'place':
        raise SystemExit('--old 는 place에만 씁니다')
    cfg = yaml.safe_load((CONFIG / 'robot.yaml').read_text())
    ps = cfg['pen_station']
    if a.step == 'up':
        return move_up(cfg, ps, 100.0 if a.mm is None else a.mm)
    if a.step == 'home':
        return go_home(cfg, ps, a.mm, a.plan)
    ws = W.load(CONFIG / 'workspace.json')
    tcp = cfg['robot']['tcp']
    hp = holder_pose(ws)
    g, taught_tcp = grip_xyz(ws), hp.get('tcp_at_measure')
    check_tcp(taught_tcp, tcp)
    try:
        gp = W.grip(cfg, a.vertical, a.tilt, a.grip_z)
    except ValueError as e:
        raise SystemExit(str(e))
    if gp['mode'] == 'tilt':
        # 기울여 깊게 잡기 (12/14 사례 ④, 2026-12-15 기본): x y는 가르친 값, z는 grip_z, 쥔 동안 이 자세 유지.
        # 붓펜은 거치대에서 수직이라 이 자세로 잡으면 쥔 동안 계속 수직 → 위아래 이동은 BASE z 그대로.
        try:
            L, _ = W.grip_length(ws, gp)
        except ValueError as e:
            raise SystemExit(f'--grip-z {gp["grip_z"]}: {e}')
        cfg['robot']['orientation'] = gp['ori']
        print(f"기울여 잡기: 기울기 {gp['tilt']:g}° (A B C = {gp['ori']}), 잡는 손끝 z {gp['grip_z']:.2f} "
              f"(수직이면 {g[2]:.2f}), 손끝 아래 붓펜 약 {L:.1f} mm — 예전 수직 잡기는 --vertical")
        g = [g[0], g[1], gp['grip_z']]
    steps = plan(a.step, g, ps, a.old)
    print(f"{a.step}{' (--old: 12/13 이전 방식)' if a.old else ''}: BASE 좌표, TCP {tcp}, "
          f"잡는 자세 ({g[0]:.1f}, {g[1]:.1f}, {g[2]:.1f}), 자세 A B C = {cfg['robot']['orientation']}")
    gcfg = cfg.get('gripper') or {}
    pen = {'pad': float(gcfg.get('pad_mm', 0.0)), 'range': tuple(gcfg.get('pen_gap_mm', (5.0, 30.0)))}
    if a.plan:
        state, src = PST.decide(None, pen['range'], PST.load())
        err = PST.check(a.step, state, src)
        print(f"붓펜 상태: {state} ({PST.LABEL[state]}, {src})" + (f'\n※ 실제로 하면 거부됨: {err}' if err else ''))
        for act, arg, note in steps:
            where = f" → ({arg[0][0]:.1f}, {arg[0][1]:.1f}, {arg[0][2]:.1f})" if act == 'move' else ''
            print(f'- {note}{where}')
        return
    st = Station(cfg, tcp, ps['home_speed'])
    try:
        state, src = PST.decide(st.gap(pen['pad']), pen['range'], PST.load())   # 12/15 예외 처리
        err = PST.check(a.step, state, src)
        if err:
            raise SystemExit(err)
        print(f"붓펜 상태: {state} ({PST.LABEL[state]}, {src})")
        print(f'지금 {st.where()}')
        run(st, steps, g, ps, a.old, pen=pen)
        print('완료')
    finally:
        st.close()                                       # no auto-home: after a failure, look first


if __name__ == '__main__':
    main()
