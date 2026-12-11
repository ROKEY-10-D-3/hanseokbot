"""touch_down() against a fake DSR module: surface at z=10, force grows 2 N/mm below it."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dsr_robot import Robot  # noqa: E402

CFG = {'probe_force_n': 3.0, 'touch_threshold_n': 1.5, 'stiffness': [3000] * 3 + [200] * 3, 'max_travel_mm': 30,
       'timeout_s': 2, 'interval_s': 0.0, 'force_limit_n': 15, 'lateral_limit_n': 5,
       'initial_force_limit_n': 5, 'backoff_mm': 3}


class FakeD:
    DR_BASE, DR_FC_MOD_REL, DR_AXIS_Z, DR_MV_MOD_REL = 0, 1, 2, 1

    def __init__(self, surface=10.0, z=25.0, has_contact=True):
        self.z, self.surface, self.has_contact = z, surface, has_contact
        self.force_on = self.comp_on = False
        self.calls = []

    def _fz(self):
        return 2.0 * max(0.0, self.surface - self.z) if self.has_contact else 0.0

    def set_ref_coord(self, c): return 0
    def task_compliance_ctrl(self, stx, time): self.comp_on = True; return 0
    def wait(self, s): pass
    def set_desired_force(self, **k): self.force_on = True; return 0

    def get_tool_force(self, ref):
        if self.force_on:          # the controller pushes down 0.1 mm per read while force control is on
            self.z -= 0.1
        return [0.0, 0.0, -self._fz(), 0.0, 0.0, 0.0]

    def get_current_posx(self, ref): return [500.0, 0.0, self.z, 0.0, 180.0, 0.0], 0
    def check_force_condition(self, axis, min, ref): return 0 if self._fz() >= min else -1
    def release_force(self, time): self.force_on = False; self.calls.append('release_force'); return 0
    def release_compliance_ctrl(self): self.comp_on = False; self.calls.append('release_comp'); return 0

    def movel(self, p, vel, acc, ref, mod=0):
        assert not self.force_on, 'positional move while force control is on'
        self.calls.append('movel')
        if mod == self.DR_MV_MOD_REL:
            self.z += p[2]


def robot(fake):
    r = Robot.__new__(Robot)
    r.D, r._posx = fake, lambda *a: list(a)
    r.speeds = {'travel_j': [30, 60], 'fine_l': [10, 20]}
    return r


def test_contact_found_near_surface_and_released_in_order():
    f = FakeD()
    contact, info = robot(f).touch_down(CFG)
    assert info['reason'] == 'contact'
    assert 9.0 <= contact[2] <= 10.0          # within threshold/stiffness of the true surface
    assert f.calls == ['release_force', 'movel', 'release_comp']
    assert not f.force_on and not f.comp_on


def test_no_contact_stops_at_travel_limit():   # like the emulator: force never rises
    f = FakeD(has_contact=False)
    contact, info = robot(f).touch_down(CFG)
    assert contact is None and 'travel' in info['reason']
    assert not f.force_on and not f.comp_on
