import math
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import workspace_lib as W  # noqa: E402


def corners(rot_deg=10.0, size=(297, 210), origin=(400.0, -150.0), plane=(0.002, -0.001, 12.0)):
    c, s = math.cos(math.radians(rot_deg)), math.sin(math.radians(rot_deg))
    out = {}
    for k, (u, v) in zip(W.CORNERS, [(0, 0), (size[0], 0), size, (0, size[1])]):
        x, y = origin[0] + u * c - v * s, origin[1] + u * s + v * c
        out[k] = [x, y, plane[0] * x + plane[1] * y + plane[2]]
    return out


def make_ws(**kw):
    cs = corners(**kw)
    ws = W.empty_workspace()
    ws['workspace'] = {**W.frame_from_corners(cs), 'plane': W.fit_plane(list(cs.values()))}
    return ws, cs


def test_frame_rotation_size_and_roundtrip():
    ws, cs = make_ws(rot_deg=10.0)
    sec = ws['workspace']
    assert abs(sec['rotation_deg'] - 10.0) < 1e-9
    assert sec['measured_size_mm'] == [297.0, 210.0]
    assert abs(sec['skew_deg']) < 1e-6 and sec['c_corner_error_mm'] < 1e-6
    for k, (u, v) in zip(W.CORNERS, [(0, 0), (297, 0), (297, 210), (0, 210)]):
        x, y = W.paper_to_base(ws, u, v)
        assert abs(x - cs[k][0]) < 1e-9 and abs(y - cs[k][1]) < 1e-9


def test_plane_and_pen_z():
    ws, cs = make_ws(plane=(0.002, -0.001, 12.0))
    p = ws['workspace']['plane']
    assert abs(p['a'] - 0.002) < 1e-9 and abs(p['c'] - 12.0) < 1e-9 and p['rms_mm'] < 1e-9
    x, y = cs['C'][:2]
    assert abs(W.surface_z(ws, x, y) - cs['C'][2]) < 1e-9
    ws['pen_zero'] = {'offset_mm': 0.4}
    assert abs(W.pen_z(ws, x, y, 1.0) - (cs['C'][2] - 1.4)) < 1e-9


def test_wrong_corner_order_is_rejected():
    cs = corners()
    cs['B'], cs['D'] = cs['D'], cs['B']  # mirrored order
    with pytest.raises(ValueError):
        W.frame_from_corners(cs)


def test_checks_flag_bad_measurements():
    ws, _ = make_ws()
    assert W.check_workspace(ws['workspace'], [297, 210]) == []
    assert any('크기' in w for w in W.check_workspace(ws['workspace'], [210, 148]))
    cs = corners()
    cs['C'][2] += 1.5  # one corner lifted
    sec = {**W.frame_from_corners(cs), 'plane': W.fit_plane(list(cs.values()))}
    assert any('RMS' in w for w in W.check_workspace(sec, [297, 210]))


def test_save_keeps_history(tmp_path):
    f, hist = tmp_path / 'workspace.json', tmp_path / 'history'
    ws = W.empty_workspace()
    W.save(f, ws, hist)
    ws = W.load(f)
    ws['pen_zero'] = {'offset_mm': 0.2}
    W.save(f, ws, hist)
    assert W.load(f)['version'] == 2
    assert len(list(hist.glob('workspace_v1_*.json'))) == 1
