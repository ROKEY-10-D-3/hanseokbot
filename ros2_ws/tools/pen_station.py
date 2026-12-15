"""Pick the brush pen out of its holder (cap stays in the holder) / put it back.

기본은 기울여 깊게 잡기 (2026-12-15, robot.yaml tilt_grip: 자세 A 90, B 180 − 30, C 90, 잡는 손끝 z 105.87).
--vertical = 예전 수직 잡기 (poses.pen_holder 그대로). 쥐는 방식은 write_text·calibrate pen·zero와 같아야 함.

  python3 ros2_ws/tools/pen_station.py pick --plan    # print the moves only, robot does not move
  python3 ros2_ws/tools/pen_station.py pick           # home → above holder → straight down → grip → pull up (uncap) → home
  python3 ros2_ws/tools/pen_station.py up --mm 100    # from where it is now, straight up 100 mm (movel, BASE +Z)
  python3 ros2_ws/tools/pen_station.py home           # movej home (tilted grip: robot.yaml home_pen_posj) (gripper unchanged)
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


TURN_VEL, TURN_ACC = [30.0, 30.0], [60.0, 60.0]    # 돌려 꽂기 제자리 회전 movel [mm/s, deg/s] / [mm/s², deg/s²]


def flip_ori(ori, deg=180.0):
    """Gripper orientation turned deg about the vertical axis through the TCP (ZYZ: A + deg, wrapped to (−180, 180]).
    The pen is held vertically through the TCP, so the pen tip stays where it is and only the brush turns."""
    a = (ori[0] + deg + 180.0) % 360.0 - 180.0
    return [180.0 if a == -180.0 else a] + [float(v) for v in ori[1:]]


def plan(step, g, ps, old=False, flip=None):
    """→ list of (action, arg, note). action: home | open | close | move (arg = (x, y, z), speed name)
    | insert (arg = target z) | turn (arg = (x, y, z), orientation: movel in place, the new orientation is kept).
    Pure: used for --plan and tests. old: place --old (only the insert note differs).
    flip (place only) = the grip orientation [A, B, C]: at the waiting height turn the gripper 180° about the pen in two
    90° steps, then place → the pen sits in the holder turned 180° (돌려 꽂기, 12/15)."""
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
        turn = []
        if flip is not None:
            mid, end = flip_ori(flip, -90.0), flip_ori(flip, -180.0)
            turn = [('turn', (up(ps['approach_mm']), mid), f'돌려 꽂기: 붓펜 축 둘레로 90° (A B C = {mid})'),
                    ('turn', (up(ps['approach_mm']), end), f'돌려 꽂기: 180° (A B C = {end}) — 이 자세로 꽂음')]
        return [('home', None, '홈 (movej)'),
                ('move', (up(ps['approach_mm']), 'move_speed'), f"거치대 위 {ps['approach_mm']:g} mm (movel)")] + turn + [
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
        self._rcfg, self.home_ori, self._home_cache = rc, list(self.ori), {}   # 붓펜 쥔 홈 (home_joints)
        self._gcfg = cfg.get('gripper')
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

    @classmethod
    def from_robot(cls, robot, cfg, home_speed):
        """이미 연결한 dsr_robot.Robot(같은 DSR 노드·TCP)으로 Station을 만든다 (hanseokbot_node, robot_io.py).
        DSR 노드가 둘이 되면 충돌하므로 따로 연결하지 않는다 (FSM_DESIGN 6절)."""
        st = cls.__new__(cls)
        rc = cfg['robot']
        st.node, st.D, st.posx, st.posj = robot.node, robot.D, robot._posx, robot._posj
        st.ori, st.home_j, st.home_v = rc['orientation'], rc['home_posj'], home_speed
        st._rcfg, st.home_ori, st._home_cache = rc, list(rc['orientation']), {}
        st._gcfg = cfg.get('gripper')
        st._borrowed = True
        return st

    @staticmethod
    def _ok(ret, what):
        if ret != 0:
            raise SystemExit(f'{what} 실패 (ret={ret}) — 충돌·보호정지·알람 여부를 펜던트에서 확인')

    def where(self):
        p, _ = self.D.get_current_posx(ref=self.D.DR_BASE)
        return [round(v, 1) for v in p[:3]] if p is not None else None

    def home_joints(self, held):
        """붓펜을 쥐었으면 잡는 자세 그대로의 홈(robot.home_pen_posj, workspace_lib.home_joints — 돌려 꽂기로 바뀐
        자세가 아니라 처음 잡는 자세 기준), 안 쥐었으면 robot.home_posj (12/15 사용자 결정)."""
        if not held:
            return [float(v) for v in self.home_j]
        from dsr_robot import fkin_list
        q, note = W.home_joints(self._rcfg, self.home_ori, lambda j: fkin_list(self.D, self.posj, j), self._home_cache)
        if note:
            print(note)
        return q

    def held(self):
        """붓펜을 쥐었는지: 그리퍼 폭(robot.yaml gripper.pen_gap_mm), 못 읽으면 기록 파일(pen_state.json)."""
        g = (self._gcfg or {})
        gap = self.gap(float(g.get('pad_mm', 5.0)), timeout=1.0)
        state, _ = PST.decide(gap, tuple(g.get('pen_gap_mm', (6.5, 13.0))), PST.load())
        return state == 'held'

    def home(self, held=None):
        """held: True/False를 아는 호출(run)은 넘기고, None이면 그리퍼 폭으로 판단 (home_pen_posj가 꺼져 있으면 안 읽음)."""
        v, a = self.home_v
        if held is None:
            held = self._rcfg.get('home_pen_posj') is not None and W.tilted(self.home_ori) and self.held()
        self._ok(self.D.movej(self.posj(*self.home_joints(held)), vel=v, acc=a), 'movej(home)')

    def move(self, xyz, vel, acc):
        self._ok(self.D.movel(self.posx(*xyz, *self.ori), vel=vel, acc=acc, ref=self.D.DR_BASE), f'movel{tuple(xyz)}')

    def z(self):
        return self.pos()[2]

    def pos(self):
        """Measured TCP (x, y, z) [mm, BASE]."""
        p, _ = self.D.get_current_posx(ref=self.D.DR_BASE)
        if p is None:
            raise SystemExit('get_current_posx 실패')
        return float(p[0]), float(p[1]), float(p[2])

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
        if getattr(self, '_borrowed', False):           # from_robot: 연결은 Robot이 닫는다
            return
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
    st.place_state = None
    try:
        D.wait(0.3)
        f0 = st.force()
        force_on = True
        st._ok(D.set_desired_force(fd=[0, 0, -ps['place_force_n'], 0, 0, 0], dir=[0, 0, 1, 0, 0, 0],
                                   time=0.2, mod=D.DR_FC_MOD_REL), 'set_desired_force')
        t0 = time.monotonic()
        hist = []
        while True:
            now, (xm, ym, z), f = time.monotonic(), st.pos(), st.force()
            hist.append((now, z))
            peak = max(peak, *(abs(v) for v in f[:3]))
            dfz = abs(f[2] - f0[2])                                        # sign as calibrate touch_down (abs)
            state = insert_state(hist, dfz, z_seat, ps, now, old)
            rows.append((now - t0, z, z - z_seat, f[0], f[1], f[2], dfz, state, xm, ym))
            st.place_state = state                       # 복구(B)가 이어서 할지 정할 때 씀 (12/15)
            if max(abs(v) for v in f[:3]) >= ps['force_limit_n']:
                st.place_state = 'force'
                return False, f'힘 한계 {ps["force_limit_n"]} N', z, peak
            if abs(f[0] - f0[0]) >= ps['lateral_limit_n'] or abs(f[1] - f0[1]) >= ps['lateral_limit_n']:
                st.place_state = 'lateral'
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
                st.place_state = 'timeout'
                return False, f"시간 초과 {ps['timeout_s']:g}초", z, peak
            time.sleep(ps['interval_s'])
    except BaseException:
        if force_on:
            D.release_force(time=ps['release_force_s'])
        raise
    finally:
        st.place_rows = rows                              # --trial: 특징 계산용 (12/15)
        st.place_log = write_place_log(rows, z_seat, ps, old, meta=getattr(st, 'trial_meta', None))


def write_place_log(rows, z_seat, ps, old, logdir=None, meta=None):
    """Push samples → CSV (t_s, z, z − grip z, fx, fy, fz, fz rise, state, x, y). Shows whether the pen slid in the
    gripper: force up but z still going down. x y (12/15): measured TCP, to see the compliance letting the pen slide
    sideways off the cap. meta: extra '# key: value' lines (--trial: offset, flip). → path, or None (no samples)."""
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
        for k, v in (meta or {}).items():
            fh.write(f'# {k}: {v}\n')
        fh.write('t_s,z,dz,fx,fy,fz,dfz,state,x,y\n')
        for r in rows:
            xy = f',{r[8]:.3f},{r[9]:.3f}' if len(r) >= 10 else ',,'
            fh.write(f'{r[0]:.3f},{r[1]:.3f},{r[2]:+.3f},{r[3]:.2f},{r[4]:.2f},{r[5]:.2f},{r[6]:.2f},{r[7]}{xy}\n')
    print(f'  꽂기 기록 {path} ({len(rows)}개 샘플)')
    return path


# ---------- 꽂기 실패 패턴 모으기 (place --trial, 2026-12-15) ----------
# 일부러 비켜 꽂아(--offset) 결과를 사람이 표시하고, 시험마다 특징 한 줄을 logs/place_trials.csv에 모은다.
# 패턴이 나오면 감지·복구(들어 올려 나선형으로 다시 넣기)에 쓸 예정.
TRIAL_LABELS = {'1': ('ok', '제대로 들어감'), '2': ('rim', '뚜껑 가장자리·거치대 윗면에 걸림'),
                '3': ('slide', '비켜 미끄러짐 (옆으로 밀려 들어가거나 빠짐)'), '4': ('wrong', '다른 곳(다른 구멍)에 꽂힘'),
                '5': ('other', '기타 (메모에 적기)')}
TRIAL_COLS = ('time', 'log', 'offset_x', 'offset_y', 'flip', 'force_n', 'auto', 'reason', 'label', 'note',
              'travel_mm', 'stop_dz', 'max_dfz', 'peak_n', 'dfx_max', 'dfy_max', 'dxy_max_mm', 'dur_s', 'n')


def place_features(rows):
    """Push samples → features of one try: how far it went down (travel), where it stopped (dz from the grip z),
    largest fz rise, largest side-force change, how far the TCP slid sideways (compliance), duration."""
    if not rows:
        return {}
    r0 = rows[0]
    has_xy = len(r0) >= 10
    f = {'travel_mm': r0[1] - min(r[1] for r in rows), 'stop_dz': rows[-1][2], 'max_dfz': max(r[6] for r in rows),
         'dfx_max': max(abs(r[3] - r0[3]) for r in rows), 'dfy_max': max(abs(r[4] - r0[4]) for r in rows),
         'dxy_max_mm': (max(((r[8] - r0[8]) ** 2 + (r[9] - r0[9]) ** 2) ** 0.5 for r in rows) if has_xy else float('nan')),
         'dur_s': rows[-1][0], 'n': len(rows)}
    return f


def ask_label(ask=input, default=None):
    """Person looks at the holder and says what happened → (label, note). default (series): Enter alone takes the
    automatic guess; 'q' → ('quit', '') to stop a series."""
    print('결과를 보고 고르세요: ' + ' / '.join(f'{k} {v[1]}' for k, v in TRIAL_LABELS.items())
          + ('' if default is None else f'  (Enter = 자동 판단 "{default}", q = 연속 시험 중단)'))
    while True:
        k = ask('번호: ').strip()
        if k in TRIAL_LABELS:
            break
        if default is not None and k == '':
            return default, ''
        if default is not None and k.lower() == 'q':
            return 'quit', ''
        print('1~5 중 하나')
    note = ask('메모 (없으면 Enter): ').strip()
    return TRIAL_LABELS[k][0], note


def save_trial(row, path=None):
    """Append one try to logs/place_trials.csv (header on first write). → path."""
    path = Path(path) if path else HERE.parent / 'logs' / 'place_trials.csv'
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.exists()
    fmt = lambda v: f'{v:.3f}' if isinstance(v, float) else str(v).replace(',', ' ')     # noqa: E731
    with open(path, 'a', encoding='utf-8') as fh:
        if new:
            fh.write(','.join(TRIAL_COLS) + '\n')
        fh.write(','.join(fmt(row.get(c, '')) for c in TRIAL_COLS) + '\n')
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
            st.home(held=holding)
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
        elif act == 'turn':                               # 돌려 꽂기: 제자리에서 자세만 바꾸고 그 자세를 유지
            xyz, ori = arg
            st.ori = list(ori)
            st.move(xyz, TURN_VEL, TURN_ACC)
        elif act == 'insert':
            place_insert(st, arg, ps, old, record=pen is not None)
            holding = False                               # 꽂고 엶 (실패면 위에서 SystemExit)
        if holding and act in ('move', 'home', 'turn'):          # E6 (12/15): 쥔 채 움직인 뒤마다 붓펜이 그대로인지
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
    st.place_result = (ok, why, peak)
    if not ok:
        raise SystemExit(f'꽂기 실패({why}): 붓펜을 쥔 채 멈춤 → 펜 밀림·뚜껑 위치 확인')


def join_negative(argv, opts):
    """argparse reads '--offset -1,0' as a new option (a value starting with '-' that is not a plain number) →
    turn it into '--offset=-1,0' (12/15: '--offset -0.5,0.5' failed with "expected one argument")."""
    out, i = [], 0
    while i < len(argv):
        if argv[i] in opts and i + 1 < len(argv) and argv[i + 1].startswith('-') and argv[i + 1][1:2].isdigit() or \
                argv[i] in opts and i + 1 < len(argv) and argv[i + 1].startswith('-.'):
            out.append(f'{argv[i]}={argv[i + 1]}')
            i += 2
            continue
        out.append(argv[i])
        i += 1
    return out


def auto_label(rows):
    """Guess from the push samples (12/15 trials: 'ok' went down ~18 mm, every failure stopped within ~4.5 mm)."""
    f = place_features(rows or [])
    return 'ok' if f.get('travel_mm', 0.0) > 15.0 else 'rim'


def record_trial(st, off, flip, ps, ask=input, series=False):
    """--trial: the person labels the try, its features go to logs/place_trials.csv. → label ('quit' = stop series)."""
    ok, why, peak = getattr(st, 'place_result', None) or (None, '중단', 0.0)
    label, note = ask_label(ask, auto_label(getattr(st, 'place_rows', None)) if series else None)
    if label == 'quit':
        return label
    fo = [float(v) for v in (ps.get('flip_offset_mm') or (0.0, 0.0))] if flip else [0.0, 0.0]
    row = {'time': time.strftime('%Y-%m-%d %H:%M:%S'), 'log': Path(getattr(st, 'place_log', '') or '').name,
           # 가르친 꽂는 위치 기준 전체 비킴 = 돌려 꽂기 보정 + --offset (12/15: 시험끼리 같은 기준으로 비교)
           'offset_x': off[0] + fo[0], 'offset_y': off[1] + fo[1], 'flip': bool(flip), 'force_n': float(ps['place_force_n']),
           'auto': 'seated' if ok else 'fail', 'reason': why, 'label': label, 'note': note, 'peak_n': float(peak),
           **place_features(getattr(st, 'place_rows', []))}
    path = save_trial(row)
    print(f"시험 기록: {path} (자동 판정 {row['auto']}, 사람 {label}, 내려간 거리 {row.get('travel_mm', 0):.1f} mm, "
          f"옆 힘 변화 x {row.get('dfx_max', 0):.1f} y {row.get('dfy_max', 0):.1f} N)")
    if ok and label != 'ok':
        print('  ※ 자동 판정은 성공인데 사람은 실패 → 이런 경우가 감지해야 할 패턴 (잘못 꽂힘)')
    return label


# ---------- B 꽂기 복구: 걸리면 스스로 찾아 들어가기 (place --recover, 2026-12-15) ----------
# 근거: 12/15 꽂기 시험 28회 (place_trials.csv, docs/2026-12-15/figures/2_place_flip_offset_map.png)
#   얹힘(멈춘 높이 +18.5) = 구멍에서 3 mm 넘게, 옆 힘은 어디서든 −x → 방향 정보 없음 → 넓은 나선
#   가장자리(+13.5~14.6) = 0.7~3 mm, 옆 힘이 구멍 쪽(1.5 mm 넘게 떨어지면 4~24°) → 힘 방향으로 한 걸음
#   옆 힘 크기는 거리와 관계없음(1.8 mm에서 0.09 N, 3.6 mm에서 0.86 N) → 걸음은 고정, 지나치면(방향 반대) 절반
#   5 N에서도 단계가 같음 → 찾는 동안은 5 N, 구멍에 들어갔는데 바닥까지 못 가면 원래 힘으로 끝까지
RECOVERABLE = ('blocked', 'stalled', 'timeout', 'lateral')      # 이 이유로 멈췄을 때만 복구 (too_deep·힘 한계는 멈춤)
RECOVER_COLS = ('time', 'round', 'try', 'mode', 'dx', 'dy', 'force_n', 'result', 'stage', 'stop_dz', 'travel_mm',
                'fx', 'fy', 'log', 'note')


def side_force(rows, tail_s=0.2):
    """Side force when the push stopped: mean (fx, fy) over the last tail_s minus the first sample [N, BASE]
    (same as the 12/15 analysis: at the rim it points toward the hole)."""
    if not rows:
        return 0.0, 0.0
    tail = [r for r in rows if r[0] >= rows[-1][0] - tail_s]
    return (sum(r[3] for r in tail) / len(tail) - rows[0][3], sum(r[4] for r in tail) / len(tail) - rows[0][4])


def recover_stage(rows, rc):
    """Where the failed push stopped (dz = stop height − grip z) → 'top' (on the cap top, ≥ top_dz_mm) /
    'rim' (caught at the mouth, ≥ rim_dz_mm) / 'in_hole' (went into the hole but did not reach the bottom)."""
    dz = rows[-1][2]
    if dz >= rc['top_dz_mm']:
        return 'top'
    return 'rim' if dz >= rc['rim_dz_mm'] else 'in_hole'


def spiral_points(pitch, rings=3):
    """Around an anchor: ring n (n = 1..rings) at radius n × pitch with 4n points, starting +x, counter-clockwise
    (seen from above, BASE). Ring 1 = +x, +y, −x, −y."""
    import math
    out = []
    for n in range(1, rings + 1):
        k = 4 * n
        for i in range(k):
            a = 2 * math.pi * i / k
            out.append((round(n * pitch * math.cos(a), 3), round(n * pitch * math.sin(a), 3)))
    return out


def next_try(tries, rc, avoid=()):
    """Next push position from what happened so far in this round. tries = [{'off': (dx, dy) from the start,
    'mode', 'stage', 'f': (fx, fy)}, ...] in order (the last one just failed); avoid = positions already pushed in
    earlier rounds (the spiral skips them). → (dx, dy, mode, note) or None (nowhere left within max_mm).
    mode: 'full' = same place, normal force (went into the hole, not to the bottom) / 'force' = one step along the
    side force / 'spiral' = next spiral point around the anchor."""
    import math
    last = tries[-1]
    lx, ly = last['off']
    if last['stage'] == 'in_hole':
        if last['mode'] == 'full':
            return None                                   # 원래 힘으로도 바닥 전에 멈춤 → 이 판은 끝 (홈 갔다가 다시)
        return lx, ly, 'full', '구멍에 들어갔는데 바닥까지 못 감 → 같은 자리에서 원래 힘으로'
    near = lambda p, q: math.hypot(p[0] - q[0], p[1] - q[1]) < 0.3                       # noqa: E731
    inside = lambda p: math.hypot(*p) <= rc['max_mm'] + 1e-9                             # noqa: E731
    usable = lambda t: t['stage'] == 'rim' and math.hypot(*t['f']) >= rc['force_min_n']  # noqa: E731
    fx, fy = last['f']
    fm = math.hypot(fx, fy)
    if usable(last):
        step, prev = rc['step_mm'], None
        for t in tries:                                   # 옆 힘 방향이 앞 시도와 반대 = 구멍을 지나침 → 걸음 절반
            if usable(t):
                if prev is not None and prev[0] * t['f'][0] + prev[1] * t['f'][1] < 0:
                    step = max(step / 2, rc['step_min_mm'])
                prev = t['f']
        p = (round(lx + fx / fm * step, 3), round(ly + fy / fm * step, 3))
        if inside(p) and not any(near(p, t['off']) for t in tries):
            return p[0], p[1], 'force', f'가장자리, 옆 힘 {fm:.2f} N 쪽으로 {step:g} mm'
    pitch = rc['spiral_top_mm'] if last['stage'] == 'top' else rc['spiral_rim_mm']
    k = len(tries) - 1                                    # 나선 중심 = 나선을 시작하기 직전 시도 자리
    while k > 0 and tries[k]['mode'] == 'spiral':
        k -= 1
    ax, ay = tries[k]['off']
    done = [t['off'] for t in tries] + list(avoid)
    for dx, dy in spiral_points(pitch):
        p = (round(ax + dx, 3), round(ay + dy, 3))
        if inside(p) and not any(near(p, q) for q in done):
            why = '얹힘 (방향 정보 없음)' if last['stage'] == 'top' else f'가장자리, 옆 힘 약함 {fm:.2f} N'
            return p[0], p[1], 'spiral', f'{why} → {pitch:g} mm 나선'
    return None


def save_recover(row, path=None):
    """One push of the recovery → logs/place_recover.csv (data to tune the steps later)."""
    path = Path(path) if path else HERE.parent / 'logs' / 'place_recover.csv'
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.exists()
    fmt = lambda v: f'{v:.3f}' if isinstance(v, float) else str(v).replace(',', ' ')     # noqa: E731
    with open(path, 'a', encoding='utf-8') as fh:
        if new:
            fh.write(','.join(RECOVER_COLS) + '\n')
        fh.write(','.join(fmt(row.get(c, '')) for c in RECOVER_COLS) + '\n')
    return path


def probe_ps(ps, force):
    """Pen-station settings with another push force; the bottom-force threshold keeps the same ratio (20 N : 12 N)."""
    q = dict(ps)
    q['seat_force_n'] = round(float(ps['seat_force_n']) * force / float(ps['place_force_n']), 1)
    q['place_force_n'] = float(force)
    return q


def recover_plan_text(ps, rc):
    return [f"꽂기 복구(B) 켜짐: 한 판에 {rc['tries']}번(첫 시도 포함), 못 넣으면 홈 갔다가 다시 → {rc['rounds']}판 다 실패면 "
            f"쥔 채 홈에서 멈추고 사람 확인",
            f"  걸리면 쥔 채 꽂기 시작 높이 + {rc['lift_mm']:g} mm로 올라가 옆으로 옮긴 뒤 {rc['probe_force_n']:g} N으로 다시",
            f"  얹힘(멈춘 높이 ≥ +{rc['top_dz_mm']:g}) → {rc['spiral_top_mm']:g} mm 나선 / 가장자리 + 옆 힘 ≥ "
            f"{rc['force_min_n']:g} N → 힘 방향 {rc['step_mm']:g} mm (뒤집히면 절반, 최소 {rc['step_min_mm']:g}) / "
            f"가장자리 + 옆 힘 약함 → {rc['spiral_rim_mm']:g} mm 나선",
            f"  구멍에 들어갔는데 바닥 전에 멈춤(< +{rc['rim_dz_mm']:g}) → 같은 자리에서 원래 힘 {ps['place_force_n']:g} N",
            f"  처음 위치에서 {rc['max_mm']:g} mm 밖으로는 안 감. 시도마다 logs/place_recover.csv에 한 줄"]


def place_with_recovery(st, g, ps, ori, flip, pen, rc):
    """place with B recovery. g = the planned grip point (teaching + flip offset + --offset). Round = home → above
    holder → (turn) → start height → push; on a recoverable failure: lift, move by next_try, push again at
    probe_force_n, up to rc['tries'] pushes. Round failed → up to the waiting height → home → next round from g
    again (the spiral skips points of earlier rounds). All rounds failed → SystemExit at home, pen still held.
    → (round, try, (dx, dy)) of the push that went in."""
    steps = plan('place', g, ps, flip=list(ori) if flip else None)
    i_ins = next(i for i, s in enumerate(steps) if s[0] == 'insert')
    pre, ins, post = steps[:i_ins], steps[i_ins], steps[i_ins + 1:]
    z_start, z_safe = g[2] + place_start(ps), g[2] + place_start(ps) + rc['lift_mm']
    probe = probe_ps(ps, rc['probe_force_n'])
    avoid = []
    for rnd in range(1, int(rc['rounds']) + 1):
        print(f"\n===== 꽂기 {rnd}/{rc['rounds']}판 =====")
        st.ori = list(ori)
        run(st, pre, g, ps, pen=pen)
        tries, off, mode, note, use = [], (0.0, 0.0), 'first', '처음 위치', ps
        for k in range(1, int(rc['tries']) + 1):
            xy = (g[0] + off[0], g[1] + off[1])
            if k > 1:
                print(f"- [{rnd}판 {k}번째] {note}: ({off[0]:+.2f}, {off[1]:+.2f}) mm, {use['place_force_n']:g} N")
                cx, cy, _ = st.pos()
                run(st, [('move', ((cx, cy, z_safe), 'pick_speed'), f"쥔 채 위로 (꽂기 시작 높이 + {rc['lift_mm']:g} mm)"),
                         ('move', ((xy[0], xy[1], z_safe), 'pick_speed'), '옆으로 옮김'),
                         ('move', ((xy[0], xy[1], z_start), 'pick_speed'), '꽂기 시작 높이로')], g, ps, pen=pen)
            st.place_rows, st.place_result, st.place_state = None, None, None
            ok, err = True, None
            try:
                run(st, [ins], (xy[0], xy[1], g[2]), use, pen=pen)
            except SystemExit as e:
                ok, err = False, e
            rows = getattr(st, 'place_rows', None) or []
            f = place_features(rows)
            row = {'time': time.strftime('%Y-%m-%d %H:%M:%S'), 'round': rnd, 'try': k, 'mode': mode,
                   'dx': float(off[0]), 'dy': float(off[1]), 'force_n': float(use['place_force_n']),
                   'log': Path(getattr(st, 'place_log', '') or '').name, 'note': note,
                   'stop_dz': f.get('stop_dz', float('nan')), 'travel_mm': f.get('travel_mm', float('nan'))}
            if ok:
                save_recover({**row, 'result': 'seated'})
                print(f'  들어감: {rnd}판 {k}번째, 처음 위치에서 ({off[0]:+.2f}, {off[1]:+.2f}) mm')
                run(st, post, g, ps)                      # 대기 높이 → 홈 (빈손)
                return rnd, k, off
            state = getattr(st, 'place_state', None)
            if not rows or state not in RECOVERABLE:
                save_recover({**row, 'result': state or 'error'})
                raise err                                 # 꽂기 전 멈춤·too_deep·힘 한계: 복구 안 함
            print(err)
            stage, sf = recover_stage(rows, rc), side_force(rows)
            save_recover({**row, 'result': state, 'stage': stage, 'fx': float(sf[0]), 'fy': float(sf[1])})
            print(f"  단계 {stage} (멈춘 높이 +{rows[-1][2]:.1f} mm), 옆 힘 ({sf[0]:+.2f}, {sf[1]:+.2f}) N")
            tries.append({'off': off, 'mode': mode, 'stage': stage, 'f': sf})
            nxt = next_try(tries, rc, avoid) if k < int(rc['tries']) else None
            if nxt is None:
                break
            off, mode, note = (nxt[0], nxt[1]), nxt[2], nxt[3]
            use = ps if mode == 'full' else probe
        avoid += [t['off'] for t in tries]
        cx, cy, _ = st.pos()
        print(f"{rnd}판 실패 → 쥔 채 대기 높이로 올라가 홈")
        run(st, [('move', ((cx, cy, g[2] + ps['approach_mm']), 'pick_speed'), '쥔 채 대기 높이로'),
                 ('home', None, '홈 (movej)')], g, ps, pen=pen)
    raise SystemExit(f"꽂기 복구 실패: {rc['rounds']}판 × {rc['tries']}번 모두 못 넣음 → 붓펜을 쥔 채 홈에서 멈춤. "
                     f"거치대·붓펜 위치를 보고 다시 place 하거나, 손으로 꽂은 뒤 pen_station.py state empty "
                     f"(기록 logs/place_recover.csv)")


# ---------- 연속 시험 (series, 12/15) ----------
# (dx, dy) = --offset과 같음 (돌려 꽂기면 robot.yaml flip_offset_mm 중심 기준), force [N], flip
SERIES = {
    'range': [(0, 0, 10, True), (0, 0, 10, True), (1, 0, 10, True), (-1, 0, 10, True), (0, 1, 10, True),
              (0, -1, 10, True)],                                     # 들어가는 범위: 중심 반복 + 1 mm
    'side': [(-2.5, 0, 10, True), (-2.5, 0, 10, True), (2.5, 0, 10, True), (2.5, 0, 10, True),
             (0, 2.5, 10, True), (0, 2.5, 10, True)],                 # 다른 방향에서 걸렸을 때 옆 힘 방향
    'low': [(0.5, -4, 5, True), (0, -2.5, 5, True)],                  # 약한 힘 5 N: 얹힘·가장자리 단계가 갈리는지
    'normal': [(2, 0, 10, False), (-2, 0, 10, False), (0, 2, 10, False), (0, -2, 10, False)],   # 평소 자세 범위
}


def series_items(names):
    items = []
    for n in [x.strip() for x in names.split(',') if x.strip()]:
        if n not in SERIES:
            raise SystemExit(f"--series {n}: {', '.join(SERIES)} 중에서 (쉼표로 여러 개)")
        items += [(n, *it) for it in SERIES[n]]
    return items


def run_series(st, items, g0, ps0, ori, pen, ask=input):
    """One connection for many tries: before each try pick the pen if it is not held (a try that went in leaves
    it in the cap), then place --trial at the try's offset/force/flip, label it, go on. 'q' at the label stops.
    Ends at home (holding the pen if the last try failed)."""
    done = 0
    for i, (name, dx, dy, force, flip) in enumerate(items, 1):
        print(f"\n========== 시험 {i}/{len(items)} [{name}] offset ({dx:+g}, {dy:+g}) mm, {force:g} N, "
              f"{'돌려 꽂기' if flip else '그냥 꽂기'} ==========")
        state, src = PST.decide(st.gap(pen['pad']), pen['range'], PST.load())
        if state == 'unknown':
            raise SystemExit(f'붓펜 상태를 모름 ({src}) — 연속 시험 중단 (pen_station.py state held|empty)')
        st.ori = list(ori)
        if state == 'empty':
            print('붓펜이 뚜껑에 있음 → 다시 집기')
            run(st, plan('pick', g0, ps0), g0, ps0, pen=pen)
        ps = dict(ps0)
        ps['place_force_n'] = float(force)
        ps['seat_force_n'] = round(float(ps0['seat_force_n']) * force / float(ps0['place_force_n']), 1)
        fo = [float(v) for v in (ps.get('flip_offset_mm') or (0.0, 0.0))] if flip else [0.0, 0.0]
        g = [g0[0] + fo[0] + dx, g0[1] + fo[1] + dy, g0[2]]
        st.ori = list(ori)
        st.place_rows, st.place_result = None, None
        st.trial_meta = {'offset_mm': f'{dx:g},{dy:g}', 'flip': flip, 'trial': True, 'series': name,
                         'flip_offset_mm': fo if flip else None}
        try:
            run(st, plan('place', g, ps, flip=list(ori) if flip else None), g, ps, pen=pen)
        except SystemExit as e:
            if not st.place_rows:
                raise                                   # 꽂기 전에 멈춤 (이동 실패 등): 연속 시험 중단
            print(e)
            print(f"쥔 채 대기 높이로 올라감 (거치대 위 {ps['approach_mm']:g} mm)")
            st.move([g[0], g[1], g[2] + ps['approach_mm']], *ps['pick_speed'])
        ok = bool(st.place_result and st.place_result[0])
        if ok and flip:
            PST.flip_side('pen_station series')
        done += 1
        if record_trial(st, (dx, dy), flip, ps, ask, series=True) == 'quit':
            print('연속 시험 중단 (q)')
            break
    st.ori = list(ori)
    print('\n홈으로')
    st.home()
    return done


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
            [f"홈 (movej {v:g}°/s, 그리퍼는 그대로; 기울여 잡기면 붓펜 쥔 홈 robot.home_pen_posj "
             f"{cfg['robot'].get('home_pen_posj')}, 아니면 {cfg['robot']['home_posj']})"]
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
    ap.add_argument('step', choices=['pick', 'place', 'up', 'home', 'state', 'series'])
    ap.add_argument('value', nargs='?', choices=list(PST.STATES),
                    help='state 뒤에: held(붓펜을 쥐고 있음) / empty(안 쥐고 있음) / unknown — 사람이 보고 정함. 빼면 지금 기록만 보여 줌')
    ap.add_argument('--mm', type=float, default=None,
                    help='up: 위로 올릴 거리 [mm] (기본 100) / home: 홈 가기 전에 먼저 위로 올릴 거리 (기본 안 올림)')
    ap.add_argument('--plan', action='store_true', help='로봇을 움직이지 않고 순서·좌표만 출력')
    ap.add_argument('--old', action='store_true',
                    help='place: 12/13 이전 방식으로 꽂기 (전/후 비교 영상용) — 판정 ±2 mm(깊음 먼저 검사), '
                         '힘을 먼저 풀고 그리퍼 열기. 붓펜이 들려 뚜껑에서 빠질 수 있음')
    ap.add_argument('--flip', dest='flip', action='store_true', default=None,
                    help='place: 그리퍼를 붓펜 축 둘레로 180° 돌려 꽂기 → 다음 pick부터 붓의 반대쪽으로 씀 (붓 휨 고르게, 12/15). '
                         '기본 robot.yaml pen_station.flip_on_place')
    ap.add_argument('--no-flip', dest='flip', action='store_false', help='place: 돌리지 않고 꽂기')
    ap.add_argument('--offset', default=None, metavar='DX,DY',
                    help='place: 꽂는 위치를 BASE x y로 일부러 비킴 [mm, 각각 ±5 이내] — 실패 패턴 모으기 (12/15)')
    ap.add_argument('--force', type=float, default=None, metavar='N',
                    help='place: 미는 힘 [N, 5~20] (기본 robot.yaml pen_station.place_force_n = 20). '
                         '일부러 걸리게 하는 시험은 8~10으로 낮춰 붓 끝 보호')
    ap.add_argument('--series', default='range,side,low', metavar='NAMES',
                    help='series: 이어서 할 시험 묶음 (쉼표로): range(들어가는 범위 6) side(옆 방향 6) low(5 N 2) '
                         'normal(평소 자세 4). 기본 range,side,low = 14번. 들어가면 다시 집고, 걸리면 들어 올려 다음으로')
    ap.add_argument('--recover', dest='recover', action='store_true', default=None,
                    help='place: 걸리면 스스로 찾아 들어가기(B, 12/15) — 한 판 4번, 못 넣으면 홈 갔다가 한 판 더, '
                         '그래도 못 넣으면 쥔 채 홈에서 멈춤. 기본 robot.yaml pen_station.recover.enabled')
    ap.add_argument('--no-recover', dest='recover', action='store_false', help='place: 복구 없이 (걸리면 바로 멈춤)')
    ap.add_argument('--trial', action='store_true',
                    help='place 시험 모드: 끝나면 결과를 물어보고(1 들어감 2 가장자리 걸림 3 비켜 미끄러짐 4 다른 곳 5 기타) '
                         'logs/place_trials.csv에 한 줄. 실패하면 쥔 채 대기 높이로 곧장 올라가 다음 시험을 바로 할 수 있게')
    ap.add_argument('--vertical', action='store_true',
                    help='예전 수직 잡기 (자세 robot.orientation, 잡는 z = poses.pen_holder). 기본은 기울여 깊게 잡기 '
                         '(robot.yaml tilt_grip, 2026-12-15부터)')
    ap.add_argument('--tilt', type=float, default=None,
                    help='그리퍼 기울기 [deg, 0~45] (기본 robot.yaml tilt_grip.tilt_deg = 30): 자세 A 90, B 180 − tilt, C 90')
    ap.add_argument('--grip-z', type=float, default=None,
                    help='기울여 잡는 손끝(TCP) z [mm] (기본 robot.yaml tilt_grip.grip_z_mm = 105.87)')
    a = ap.parse_args(join_negative(sys.argv[1:], ('--offset',)))
    if a.step == 'state':                         # 붓펜 상태 보기·정하기 (로봇 안 움직임, 12/15 예외 처리)
        if a.value:
            d = PST.save(a.value, 'state 명령(사람)', '사람이 보고 정함')
            print(f"붓펜 상태를 '{a.value}'({PST.LABEL[a.value]})로 기록 ({d['time']}, {PST.STATE_FILE})")
        else:
            d = PST.load()
            print(f"붓펜 상태: {d['state']} ({PST.LABEL[d['state']]}) — {d.get('time') or '-'} {d.get('by') or ''} "
                  f"{d.get('note') or ''}".rstrip())
        sd = PST.load_side()
        print(f"붓 방향: {PST.SIDE_LABEL[sd['side']]} (돌려 꽂은 횟수 {sd['flips']}" + (f", {sd['time']}" if sd.get('time') else '') + ')')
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
        try:                                      # 기울여 잡기면 붓펜 쥔 홈 (robot.home_pen_posj, 12/15)
            cfg['robot']['orientation'] = W.grip(cfg, a.vertical, a.tilt, a.grip_z)['ori']
        except ValueError as e:
            raise SystemExit(str(e))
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
    gcfg = cfg.get('gripper') or {}
    pen = {'pad': float(gcfg.get('pad_mm', 0.0)), 'range': tuple(gcfg.get('pen_gap_mm', (5.0, 30.0)))}
    if a.step == 'series':                        # 꽂기 실패 패턴 연속 시험 (12/15)
        items = series_items(a.series)
        ori = list(cfg['robot']['orientation'])
        fo = ps.get('flip_offset_mm') or (0.0, 0.0)
        print(f"연속 시험 {len(items)}번 ({a.series}), 돌려 꽂기 중심 = 가르친 위치 + flip_offset_mm {list(fo)}, "
              f"자세 {ori}")
        for i, (n, dx, dy, f, fl) in enumerate(items, 1):
            cx, cy = (g[0] + fo[0], g[1] + fo[1]) if fl else (g[0], g[1])
            print(f"  {i:2d}. [{n}] offset ({dx:+g}, {dy:+g}) → ({cx + dx:.1f}, {cy + dy:.1f}), {f:g} N, "
                  f"{'돌려 꽂기' if fl else '그냥 꽂기'}")
        if a.plan:
            return
        st = Station(cfg, tcp, ps['home_speed'])
        try:
            n = run_series(st, items, g, ps, ori, pen)
            print(f'연속 시험 {n}번 끝 → 요약: python3 ros2_ws/tools/place_trials.py')
        finally:
            st.close()
        return
    off = (0.0, 0.0)
    if a.offset is not None or a.force is not None or a.trial:
        if a.step != 'place':
            raise SystemExit('--offset·--force·--trial은 place에만 씁니다')
    if a.offset is not None:
        try:
            off = tuple(float(v) for v in a.offset.split(','))
            assert len(off) == 2
        except (ValueError, AssertionError):
            raise SystemExit(f'--offset은 DX,DY (mm): {a.offset}')
        if max(abs(v) for v in off) > 5.0:
            raise SystemExit('--offset은 x·y 각각 ±5 mm 이내')
        g = [g[0] + off[0], g[1] + off[1], g[2]]
        print(f'꽂는 위치를 일부러 비킴: x {off[0]:+g}, y {off[1]:+g} mm → ({g[0]:.1f}, {g[1]:.1f})')
    if a.force is not None:
        if not 5.0 <= a.force <= 20.0:
            raise SystemExit('--force는 5~20 N')
        base_f, base_seat = float(ps['place_force_n']), float(ps['seat_force_n'])
        ps['place_force_n'] = a.force
        ps['seat_force_n'] = round(base_seat * a.force / base_f, 1)    # 바닥 판정도 같은 비율 (20 N : 12 N)
        print(f"미는 힘 {a.force:g} N (기본 {base_f:g}), 바닥 판정 +{ps['seat_force_n']:g} N (기본 +{base_seat:g}, 같은 비율)")
    flip = None
    if a.step == 'place':
        if a.flip is None:
            a.flip = bool(ps.get('flip_on_place', False))
        if a.flip:
            flip = list(cfg['robot']['orientation'])
            fo = [float(v) for v in (ps.get('flip_offset_mm') or (0.0, 0.0))]
            if max(abs(v) for v in fo) > 8.0:
                raise SystemExit(f'robot.yaml pen_station.flip_offset_mm {fo}: x·y 각각 ±8 mm 이내여야 함')
            if any(fo):
                g = [g[0] + fo[0], g[1] + fo[1], g[2]]
                print(f'돌려 꽂기 보정 (robot.yaml flip_offset_mm): x {fo[0]:+g}, y {fo[1]:+g} mm → ({g[0]:.1f}, {g[1]:.1f})')
            sd = PST.load_side()
            print(f"돌려 꽂기: 지금 {PST.SIDE_LABEL[sd['side']]} → 꽂은 뒤 "
                  f"{PST.SIDE_LABEL['back' if sd['side'] == 'front' else 'front']} (돌린 횟수 {sd['flips']})")
    elif a.flip:
        raise SystemExit('--flip은 place에만 씁니다')
    rc = None
    if a.step == 'place':
        rc = dict(ps.get('recover') or {})
        if a.recover is None:
            a.recover = bool(rc.get('enabled', False))
        if a.recover and (a.trial or a.old):
            raise SystemExit('--recover는 --trial·--old와 같이 못 씀 (시험 기록은 place --trial, 복구 기록은 place_recover.csv)')
        if a.recover and not rc:
            raise SystemExit('robot.yaml pen_station.recover 설정 없음')
        rc = rc if a.recover else None
    elif a.recover:
        raise SystemExit('--recover는 place에만 씁니다')
    steps = plan(a.step, g, ps, a.old, flip)
    print(f"{a.step}{' (--old: 12/13 이전 방식)' if a.old else ''}: BASE 좌표, TCP {tcp}, "
          f"잡는 자세 ({g[0]:.1f}, {g[1]:.1f}, {g[2]:.1f}), 자세 A B C = {cfg['robot']['orientation']}")
    if a.plan:
        state, src = PST.decide(None, pen['range'], PST.load())
        err = PST.check(a.step, state, src)
        print(f"붓펜 상태: {state} ({PST.LABEL[state]}, {src})" + (f'\n※ 실제로 하면 거부됨: {err}' if err else ''))
        for act, arg, note in steps:
            where = f" → ({arg[0][0]:.1f}, {arg[0][1]:.1f}, {arg[0][2]:.1f})" if act in ('move', 'turn') else ''
            print(f'- {note}{where}')
        if rc:
            print('\n'.join(recover_plan_text(ps, rc)))
        return
    st = Station(cfg, tcp, ps['home_speed'])
    try:
        state, src = PST.decide(st.gap(pen['pad']), pen['range'], PST.load())   # 12/15 예외 처리
        err = PST.check(a.step, state, src)
        if err:
            raise SystemExit(err)
        print(f"붓펜 상태: {state} ({PST.LABEL[state]}, {src})")
        print(f'지금 {st.where()}')
        if a.trial:
            st.trial_meta = {'offset_mm': f'{off[0]:g},{off[1]:g}', 'flip': bool(flip), 'trial': True,
                             'flip_offset_mm': ps.get('flip_offset_mm') if flip else None}
            try:
                run(st, steps, g, ps, a.old, pen=pen)
            except SystemExit as e:
                rows = getattr(st, 'place_rows', None)
                if not rows:
                    raise                                       # 꽂기 전에 멈춤 (이동 실패 등): 시험 아님
                print(e)
                print(f"쥔 채 대기 높이로 올라감 (거치대 위 {ps['approach_mm']:g} mm)")
                st.move([g[0], g[1], g[2] + ps['approach_mm']], *ps['pick_speed'])
                record_trial(st, off, flip, ps)
                raise SystemExit(1)
            record_trial(st, off, flip, ps)
        elif rc:
            place_with_recovery(st, g, ps, list(cfg['robot']['orientation']), flip is not None, pen, rc)
        else:
            run(st, steps, g, ps, a.old, pen=pen)
        if flip is not None:
            sd = PST.flip_side('pen_station place --flip')
            print(f"붓 방향 기록: {PST.SIDE_LABEL[sd['side']]} (돌린 횟수 {sd['flips']}, {PST.SIDE_FILE})")
        print('완료')
    finally:
        st.close()                                       # no auto-home: after a failure, look first


if __name__ == '__main__':
    main()
