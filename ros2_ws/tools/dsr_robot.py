"""Thin DSR_ROBOT2 wrapper (same pattern as the course example rokey/move.py). Needs `sod` + a running bringup."""
from __future__ import annotations


class Robot:
    def __init__(self, rcfg, node_name='hanseokbot_tool'):
        import rclpy
        import DR_init
        DR_init.__dsr__id, DR_init.__dsr__model = rcfg['id'], rcfg['model']
        rclpy.init()
        self.node = rclpy.create_node(node_name, namespace=rcfg['id'])
        DR_init.__dsr__node = self.node
        from DSR_ROBOT2 import set_tool, set_tcp, movel, get_current_posx
        from DR_common2 import posx
        self._movel, self._posx, self._cur = movel, posx, get_current_posx
        set_tool(rcfg['tool'])
        set_tcp(rcfg['tcp'])
        self.ori = rcfg['orientation']
        self.tv, self.ta = rcfg['travel_vel'], rcfg['travel_acc']

    def move(self, x, y, z, vel=None, acc=None):
        self._movel(self._posx(x, y, z, *self.ori), vel=vel or self.tv, acc=acc or self.ta)

    def current(self):
        """Current TCP position [x, y, z] in the base frame."""
        p = self._cur()
        p = p[0] if isinstance(p, tuple) else p
        return [float(v) for v in p[:3]]

    def close(self):
        import rclpy
        self.node.destroy_node()
        rclpy.shutdown()
