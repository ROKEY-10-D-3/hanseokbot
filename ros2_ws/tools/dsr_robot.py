"""Thin DSR_ROBOT2 wrapper (same pattern as the course example rokey/move.py — course material, not in this repo). Needs `sod` + a running bringup.

touch_down() follows the team's verified probing routine (ws_dsr/src/rokey/rokey/D_3_drl_block_pick_n_place.py):
compliance on → desired force along base −Z (the controller moves down by itself) → stop when |ΔFz| exceeds the
threshold → release force, back off, release compliance. In the emulator (`sodvir`) force/compliance services do
not produce real contact, so the probe ends by timeout or travel limit — verify on the real robot.
"""
from __future__ import annotations

import math
import time


class OverPress(RuntimeError):
    """E5 과도한 누름: 획을 쓰는 중 누른 힘(ΔFz = Fz − 획 시작 전 공중 기준)이 문턱을 hold_s 넘게 넘음."""

    def __init__(self, dfz, limit, hold_s, where, pos):
        super().__init__(f'과도한 누름 (E5, {where}): ΔFz {dfz:+.2f} N > 문턱 {limit:g} N이 {hold_s:g} s 넘게 '
                         f'(손끝 {pos[0]:.1f}, {pos[1]:.1f}, {pos[2]:.2f})')
        self.dfz, self.limit, self.where, self.pos = dfz, limit, where, pos


class ForceGuard:
    """Watches one stroke (E5, 12/15). base = Fz read standing still in the air at the entry point (force_still).
    Pressing makes Fz go + (12/15 step tests: +0.8~1.5 N at 2 mm, +2.5~3.8 at 3 mm, +4.5~4.7 at 3.5 mm, standing still).
    While moving, joint friction shifts the estimate by about −1.5 N (−4 ~ +0.7 N in the air, 12/15 writing log), so
    only the + side is watched, and only when it stays above the limit for hold_s (the estimate updates ~every 30 ms).
    12/20: samples taken while the hand goes down faster than DESCENT_MM_S are not counted. Going down into the paper
    (start slope 1.0 at 10 mm/s → about 10 mm/s down) makes +1.0~1.65 N spikes even 30 mm above the paper; without
    them the 12/20 maximum was +0.89 N in 8 runs (docs/2026-12-20/TROUBLESHOOTING.md ①)."""
    DESCENT_MM_S = 3.0
    WINDOW_S = 0.05                     # vertical speed over this much time (the hand position is read ~every 10 ms)

    def __init__(self, base_fz, limit, hold_s, where):
        self.base, self.limit, self.hold, self.where = base_fz, limit, hold_s, where
        self.since = None
        self.peak = -math.inf
        self.skipped = 0
        self._zs = []

    def _descending(self, t, pos):
        if pos is None or len(pos) < 3 or not math.isfinite(pos[2]):
            return False
        self._zs.append((t, pos[2]))
        while len(self._zs) > 2 and t - self._zs[1][0] >= self.WINDOW_S:
            self._zs.pop(0)
        t0, z0 = self._zs[0]
        return t - t0 >= self.WINDOW_S and (pos[2] - z0) / (t - t0) < -self.DESCENT_MM_S

    def check(self, t, fz, pos):
        down = self._descending(t, pos)
        if not math.isfinite(fz):
            return
        d = fz - self.base
        self.peak = max(self.peak, d)
        if down:
            self.skipped += 1
            self.since = None
            return
        if d <= self.limit:
            self.since = None
            return
        if self.since is None:
            self.since = t
        if t - self.since >= self.hold:
            raise OverPress(d, self.limit, self.hold, self.where, pos)


DSR_FIRST_CALLS = ('system/set_robot_mode', 'tcp/set_current_tcp', 'tool/set_current_tool',
                   'system/get_robot_system', 'tool/get_current_tool')


