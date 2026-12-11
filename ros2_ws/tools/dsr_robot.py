"""Thin DSR_ROBOT2 wrapper (same pattern as the course example rokey/move.py). Needs `sod` + a running bringup.

touch_down() follows the team's verified probing routine (ws_dsr/src/rokey/rokey/D_3_drl_block_pick_n_place.py):
compliance on → desired force along base −Z (the controller moves down by itself) → stop when |ΔFz| exceeds the
threshold → release force, back off, release compliance. In the emulator (`sodvir`) force/compliance services do
not produce real contact, so the probe ends by timeout or travel limit — verify on the real robot.
"""
from __future__ import annotations

import math
import time


class Robot:
    def __init__(self, rcfg, node_name='hanseokbot_tool', tcp=None, tcps=None):
        import rclpy
        import DR_init
        DR_init.__dsr__id, DR_init.__dsr__model = rcfg['id'], rcfg['model']
        rclpy.init()
        self.node = rclpy.create_node(node_name, namespace=rcfg['id'])
        DR_init.__dsr__node = self.node
        import DSR_ROBOT2 as D
        from DR_common2 import posx
        self.D, self._posx = D, posx
        D.set_tool(rcfg['tool'])
        self.tcp = tcp or rcfg['tcp']
        spec = (tcps or {}).get(self.tcp)              # robot.yaml top-level `tcps`
        if spec:                                        # project TCP from robot.yaml → register on the controller
            import workspace_lib as W
            pos = W.tcp_pose(spec)
            # add_tcp/del_tcp return 0 on success, -1 on failure (installed DSR_ROBOT2.py).
            # Behaviour when the name already exists is not in our notes (확인 필요) → on failure delete and re-add.
            if D.add_tcp(self.tcp, pos) != 0 and (D.del_tcp(self.tcp) != 0 or D.add_tcp(self.tcp, pos) != 0):
                raise RuntimeError(f'add_tcp({self.tcp}, {pos}) failed')
            print(f'TCP {self.tcp} 등록 {pos}')
        if D.set_tcp(self.tcp) != 0:
            raise RuntimeError(f'set_tcp({self.tcp}) failed: 펜던트/robot.yaml tcps에 등록됐는지 확인')
        self.ori = rcfg['orientation']
        self.speeds = rcfg['speed']                    # {'travel_j': [deg/s, deg/s²], 'fine_l': [mm/s, mm/s²]}
        self.sol = D.get_current_solution_space()      # returns the solution space, -1 on failure (installed wrapper)
        if self.sol == -1:
            raise RuntimeError('get_current_solution_space failed')

    # ---------- motion ----------
    def travel(self, x, y, z):
        """Air move with joint interpolation (movejx, robot.yaml speed.travel_j [deg/s, deg/s²]).
        The path is not a straight line: use it only above the paper (approach height or higher).
        sol = the arm configuration at connect time, so the arm does not flip (movejx sol, installed DSR_ROBOT2.py)."""
        v, a = self.speeds['travel_j']
        self.D.movejx(self._posx(x, y, z, *self.ori), vel=v, acc=a, ref=self.D.DR_BASE, sol=self.sol)

    def line(self, x, y, z, vel=None, acc=None):
        """Straight move (movel). Default robot.yaml speed.fine_l [mm/s, mm/s²]; strokes pass their own vel/acc."""
        v, a = self.speeds['fine_l']
        self.D.movel(self._posx(x, y, z, *self.ori), vel=vel or v, acc=acc or a, ref=self.D.DR_BASE)

    def move_pose(self, pose):
        """Joint-interpolated move to a full taught pose [x, y, z, rx, ry, rz]."""
        v, a = self.speeds['travel_j']
        self.D.movejx(self._posx(*pose), vel=v, acc=a, ref=self.D.DR_BASE, sol=self.sol)

    def pose(self):
        """Current TCP pose [x, y, z, rx, ry, rz] in the base frame."""
        p, _ = self.D.get_current_posx(ref=self.D.DR_BASE)
        if not isinstance(p, (list, tuple)) or len(p) != 6 or not all(math.isfinite(v) for v in p):
            raise RuntimeError('get_current_posx failed')
        return [float(v) for v in p]

    def current(self):
        return self.pose()[:3]

    def force(self):
        f = self.D.get_tool_force(ref=self.D.DR_BASE)
        if not isinstance(f, (list, tuple)) or len(f) != 6 or not all(math.isfinite(v) for v in f):
            raise RuntimeError('get_tool_force failed')
        return [float(v) for v in f]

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

    def close(self):
        import rclpy
        self.node.destroy_node()
        rclpy.shutdown()
