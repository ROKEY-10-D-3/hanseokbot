"""Work-area calibration: pure math + workspace.json load/save (no ROS; tested in tests/).

Paper frame (u, v) [mm]: looking at the paper the way the text is written,
  A = bottom-left (origin), B = bottom-right, C = top-right, D = top-left.
  u runs A→B (right), v runs A→D (up). The robot base frame is (x, y, z) [mm].
Heights: `plane` is the z where the pen tip just touches the paper; `pen_zero.offset_mm` is the extra press
until ink appears; depth is measured from there, positive downward.
"""
from __future__ import annotations

import json
import math
import shutil
import time
from pathlib import Path

import numpy as np

CORNERS = ('A', 'B', 'C', 'D')
CORNER_NAMES = {'A': '왼쪽 아래 (원점)', 'B': '오른쪽 아래', 'C': '오른쪽 위', 'D': '왼쪽 위'}


def fit_plane(points):
    """Least-squares plane z = a*x + b*y + c through >= 3 points [(x, y, z), ...]."""
    p = np.asarray(points, float)
    if len(p) < 3:
        raise ValueError('need at least 3 points')
    A = np.c_[p[:, 0], p[:, 1], np.ones(len(p))]
    (a, b, c), *_ = np.linalg.lstsq(A, p[:, 2], rcond=None)
    resid = p[:, 2] - A @ np.array([a, b, c])
    return {'a': float(a), 'b': float(b), 'c': float(c),
            'rms_mm': float(np.sqrt(np.mean(resid ** 2))), 'max_resid_mm': float(np.abs(resid).max())}


def frame_from_corners(corners):
    """corners: {'A': (x, y, z), 'B': ..., 'C': ..., 'D': ...} → paper frame + checks."""
    P = {k: np.asarray(corners[k], float) for k in CORNERS}
    ex = P['B'][:2] - P['A'][:2]
    width = float(np.linalg.norm(ex))
    ex /= width
    ey = np.array([-ex[1], ex[0]])                        # +90° from ex (right-handed, z up)
    d = P['D'][:2] - P['A'][:2]
    height = float(d @ ey)
    if height <= 0:
        raise ValueError('D가 A→B 선의 오른쪽에 있음: 모서리 순서(A 왼쪽 아래 → B 오른쪽 아래 → C 오른쪽 위 → D 왼쪽 위)를 확인')
    skew = math.degrees(math.atan2(float(d @ ex), height))  # 0 if A-D is perpendicular to A-B
    # C should be A + width*ex + height*ey
    c_err = float(np.linalg.norm(P['C'][:2] - (P['A'][:2] + width * ex + height * ey)))
    return {'origin': [float(P['A'][0]), float(P['A'][1])], 'x_axis': [float(ex[0]), float(ex[1])],
            'rotation_deg': math.degrees(math.atan2(ex[1], ex[0])),
            'measured_size_mm': [round(width, 2), round(height, 2)], 'skew_deg': round(skew, 3),
            'c_corner_error_mm': round(c_err, 2)}


def paper_to_base(ws, u, v):
    """Paper (u, v) [mm] → base (x, y) [mm]."""
    o, ex = ws['workspace']['origin'], ws['workspace']['x_axis']
    return o[0] + u * ex[0] - v * ex[1], o[1] + u * ex[1] + v * ex[0]


def surface_z(ws, x, y):
    p = ws['workspace']['plane']
    return p['a'] * x + p['b'] * y + p['c']


def pen_z(ws, x, y, depth):
    """TCP z for pressing `depth` mm (from the first-ink height) at base (x, y)."""
    return surface_z(ws, x, y) - (ws.get('pen_zero') or {}).get('offset_mm', 0.0) - depth


def check_workspace(ws_section, expected_size=None, max_rms=0.3, max_c_err=3.0):
    """Human-readable warnings for a freshly measured workspace section."""
    w = []
    if ws_section['plane']['rms_mm'] > max_rms:
        w.append(f"평면 잔차 RMS {ws_section['plane']['rms_mm']:.2f} mm > {max_rms}: 종이가 뜨거나 맞춤이 흔들림 → 다시 측정")
    if ws_section['c_corner_error_mm'] > max_c_err:
        w.append(f"C 모서리가 직사각형 가정에서 {ws_section['c_corner_error_mm']} mm 벗어남: 모서리 위치 확인")
    if expected_size:
        dw = abs(ws_section['measured_size_mm'][0] - expected_size[0])
        dh = abs(ws_section['measured_size_mm'][1] - expected_size[1])
        if max(dw, dh) > 3:
            w.append(f"잰 크기 {ws_section['measured_size_mm']} ≠ 설정 {expected_size} (3 mm 넘게 다름)")
    tilt = math.degrees(math.atan(math.hypot(ws_section['plane']['a'], ws_section['plane']['b'])))
    if tilt > 1.0:
        w.append(f'작업면 기울기 {tilt:.2f}° > 1°: 판이 기울었는지 확인 (보정은 되지만 붓 수직이 틀어짐)')
    return w


# ---------- file ----------
def empty_workspace():
    return {'version': 0, 'updated': None,
            'tcp': {'name': None, 'length_mm': None, 'measured': None,
                    'remeasure_when': '홀더를 바꾸거나 붓펜을 다시 끼웠을 때'},
            'workspace': None,
            'pen_zero': None,
            'remeasure': {'tcp': '홀더 교체·붓펜 재장착 → tcp 다음 zero',
                          'workspace': '판·종이를 옮겼을 때 → workspace (+ zero)',
                          'pen_zero': '붓펜 교체, 잉크 상태 변화 → zero만',
                          'poses': '거치대·판 위치를 옮겼을 때 → pose NAME (paper_pick은 판과 같이 움직임)'}}


def load(path):
    path = Path(path)
    return json.loads(path.read_text()) if path.exists() else empty_workspace()


def save(path, ws, history_dir=None):
    """Write workspace.json; the previous file is kept in history_dir with its timestamp."""
    path = Path(path)
    if path.exists() and history_dir is not None:
        hist = Path(history_dir)
        hist.mkdir(parents=True, exist_ok=True)
        old = json.loads(path.read_text())
        stamp = (old.get('updated') or time.strftime('%Y-%m-%dT%H:%M:%S')).replace(':', '')
        shutil.copy(path, hist / f'workspace_v{old.get("version", 0)}_{stamp}.json')
    ws['version'] = int(ws.get('version', 0)) + 1
    ws['updated'] = time.strftime('%Y-%m-%dT%H:%M:%S')
    path.write_text(json.dumps(ws, indent=1, ensure_ascii=False))
    return path