def wait_dsr_clients(D, node=None, timeout_s=30.0, names=DSR_FIRST_CALLS, log=print):
    """Before the first DSR_ROBOT2 call: wait until the services it calls first are discovered (12/15 실기).
    A request sent before discovery matched gets no reply and DSR_ROBOT2 waits forever (no timeout in the wrapper).
    Uses the wrapper's module-level clients (objects with srv_name + wait_for_service, e.g. _ros2_set_robot_mode in
    the installed DSR_ROBOT2.py — 확인 필요) or, if there are none, the node's service list. → number of services
    waited for (0 = nothing to check). Not seen within timeout_s → RuntimeError (the node reports E11)."""
    t0 = time.monotonic()
    clients = [v for v in vars(D).values()
               if hasattr(v, 'srv_name') and hasattr(v, 'wait_for_service')
               and any(str(v.srv_name).endswith(n) for n in names)]
    if clients:
        missing = [c.srv_name for c in clients
                   if not c.wait_for_service(timeout_sec=max(0.1, timeout_s - (time.monotonic() - t0)))]
        if missing:
            raise RuntimeError(f'DSR 서비스가 {timeout_s:g}초 안에 안 보임: {", ".join(missing)} — 드라이버(bringup)가 '
                               f'떠 있는지, ROS_DOMAIN_ID·discovery server 설정이 드라이버와 같은지 확인')
        return len(clients)
    if node is None or not hasattr(node, 'get_service_names_and_types'):
        return 0
    while True:
        have = [n for n, _ in node.get_service_names_and_types()]
        miss = [w for w in names if not any(h.endswith(w) for h in have)]
        if not miss:
            return len(names)
        if time.monotonic() - t0 > timeout_s:
            raise RuntimeError(f'DSR 서비스가 {timeout_s:g}초 안에 안 보임: {", ".join(miss)} — 드라이버(bringup)가 '
                               f'떠 있는지, ROS_DOMAIN_ID·discovery server 설정이 드라이버와 같은지 확인')
        time.sleep(0.2)


def fkin_list(D, posj, q):
    """Joints → TCP pose [x, y, z, A, B, C] in BASE (DSR fkin; the installed wrapper returns conv_posx or -1)."""
    p = D.fkin(posj(*q), D.DR_BASE)
    if isinstance(p, int) or p is None:
        raise RuntimeError(f'fkin 실패 ({q})')
    return [float(v) for v in list(p)[:6]]


class DsrNoReply(RuntimeError):
    """두산 드라이버가 응답하지 않음 (명령이 실행됐는지 알 수 없음 → 스스로 다시 움직이지 않는다)."""


class BoundedRclpy:
    """DSR_ROBOT2가 쓰는 rclpy 자리에 넣는 대리 객체. spin_until_future_complete에만 제한을 둔다.

    설치된 래퍼는 응답을 끝없이 기다려서, 드라이버가 멈추면 노드도 영원히 멈췄다 (12/16 10:22 초상화 40/48획).
    동기 이동(movel·movej)은 움직이는 동안 답이 없는 게 정상이므로 '답이 없고 + 관절도 안 움직인' 시간이
    limit_s를 넘을 때만 DsrNoReply. last_moved() → 관절이 마지막으로 움직인 시각(monotonic) 또는 None."""

    def __init__(self, real, last_moved, limit_s=10.0, slice_s=0.5, clock=time.monotonic):
        self._real, self._last_moved = real, last_moved
        self._limit, self._slice, self._clock = limit_s, slice_s, clock

    def __getattr__(self, name):
        return getattr(self._real, name)

    def spin_until_future_complete(self, node, future, executor=None, timeout_sec=None):
        if timeout_sec is not None:
            return self._real.spin_until_future_complete(node, future, executor, timeout_sec)
        t0 = self._clock()
        while True:
            self._real.spin_until_future_complete(node, future, executor, self._slice)
            if future.done():
                return
            quiet = self._clock() - max(t0, self._last_moved() or t0)
            if quiet > self._limit:
                raise DsrNoReply(f'두산 드라이버가 {quiet:.0f}초 동안 응답하지 않음 (로봇도 움직이지 않음)')


def select_tool(D, name):
    """수동 모드에서 등록 공구 선택. 실기는 선택 후 읽은 이름까지 일치해야 한다."""
    if not isinstance(name, str) or not name.strip():
        raise RuntimeError('robot.yaml robot.tool 공구 이름이 비어 있음')
    system = D.get_robot_system()
    if system not in (0, 1):
        raise RuntimeError(f'실기/가상 구분 조회 실패 ({system})')
    if system == 1:  # 가상 제어기에는 등록 공구가 없을 수 있다
        D.set_tool(name)
        return
    before = D.get_tool()
    if not isinstance(before, str):
        raise RuntimeError(f'현재 공구 조회 실패 ({before!r})')
    if before != name:
        result = D.set_tool(name)
        if result != 0:
            raise RuntimeError(f'공구 선택 실패 (set_tool={result}, 요청 {name!r}, 기존 {before!r}). '
                               '제어기 등록명과 robot.yaml robot.tool 확인')
    active = D.get_tool()
    if active != name:
        raise RuntimeError(f'공구 선택 후 조회 불일치 (기대 {name!r}, 실제 {active!r})')


class Robot:
    def __init__(self, rcfg, node_name='hanseokbot_tool', tcps=None, last_moved=None):
        """last_moved: 주면 드라이버 응답 대기에 제한을 둔다 (BoundedRclpy, 로봇 노드). 없으면 예전처럼 끝없이 기다림."""
        import rclpy
        import DR_init
        # setattr, not `DR_init.__dsr__id = ...`: inside a class body Python mangles __names
        # (it would set DR_init._Robot__dsr__id and DSR_ROBOT2 would see no node).
        setattr(DR_init, '__dsr__id', rcfg['id'])
        setattr(DR_init, '__dsr__model', rcfg['model'])
        from rclpy.signals import SignalHandlerOptions
        # Same as the team examples: no rclpy signal handler, so a stray signal does not shut the context down
        # mid-run ("rcl node's context is invalid", seen 2026-12-11). Ctrl+C still raises KeyboardInterrupt.
        # hanseokbot_node가 이미 rclpy를 켰으면 그대로 쓴다 (DSR 호출용 노드만 따로 만든다, real_io.py)
        self._own_rclpy = not rclpy.ok()
        if self._own_rclpy:
            rclpy.init(signal_handler_options=SignalHandlerOptions.NO)
        self.node = rclpy.create_node(node_name, namespace=rcfg['id'])
        setattr(DR_init, '__dsr__node', self.node)
        # Service discovery is slow right after start: a request sent too early can lose its reply and hang
        # forever (seen in the emulator, 2026-12-11). Wait a moment before the first call.
        time.sleep(3)
        import sys
        old = getattr(sys.modules.get('DSR_ROBOT2'), 'g_node', None)
        if old is not None and old is not self.node:    # 다시 연결: 래퍼가 import할 때의 노드에 묶이므로 새 노드로 다시 읽는다
            sys.modules.pop('DSR_ROBOT2')
        import DSR_ROBOT2 as D
        from DR_common2 import posx, posj
        if last_moved is not None:
            D.rclpy = BoundedRclpy(rclpy, last_moved)
        self.D, self._posx, self._posj = D, posx, posj
        # The fixed 3 s was not enough on the real robot with a discovery server (PR #20 8차 실기: the node hung in
        # INIT, the driver never got the first set_robot_mode). Wait until the wrapper's own clients see the services.
        wait_dsr_clients(D, self.node)
        self.home_j = rcfg['home_posj']
        self._rcfg, self._home_cache = rcfg, {}         # 붓펜 쥔 홈 (robot.home_pen_posj, workspace_lib.home_joints)
        self.tcp = rcfg['tcp']                         # the one TCP (gripper fingertips); the pen length is added by workspace_lib.pen_z
        # Team pattern (rokey D_3_drl_*.py): MANUAL mode → set TCP/tool → back to AUTONOMOUS.
        # set_robot_mode/set_tcp/set_tool/add_tcp return 0 on success, -1 on failure (installed DSR_ROBOT2.py).
        if D.set_robot_mode(D.ROBOT_MODE_MANUAL) != 0:
            raise RuntimeError('set_robot_mode(MANUAL) failed')
        try:
            select_tool(D, rcfg['tool'])
            # Pendant TCP first; if the controller does not know the name (e.g. the emulator in `sodvir`),
            # register it from robot.yaml `tcps` and select it again.
            if D.set_tcp(self.tcp) != 0:
                spec = (tcps or {}).get(self.tcp)
                if not spec:
                    raise RuntimeError(f'set_tcp({self.tcp}) failed: 펜던트에 없음 → robot.yaml tcps에 값을 적으세요')
                import workspace_lib as W
                pos = W.tcp_pose(spec)
                r_add = D.add_tcp(self.tcp, pos)
                r_set = D.set_tcp(self.tcp)
                if r_set != 0:
                    raise RuntimeError(f'add_tcp={r_add}, set_tcp={r_set} ({self.tcp}, {pos})')
                print(f'TCP {self.tcp}: 컨트롤러에 없어 robot.yaml 값 {pos}로 등록')
        finally:
            if D.set_robot_mode(D.ROBOT_MODE_AUTONOMOUS) != 0:
                raise RuntimeError('set_robot_mode(AUTONOMOUS) failed')
        self.ori = rcfg['orientation']
        self.speeds = rcfg['speed']                    # {'travel_j': [deg/s, deg/s²], 'fine_l': [mm/s, mm/s²]}
        self.sol = D.get_current_solution_space()      # returns the solution space, -1 on failure (installed wrapper)
        if self.sol == -1:
            raise RuntimeError('get_current_solution_space failed')

    # ---------- motion ----------
    def home(self, lift_mm=0.0):
        """Joint move to robot.yaml home_posj (movej, speed.travel_j). With lift_mm, first go straight up
        that much (movel) so the joint path does not start next to the paper."""
        if lift_mm:
            x, y, z = self.current()
            ret = self.line(x, y, z + lift_mm)
            if ret is not None and ret != 0:
                raise RuntimeError(f'위로 {lift_mm:g} mm 이동 거부 (movel ret={ret})')
        v, a = self.speeds['travel_j']
        q = self.home_joints()
        ret = self.D.movej(self._posj(*q), vel=v, acc=a)
        if ret is not None and ret != 0:
            raise RuntimeError(f'홈 이동 거부 (movej ret={ret})')
        self.sol = self.D.get_current_solution_space()  # arm configuration at home, used by movejx
        if self.sol == -1:
            raise RuntimeError('get_current_solution_space failed')

    def home_joints(self):
        """Home joints for this robot's orientation: tilted grip → 붓펜 쥔 홈 (robot.home_pen_posj), else home_posj."""
        import workspace_lib as W
        q, note = W.home_joints(self._rcfg, self.ori, lambda j: fkin_list(self.D, self._posj, j), self._home_cache)
        if note:
            print(note)
        return q

    def end(self, lift_mm=50.0):
        """Finish a run: lift, go home, disconnect. Home failure is reported, the connection still closes."""
        try:
            if self.D.check_motion() != 0:              # 아직 움직이는 중(멈춤 직후 등)이면 먼저 멈춤 확인
                self.stop_motion()
            try:
                self.home(lift_mm)
            except Exception as e:                      # 한 번 더: 멈춘 직후 첫 명령이 거부될 수 있음 (12/15)
                print(f'home 복귀 1차 실패: {e} — 1초 뒤 다시')
                time.sleep(1.0)
                self.home(lift_mm)
        except Exception as e:                          # e.g. after a controller error: report, don't mask
            print(f'home 복귀 실패: {e} — 펜던트에서 확인 (pen_station.py home --mm 50)')
        finally:
            self.close()

    # ---------- 이동 멈추기 (12/15) ----------
    def stop_motion(self, mode=1, wait_idle=5.0):
        """Stop the current motion: service <ns>/dsr_controller2/motion/move_stop (dsr_msgs2/MoveStop, stop_mode 1 =
        DR_QSTOP, the same call the HMI stop button uses — hmi/INTEGRATION.md, 0.2 s 성공 12/14). The installed
        DSR_ROBOT2.py has NO stop() (12/15: the E6 test printed the error but the stroke went on, so the following
        home commands were refused and the arm stayed put). Then waits until check_motion() is idle. → True if the
        service answered success."""
        import rclpy
        from dsr_msgs2.srv import MoveStop
        if not hasattr(self, '_stop_cli'):
            self._stop_cli = self.node.create_client(MoveStop, 'dsr_controller2/motion/move_stop')
        ok = False
        if self._stop_cli.wait_for_service(timeout_sec=2.0):
            fut = self._stop_cli.call_async(MoveStop.Request(stop_mode=int(mode)))
            rclpy.spin_until_future_complete(self.node, fut, timeout_sec=2.0)
            ok = bool(fut.result() is not None and fut.result().success)
        t0 = time.monotonic()
        while time.monotonic() - t0 < wait_idle and self.D.check_motion() != 0:
            time.sleep(0.05)
        print(f"  이동 멈춤 요청 {'성공' if ok else '실패(서비스 없음·응답 없음)'}, "
              f"{'정지 확인' if self.D.check_motion() == 0 else '아직 움직이는 중'}")
        return ok

    # ---------- E6 붓펜 낙하 감시 (12/15) ----------
    def watch_pen(self, pad_mm, pen_gap_mm, wait=2.0):
        """Start watching the gripper gap while the pen is held. → first gap [mm], or None when the OnRobot driver
        does not publish (then nothing is watched)."""
        import gripper as G
        self._gap = G.GapWatch(self.node, pad_mm)
        self._pen_range = tuple(pen_gap_mm)
        g = self._gap.read(wait=wait)
        if g is None:
            self._gap = None
        return g

    def pen_check(self, where):
        """Raise pen_state.PenDropped if the watched gap says the pen is gone (no watch / no fresh reading → no check)."""
        g = getattr(self, '_gap', None)
        if g is None:
            return
        import pen_state as PST
        gap = g.read()
        if PST.dropped(gap, self._pen_range):
            raise PST.PenDropped(gap, where)

    def travel(self, x, y, z):
        """Air move with joint interpolation (movejx, robot.yaml speed.travel_j [deg/s, deg/s²]).
        The path is not a straight line: use it only above the paper (approach height or higher).
        sol = the arm configuration at connect time, so the arm does not flip (movejx sol, installed DSR_ROBOT2.py)."""
        v, a = self.speeds['travel_j']
        self.D.movejx(self._posx(x, y, z, *self.ori), vel=v, acc=a, ref=self.D.DR_BASE, sol=self.sol)

    def air_segments(self, start, end, up_mm, radius=2.0):
        from DR_common2 import posb
        D = self.D
        # 모서리 반지름은 이웃한 두 직선의 절반보다 작아야 한다. 12/16 실기: 옆 거리 3.99 mm에 반지름 2.0 →
        # 컨트롤러가 거부(알람 1205, Blend Radius EXCEEDS LIMIT-DIST)했는데 amoveb는 성공을 돌려줌 → 여유를 두고 45%
        across = math.hypot(end[0] - start[0], end[1] - start[1])
        r = max(0.0, min(float(radius), 0.45 * up_mm, 0.45 * across))
        top0 = (start[0], start[1], start[2] + up_mm)
        top1 = (end[0], end[1], end[2] + up_mm)
        segs = [posb(D.DR_LINE, self._posx(*top0, *self.ori), radius=r),
                posb(D.DR_LINE, self._posx(*top1, *self.ori), radius=r),
                posb(D.DR_LINE, self._posx(*end, *self.ori), radius=0.0)]
        return segs, (start, top0, top1, end)

    # 12/16 실기 알람 1205: 제어기는 반지름이 1 mm보다 커야 받는다(CheckUnavailableBlendRad, 옆 2.03 mm → 0.912 mm 거부).
    # 반지름 = 옆 거리의 45%라 2.5 mm면 1.125 mm
    AIR_MIN_ACROSS_MM = 2.5                            # 옆 거리가 이보다 짧으면 둥근 이동 대신 예전 방식 (위 → 옆 → 아래)
    AIR_ARRIVE_MM = 0.5                                # 공중 이동 뒤 끝점과 이만큼 넘게 다르면 이상

    def air(self, start, end, up_mm, vel, acc, radius=2.0):
        """부드러운 공중 이동 (--smooth-air, 12/15): from start (just lifted off a stroke) up by up_mm, across to above
        end, down to end — ONE moveb with blended corners (posb DR_LINE, radius mm), so the arm does not stop at the
        top corners (movel up + movejx + movel down stopped three times). The blend cuts only the inside of the two
        top corners: the path stays >= up_mm − radius above start/end. Same orientation (self.ori) throughout.
        vel/acc: task speed [mm/s, mm/s²]. Returns the moveb result (0 = ok, installed DSR_ROBOT2.py)."""
        D = self.D
        segs, _ = self.air_segments(start, end, up_mm, radius)
        ret = D.moveb(segs, vel=vel, acc=acc, ref=D.DR_BASE)
        if ret is not None and ret != 0:
            return ret
        # 12/15 가상: 컨트롤러가 moveb를 거부하고 안 움직여도 0을 돌려준 적이 있음(직선+호 17/20) → 끝점에 왔는지 확인.
        # 안 왔는데 다음 획을 시작하면 종이 바로 위를 끌고 감
        off = math.dist(self.current(), end)
        if off > self.AIR_ARRIVE_MM:
            raise RuntimeError(f'공중 이동이 끝점에서 {off:.1f} mm 떨어져 끝남 (moveb는 성공이라고 답함) — 멈춤')
        return ret

    def line(self, x, y, z, vel=None, acc=None):
        """Straight move (movel). Default robot.yaml speed.fine_l [mm/s, mm/s²]; strokes pass their own vel/acc."""
        v, a = self.speeds['fine_l']
        return self.D.movel(self._posx(x, y, z, *self.ori), vel=vel or v, acc=acc or a, ref=self.D.DR_BASE)

    def spline(self, pts, vel, acc, const_vel=False, log=None, flog=None):
        """Smooth path through [(x, y, z), ...] with the vertical orientation (movesx, base frame).
        The installed DSR_ROBOT2.movesx takes a list of posx; at most 100 points per call (split here, the robot
        stops between chunks). const_vel: vel_opt=DR_MVS_VEL_CONST (installed wrapper: DR_MVS_VEL_NONE 0,
        DR_MVS_VEL_CONST 1; constant speed along the path, real-robot behaviour 확인 필요).
        log: a list → the move runs asynchronously (amovesx) and (t, x, y, z) samples of the current TCP are
        appended while it runs (speed check, 2026-12-12: strokes were seen not to keep constant speed).
        flog: a list too (needs log) → each sample also reads get_tool_force: (t, x, y, z, fx, fy, fz) [N, base frame]
        (E5 과도한 누름, 12/15). One more service call per sample. With self.force_guard (ForceGuard) set, each force
        reading is checked → OverPress after stopping the robot."""
        opt = self.D.DR_MVS_VEL_CONST if const_vel else self.D.DR_MVS_VEL_NONE
        for i in range(0, len(pts), 100):
            chunk = [self._posx(x, y, z, *self.ori) for x, y, z in pts[i:i + 100]]
            if len(chunk) == 1:
                self.line(*pts[i], vel=vel, acc=acc)
            elif log is None:
                self.D.movesx(chunk, vel=vel, acc=acc, ref=self.D.DR_BASE, vel_opt=opt)
            else:
                plen = sum(math.dist(a, b) for a, b in zip(pts[i:i + 100], pts[i + 1:i + 100]))
                self._movesx_logged(chunk, vel, acc, opt, log, timeout_s=3 * plen / vel + 10, flog=flog)

    def _movesx_logged(self, chunk, vel, acc, opt, log, timeout_s, flog=None):
        """amovesx (returns at once) + poll get_current_posx until check_motion() is idle again.
        Manual: check_motion → 0 DR_STATE_IDLE, 1 INIT, 2 BUSY; amovesx = movesx without waiting (확인 필요: installed
        DSR_ROBOT2.py, 실기). The sample rate is whatever one service round trip allows (printed in the summary).
        Idle right after the call may mean "not started yet": stop only after a busy reading, or after 0.5 s.
        Without amovesx / check_motion in the wrapper: plain movesx, nothing logged (a warning once)."""
        D = self.D
        if not (hasattr(D, 'amovesx') and hasattr(D, 'check_motion')):
            if not getattr(self, '_warned_nolog', False):
                print('경고: DSR_ROBOT2에 amovesx/check_motion이 없어 속도 기록 없이 movesx로 씀')
                self._warned_nolog = True
            D.movesx(chunk, vel=vel, acc=acc, ref=D.DR_BASE, vel_opt=opt)
            return
        t0 = time.monotonic()
        ret = D.amovesx(chunk, vel=vel, acc=acc, ref=D.DR_BASE, vel_opt=opt)
        if ret is not None and ret < 0:
            raise RuntimeError(f'amovesx 실패 (ret={ret})')
        busy = False
        while True:
            t = time.monotonic()
            pos = self.current()
            log.append((t, *pos))
            try:
                if flog is not None:
                    f = self.force_or_nan()
                    flog.append((t, *pos, *f[:3]))
                    if getattr(self, 'force_guard', None) is not None:
                        self.force_guard.check(t, f[2], pos)    # E5: 너무 세게 누르면 바로 멈춤
                self.pen_check('획을 쓰는 중')                  # E6: 쓰는 중 붓펜이 빠지면 바로 멈춤
            except Exception:
                self.stop_motion()
                raise
            if D.check_motion() != 0:
                busy = True
            elif busy or t - t0 > 0.5:
                break
            if t - t0 > timeout_s:
                self.stop_motion()
                raise RuntimeError(f'스플라인이 {timeout_s:.0f} s 안에 끝나지 않음 (멈춤 요청함)')
        if hasattr(D, 'mwait'):
            D.mwait()

    def gripper(self, cmd, pad_mm=5.0, wait_s=0.5):
        """RG2: 'open' / 'close' through the controller digital outputs (DO2 / DO1, team block-sorting pattern;
        the pendant SPARK-X gripper program opens to 50 mm / closes to 5 mm between the 5 mm rubber pads),
        or a gap in mm through the bringup's OnRobot driver (driver width = gap + 2 x pad_mm, see gripper.py).
        Real robot 2026-12-12 (gripper.py): close -> 2.7 mm, open -> 52.1 mm read back."""
        if cmd in ('open', 'close'):
            on, off = (1, 2) if cmd == 'close' else (2, 1)
            for idx, val in ((off, self.D.OFF), (on, self.D.ON)):
                ret = self.D.set_digital_output(idx, val)
                if ret != 0:
                    raise RuntimeError(f'set_digital_output({idx}) 실패 (ret={ret})')
            time.sleep(wait_s)
            return None
        import gripper as G
        mm = float(cmd) + 2 * pad_mm
        if not 0 <= mm <= G.RG2_MAX_MM:
            raise ValueError(f'드라이버 폭 {mm} mm는 0~{G.RG2_MAX_MM:g} mm 밖')
        G.by_modbus(self.node, str(int(round(mm * 10))))
        w = G.width_now(self.node)
        return None if w is None else w - 2 * pad_mm

    def move_pose(self, pose):
        """Joint-interpolated move to a taught pose. Only its x y z are used: the end effector always keeps
        robot.yaml orientation (A B C = 0 180 0, straight down), so a slightly tilted hand-taught pose is not copied."""
        v, a = self.speeds['travel_j']
        self.D.movejx(self._posx(*pose[:3], *self.ori), vel=v, acc=a, ref=self.D.DR_BASE, sol=self.sol)

    def pose(self):
        """Current TCP pose [x, y, z, rx, ry, rz] in the base frame."""
        for _ in range(3):
            p, _sol = self.D.get_current_posx(ref=self.D.DR_BASE)
            if not isinstance(p, (list, tuple)) or len(p) != 6 or not all(math.isfinite(v) for v in p):
                raise RuntimeError('get_current_posx failed')
            # 성공으로 돌아왔지만 (0, 0, 0) = 로봇 받침 속이라 있을 수 없는 값 (12/16 가상에서 1번) → 다시 읽음
            if any(abs(v) > 1e-6 for v in p[:3]):
                return [float(v) for v in p]
        raise RuntimeError('get_current_posx returned (0, 0, 0) three times')

    def current(self):
        return self.pose()[:3]

    def force(self):
        f = self.D.get_tool_force(ref=self.D.DR_BASE)
        if not isinstance(f, (list, tuple)) or len(f) != 6 or not all(math.isfinite(v) for v in f):
            raise RuntimeError('get_tool_force failed')
        return [float(v) for v in f]

    def force_or_nan(self):
        """force() for logging: a failed read gives NaNs instead of stopping the stroke."""
        try:
            return self.force()
        except Exception:
            return [math.nan] * 6

    def force_still(self, n=8, gap_s=0.02):
        """Mean and spread of n force readings while the robot stands still (air baseline before a stroke)
        → ([fx, fy, fz] mean, fz standard deviation). NaN readings are skipped; all failed → NaNs."""
        fs = []
        for _ in range(n):
            f = self.force_or_nan()
            if all(math.isfinite(v) for v in f[:3]):
                fs.append(f[:3])
            time.sleep(gap_s)
        if not fs:
            return [math.nan] * 3, math.nan
        mean = [sum(c) / len(fs) for c in zip(*fs)]
        sd = math.sqrt(sum((f[2] - mean[2]) ** 2 for f in fs) / len(fs))
        return mean, sd

    # ---------- force probing ----------
    def touch_down(self, t):
        """Descend along base −Z with force control until contact. `t` = robot.yaml touch section.

        Returns (contact_xyz, info). contact_xyz is None when no contact was detected (timeout, travel or force limit).
        """
        D = self.D
        start = self.current()
        min_z = start[2] - t['max_travel_mm']
        info = {'reason': 'not started', 'peak_n': 0.0, 'contact_dfz_n': 0.0}
        contact, comp_on, force_on = None, False, False
        try:
            if D.set_ref_coord(D.DR_BASE) != 0:
                raise RuntimeError('set_ref_coord(DR_BASE) failed')
            comp_on = True
            if D.task_compliance_ctrl(stx=t['stiffness'], time=0.5) != 0:
                raise RuntimeError('task_compliance_ctrl failed')
            D.wait(0.5)
            f0 = self.force()
            if max(abs(v) for v in f0[:3]) >= t['initial_force_limit_n']:
                info['reason'] = f'initial force too large {f0[:3]}'
                return None, info
            force_on = True
            if D.set_desired_force(fd=[0, 0, -t['probe_force_n'], 0, 0, 0], dir=[0, 0, 1, 0, 0, 0],
                                   time=0.2, mod=D.DR_FC_MOD_REL) != 0:
                raise RuntimeError('set_desired_force failed')
            t0, info['reason'] = time.monotonic(), 'timeout'
            while time.monotonic() - t0 < t['timeout_s']:
                f, cur = self.force(), self.current()
                dz = abs(f[2] - f0[2])
                info['peak_n'] = max(info['peak_n'], *(abs(v) for v in f[:3]))
                if max(abs(v) for v in f[:3]) >= t['force_limit_n']:
                    info['reason'] = 'force limit'
                    break
                if abs(f[0] - f0[0]) >= t['lateral_limit_n'] or abs(f[1] - f0[1]) >= t['lateral_limit_n']:
                    info['reason'] = 'lateral force (side collision?)'
                    break
                if cur[2] <= min_z:
                    info['reason'] = f"travel limit {t['max_travel_mm']} mm"
                    break
                # the installed ROS wrapper returns 0 when the condition is met
                if D.check_force_condition(D.DR_AXIS_Z, min=t['touch_threshold_n'], ref=D.DR_BASE) == 0 \
                        and dz >= t['touch_threshold_n']:
                    contact, info['contact_dfz_n'], info['reason'] = cur, dz, 'contact'
                    break
                time.sleep(t['interval_s'])
        finally:
            try:  # release force before any positional move
                if force_on:
                    if D.release_force(time=0.0) != 0:
                        raise RuntimeError('release_force failed; check the pendant')
                    force_on = False
                v, a = self.speeds['fine_l']
                D.movel(self._posx(0, 0, t['backoff_mm'], 0, 0, 0), vel=v, acc=a, ref=D.DR_BASE,
                        mod=D.DR_MV_MOD_REL)
            finally:
                if comp_on and not force_on:
                    if D.release_compliance_ctrl() != 0:
                        raise RuntimeError('release_compliance_ctrl failed; check the pendant')
        return contact, info

    def press_down(self, target_z, p):
        """Push gently along base −Z with compliance + force control until the TCP reaches target_z (+ p['seat_tol_mm']).
        For seating the pen back into its cap: z soft, x y stiff (p['place_stiffness']), at most p['place_force_n'].
        Same order as touch_down (compliance → force → watch → release force), but no back-off: the pen stays seated.
        Compliance is left ON so the caller can open the gripper without the arm snapping; call release_compliance().
        Returns (ok, info)."""
        D = self.D
        info = {'reason': 'not started', 'peak_n': 0.0, 'z': None}
        force_on = False
        if D.set_ref_coord(D.DR_BASE) != 0:
            raise RuntimeError('set_ref_coord(DR_BASE) failed')
        if D.task_compliance_ctrl(stx=p['place_stiffness'], time=0.5) != 0:   # task_compliance_ctrl
            raise RuntimeError('task_compliance_ctrl failed')
        try:
            D.wait(0.5)
            f0 = self.force()
            force_on = True
            if D.set_desired_force(fd=[0, 0, -p['place_force_n'], 0, 0, 0], dir=[0, 0, 1, 0, 0, 0],
                                   time=0.3, mod=D.DR_FC_MOD_REL) != 0:          # set_desired_force
                raise RuntimeError('set_desired_force failed')
            t0, info['reason'] = time.monotonic(), 'timeout'
            last_t, last_z = t0, self.current()[2]
            while time.monotonic() - t0 < p['timeout_s']:
                f, cur = self.force(), self.current()
                info['z'] = cur[2]
                now = time.monotonic()
                if abs(cur[2] - last_z) > p['stall_mm']:
                    last_t, last_z = now, cur[2]
                elif now - last_t >= p['stall_s']:
                    info['reason'] = 'stalled'       # stopped above target: pen slipped in the gripper, or tip on the rim
                    break
                info['peak_n'] = max(info['peak_n'], *(abs(v) for v in f[:3]))
                if max(abs(v) for v in f[:3]) >= p['force_limit_n']:
                    info['reason'] = 'force limit'
                    break
                if abs(f[0] - f0[0]) >= p['lateral_limit_n'] or abs(f[1] - f0[1]) >= p['lateral_limit_n']:
                    info['reason'] = 'lateral force (cap misaligned?)'
                    break
                if cur[2] <= target_z + p['seat_tol_mm']:
                    info['reason'] = 'seated'
                    break
                time.sleep(p['interval_s'])
        finally:
            if force_on and D.release_force(time=0.0) != 0:                     # release_force
                raise RuntimeError('release_force failed; check the pendant')
        return info['reason'] == 'seated', info

    def release_compliance(self):
        if self.D.release_compliance_ctrl() != 0:                               # release_compliance_ctrl
            raise RuntimeError('release_compliance_ctrl failed; check the pendant')

    def grip_gap(self, pad_mm):
        """Current gap between the RG2 rubber pads [mm] (/onrobot_joint_states), or None if no reading."""
        import gripper as G
        w = G.width_now(self.node)
        return None if w is None else w - 2 * pad_mm

    def close(self):
        import rclpy
        self.node.destroy_node()
        if getattr(self, '_own_rclpy', True) and rclpy.ok():
            rclpy.shutdown()
