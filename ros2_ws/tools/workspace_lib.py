"""Work-area calibration: pure math + workspace.json load/save (no ROS; tested in tests/).

Paper frame (u, v) [mm]: looking at the paper the way the text is written, the origin is the paper's
bottom-left corner, u runs right, v runs up. The paper is assumed parallel to the robot x/y axes;
which robot axis is "right" and which is "down" on the paper is set once in robot.yaml (paper.right_axis, down_axis).
xy is fixed by one hand-aligned point, the ANCHOR = the top-left margin point (margin mm right of and below the
paper's top-left corner), + the known paper size. The four margin corners and the centre are the named points
(TL, BL, BR, TR, C); the robot probes their heights itself and stores them for other scripts (`point(ws, 'TL')`).
Heights: one TCP for everything (robot.yaml robot.tcp = the gripper fingertips, GripperDA_v1). `plane` is the z
where the fingertips touch; the pen tip hangs `pen.length_mm` below the fingertips (calibrate.py pen) — valid only
because the pen always hangs straight down (tilted grip of robot.yaml tilt_grip — only the gripper is tilted; setup_grip puts the
grip's length, pen.tilt.length_mm, into pen.length_mm of the copy it returns). `pen_zero.offset_mm` is the extra press
until ink appears; depth is measured from there, positive downward. pen_z() returns the TCP (fingertip) z.
"""
from __future__ import annotations

import copy
import json
import os
import math
import shutil
import time
from pathlib import Path

import numpy as np

AXES = {'+x': (1.0, 0.0), '-x': (-1.0, 0.0), '+y': (0.0, 1.0), '-y': (0.0, -1.0)}
PROBE_NAMES = {'TL': '왼쪽 위', 'BL': '왼쪽 아래', 'BR': '오른쪽 아래', 'TR': '오른쪽 위', 'C': '가운데'}
PROBE_SETS = {5: ('TL', 'BL', 'BR', 'TR', 'C'), 4: ('TL', 'BL', 'BR', 'TR'), 3: ('TL', 'BL', 'BR'), 1: ('C',)}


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


def frame_from_top_left(top_left_xy, size_mm, right_axis, down_axis):
    """Paper frame from the hand-aligned top-left corner, the paper size and the axis mapping."""
    if right_axis not in AXES or down_axis not in AXES:
        raise ValueError(f'axis must be one of {list(AXES)}')
    ex, dn = np.array(AXES[right_axis]), np.array(AXES[down_axis])
    if abs(ex @ dn) > 1e-9:
        raise ValueError('right_axis and down_axis must be perpendicular (one x, one y)')
    w, h = size_mm
    origin = np.asarray(top_left_xy, float) + h * dn          # bottom-left corner
    ey = -dn
    if ex[0] * ey[1] - ex[1] * ey[0] < 0:
        raise ValueError('right/down 방향이 거울상: 위에서 볼 때 종이의 "위"는 "오른쪽"에서 반시계 90°여야 함 '
                         '(예: right=+x면 down=-y, right=+y면 down=+x) — robot.yaml paper 확인')
    return {'origin': [float(origin[0]), float(origin[1])], 'x_axis': [float(ex[0]), float(ex[1])],
            'rotation_deg': math.degrees(math.atan2(ex[1], ex[0])), 'size_mm': [float(w), float(h)],
            'top_left_xy': [float(top_left_xy[0]), float(top_left_xy[1])],
            'right_axis': right_axis, 'down_axis': down_axis}


def frame_from_anchor(anchor_xy, size_mm, inset, right_axis, down_axis):
    """Paper frame from the hand-taught anchor point, `inset` mm right of and below the paper's top-left corner.
    margin_mm defaults to the same value; callers may set a different probe/writing margin afterwards."""
    ex, dn = np.array(AXES[right_axis]), np.array(AXES[down_axis])
    corner = np.asarray(anchor_xy, float) - inset * ex - inset * dn
    f = frame_from_top_left(corner, size_mm, right_axis, down_axis)
    f['anchor_xy'] = [float(anchor_xy[0]), float(anchor_xy[1])]
    f['anchor_inset_mm'] = float(inset)
    f['margin_mm'] = float(inset)
    return f


def named_points(ws):
    """{name: {'uv': [u, v], 'xyz': [x, y, surface z]}} for TL, BL, BR, TR, C (margin corners + centre)."""
    w = ws['workspace']
    out = {}
    for n, u, v in probe_uv(w['size_mm'], w['margin_mm'], PROBE_SETS[5]):
        x, y = paper_to_base(ws, u, v)
        out[n] = {'uv': [float(u), float(v)], 'xyz': [round(x, 3), round(y, 3), round(surface_z(ws, x, y), 3)]}
    return out


def point(ws, name):
    """Base (x, y, surface z) of a named point: TL, BL, BR, TR (margin corners) or C (centre)."""
    return ws['workspace']['points'][name]['xyz']


def probe_uv(size_mm, inset, names):
    """Paper coordinates of the probe points `inset` mm inside the corners (+ centre)."""
    w, h = size_mm
    uv = {'TL': (inset, h - inset), 'BL': (inset, inset), 'BR': (w - inset, inset), 'TR': (w - inset, h - inset),
          'C': (w / 2, h / 2)}
    return [(n, *uv[n]) for n in names]


def tool_tilt(abc):
    """Doosan A B C (ZYZ Euler, deg) → (tilt, twist) [deg] relative to pointing straight down ([0, 180, 0]).

    tilt: angle between the tool z axis and base −Z. Tool z = (cos A sin B, sin A sin B, cos B), so tilt = acos(−cos B).
    twist: rotation about the vertical. At B = 180 only A − C matters (Rz(A)·Ry(180)·Rz(C) = Rz(A − C)·Ry(180)).
    Example: pendant (47.96, −176.97, 47.23) → tilt 3.03°, twist 0.73°.
    """
    a, b, c = (math.radians(v) for v in abc[:3])
    tilt = math.degrees(math.acos(max(-1.0, min(1.0, -math.cos(b)))))
    twist = (math.degrees(a - c) + 180.0) % 360.0 - 180.0
    return tilt, twist


def tcp_pose(spec):
    """robot.yaml tcps entry → flange-frame TCP [x, y, z, rx, ry, rz] (or the explicit `pos`).
    Only for a controller that lacks the pendant TCP (emulator in `sodvir`)."""
    if 'pos' in spec:
        return [float(v) for v in spec['pos']]
    if spec.get('tip_closed_mm') is None:
        raise ValueError('tip_closed_mm 미입력: robot.yaml tcps에 닫은 손끝 길이를 채우세요')
    x, y = spec.get('xy_mm', [0, 0])
    return [float(x), float(y), float(spec['tip_closed_mm']) + float(spec.get('spacer_mm', 0)), 0.0, 0.0, 0.0]


def paper_to_base(ws, u, v):
    """Paper (u, v) [mm] → base (x, y) [mm]."""
    o, ex = ws['workspace']['origin'], ws['workspace']['x_axis']
    return o[0] + u * ex[0] - v * ex[1], o[1] + u * ex[1] + v * ex[0]


def base_to_paper(ws, x, y):
    """Base (x, y) [mm] → paper (u, v) [mm] (inverse of paper_to_base; x_axis is a unit vector)."""
    o, ex = ws['workspace']['origin'], ws['workspace']['x_axis']
    dx, dy = x - o[0], y - o[1]
    return dx * ex[0] + dy * ex[1], -dx * ex[1] + dy * ex[0]


def writing_area(ws):
    """(u0, v0, u1, v1) of the writing area = paper minus margin_mm on every side. The margin is never inked
    (2026-12-15: margin 20 → 25 mm, write_text refuses before moving if any ink would reach it)."""
    w = ws['workspace']
    m, (pw, ph) = float(w['margin_mm']), w['size_mm']
    return m, m, pw - m, ph - m


MARK_INSET_MM = 0.75   # 기준 표식 ㄱ자 꼭짓점: 쓰기 영역 꼭짓점에서 이만큼 안쪽 (표식 먹 반폭 약 0.5 mm + 여유 → 여백에 안 닿음)


def surface_z(ws, x, y):
    p = ws['workspace']['plane']
    return p['a'] * x + p['b'] * y + p['c']


def pen_length(ws):
    """Fingertips (TCP) → pen tip [mm], from calibrate.py pen. Missing → stop: without it the fingertips would
    be sent to the paper and the pen driven ~95 mm into it."""
    v = (ws.get('pen') or {}).get('length_mm')
    if v is None:
        raise ValueError('붓펜 길이 미입력: calibrate.py pen --length <그리퍼 손끝→붓 끝 mm>')
    return float(v)


def zyz(a, b, c):
    """Doosan A B C (ZYZ Euler, deg) → 3×3 rotation matrix."""
    a, b, c = (math.radians(v) for v in (a, b, c))
    def rz(t):
        return np.array([[math.cos(t), -math.sin(t), 0.0], [math.sin(t), math.cos(t), 0.0], [0.0, 0.0, 1.0]])
    def ry(t):
        return np.array([[math.cos(t), 0.0, math.sin(t)], [0.0, 1.0, 0.0], [-math.sin(t), 0.0, math.cos(t)]])
    return rz(a) @ ry(b) @ rz(c)


def ori_diff(abc1, abc2):
    """Angle [deg] of the rotation between two A B C orientations (0 = same orientation)."""
    r = zyz(*abc1).T @ zyz(*abc2)
    return math.degrees(math.acos(max(-1.0, min(1.0, (float(np.trace(r)) - 1.0) / 2.0))))


def tilted(ori, tol_deg=1.0):
    """True if the tool is not straight down (A B C differs from 0 180 0 by more than tol_deg)."""
    return ori_diff(ori, (0.0, 180.0, 0.0)) > tol_deg


def home_pen_candidates(home, step_deg):
    """Home joints with ONE wrist joint (J4, J5 or J6) turned by ±step_deg → list of joint lists."""
    out = []
    for j in (3, 4, 5):
        for d in (step_deg, -step_deg):
            q = [float(v) for v in home]
            q[j] += d
            out.append(q)
    return out


def pick_home_pen(cands, poses, ori, tol_deg=3.0):
    """Choose the candidate whose fkin pose (x y z A B C) has the orientation closest to ori (the grip).
    → (joints, diff deg), or (None, best diff) if even the best is more than tol_deg off."""
    best = min(zip(cands, poses), key=lambda cp: ori_diff(cp[1][3:6], ori))
    d = ori_diff(best[1][3:6], ori)
    return (best[0], d) if d <= tol_deg else (None, d)


def home_joints(rcfg, ori, fkin, cache):
    """Home joints for a robot that moves with orientation ori (2026-12-15, 붓펜 쥔 홈).
    Straight-down ori, or robot.home_pen_posj null → robot.home_posj (as before).
    Tilted ori (tilted grip, the pen is held or about to be): robot.home_pen_posj = [6 joints] → that,
    'auto' → home with one wrist joint turned by the tilt, chosen by fkin (q → [x y z A B C]) so its orientation
    matches ori within 3°; none matches → home_posj with a warning. Why: going home with the plain home turns the
    wrist 30° with the pen in the fingers and back again before writing.
    cache: dict kept by the caller (fkin is asked once per ori). → (joints, note or '')."""
    home = [float(v) for v in rcfg['home_posj']]
    hp = rcfg.get('home_pen_posj')
    if hp is None or not tilted(ori):
        return home, ''
    if isinstance(hp, (list, tuple)):
        return [float(v) for v in hp], ''
    if hp != 'auto':
        raise ValueError(f"robot.home_pen_posj: 'auto', 관절 6개 목록, null 중 하나여야 함 (지금 {hp!r})")
    key = tuple(round(float(v), 3) for v in ori)
    if key not in cache:
        step = ori_diff(ori, (0.0, 180.0, 0.0))
        cands = home_pen_candidates(home, round(step, 3))
        q, d = pick_home_pen(cands, [list(fkin(c)) for c in cands], ori)
        note = (f'붓펜 쥔 홈 {q} (홈에서 관절 하나만 {step:g}° — 잡는 자세 {list(ori)}와 {d:.1f}° 차이)' if q else
                f'경고: 붓펜 쥔 홈 후보가 잡는 자세 {list(ori)}와 {d:.1f}° 넘게 달라 기존 홈 {home}을 씀')
        cache[key] = (q or home, note)
        return cache[key]
    return cache[key][0], ''


def grip(cfg, tilt=None, grip_z=None):
    """How the pen is held: always the tilted grip (robot.yaml tilt_grip; 12/15 standard, the old straight-down
    grip option was removed 12/18 so there is only one way).
    → {'mode': 'tilt', 'tilt': deg, 'ori': [A, B, C], 'grip_z': fingertip z at the holder}.
    tilt: gripper turned about the finger-closing axis (A 90, B 180 − tilt, C 90, no twist); the pen still hangs
    straight down, so tip heights are computed as before and only the length below the fingertips changes."""
    tg = cfg.get('tilt_grip') or {}
    tilt = float(tg.get('tilt_deg', 30.0) if tilt is None else tilt)
    if not 0.0 < tilt <= 45.0:
        raise ValueError(f'기울기 {tilt}°: 0~45° 사이여야 함')
    gz = float(tg.get('grip_z_mm', 105.87)) if grip_z is None else float(grip_z)
    return {'mode': 'tilt', 'tilt': tilt, 'ori': [90.0, 180.0 - tilt, 90.0], 'grip_z': gz}


def ref_length(ws):
    """Raw workspace.json pen.length_mm: fingertips → pen tip measured 12/12 with the pen held straight at
    poses.pen_holder z. Not a way of holding the pen any more — only geometry: the holder tip height (computed
    tilted length when pen.tilt is not measured) and the upper bound for the tilted length."""
    return pen_length(ws)


def holder_tip_z(ws):
    """Height of the capped pen's tip in the holder = poses.pen_holder z − pen.length_mm (ref_length)."""
    hp = (ws.get('poses') or {}).get('pen_holder')
    if not hp:
        raise ValueError('workspace.json에 poses.pen_holder 없음: calibrate.py pose pen_holder 먼저')
    return float(hp['posx'][2]) - ref_length(ws)


def grip_length(ws, g, min_len=20.0):
    """→ (fingertips → pen tip [mm] for grip g, source). Tilted grip: the length measured with that grip
    (pen.tilt, calibrate.py pen --touch while holding it tilted) when its tilt and grip z match, otherwise
    computed = grip z − holder tip z (not measured: 'computed'). Refuses lengths outside min_len … ref_length."""
    t = (ws.get('pen') or {}).get('tilt') or {}
    if (t.get('length_mm') is not None and abs(float(t.get('tilt_deg', -1)) - g['tilt']) < 0.05
            and abs(float(t.get('grip_z_mm', -1e9)) - g['grip_z']) < 0.05):
        L, src = float(t['length_mm']), 'measured'
    else:
        L, src = g['grip_z'] - holder_tip_z(ws), 'computed'
    if not min_len <= L <= ref_length(ws) + 1e-6:
        raise ValueError(f'기울여 잡은 손끝 아래 붓펜 {L:.1f} mm: {min_len:g} ~ 붓펜 전체 길이 {ref_length(ws):.1f} mm 사이여야 함')
    return L, src


def with_grip(ws, g):
    """Copy of ws whose pen.length_mm is the length for grip g (pen_z then works unchanged) → (ws, length, source)."""
    L, src = grip_length(ws, g)
    return {**ws, 'pen': {**(ws.get('pen') or {}), 'length_mm': L}}, L, src


def zero_matches(ws, g):
    """True when pen_zero was measured with this grip (old records: no 'grip' or 'vertical' = the removed straight grip)."""
    pz = ws.get('pen_zero') or {}
    return (pz.get('grip') or 'vertical') == g['mode']


def setup_grip(ws, cfg, tilt=None, grip_z=None, length=None):
    """For scripts that move while HOLDING the pen (write_text, draw_lines, calibrate zero):
    → (ws with the grip's pen length, grip dict, length, message lines). length overrides the length.
    Messages warn when the length is only computed or pen_zero was measured with another grip (old records)."""
    g = grip(cfg, tilt, grip_z)
    if length is not None:
        if not 20.0 <= length <= ref_length(ws) + 1e-6:
            raise ValueError(f'손끝 아래 붓펜 {length:.1f} mm: 20 ~ {ref_length(ws):.1f} mm 사이여야 함')
        L, src = float(length), 'given'
    else:
        L, src = grip_length(ws, g)
    out = {**ws, 'pen': {**(ws.get('pen') or {}), 'length_mm': L}}
    how = {'measured': '기울여 잡고 잰 값', 'given': '직접 준 값',
           'computed': f"계산값 = 잡는 손끝 z {g['grip_z']:.2f} − 거치대 붓 끝 {holder_tip_z(ws):.1f}"}[src]
    msg = [f"기울여 잡은 붓펜: 기울기 {g['tilt']:g}° (A B C = {g['ori']}), 손끝 아래 붓펜 {L:.1f} mm ({how})"]
    if src == 'computed':
        msg.append('경고: 기울여 잡은 붓펜 길이를 아직 안 잼 → calibrate.py pen --touch → zero (기울여 잡은 채로)')
    if ws.get('pen_zero') and not zero_matches(ws, g):
        msg.append(f"경고: 0점(pen_zero)은 기울여 잡기가 아닌 예전 방식({ws['pen_zero'].get('grip') or 'vertical'})으로 잰 값"
                   ' → 기울여 잡은 채로 calibrate.py zero 다시 권장')
    return out, g, L, msg


def pen_z(ws, x, y, depth):
    """TCP (gripper fingertip) z that puts the pen tip `depth` mm below the first-ink height at base (x, y).
    = plane − press + pen length. Refuses to go deeper than pen_zero.max_press_mm below the probed plane
    (stiff pen grinds beyond it)."""
    pz = ws.get('pen_zero') or {}
    press = pz.get('offset_mm', 0.0) + depth
    lim = pz.get('max_press_mm')
    if lim is not None and press > lim + 1e-9:
        raise ValueError(f'누름 {press:.2f} mm > 한계 {lim} mm (평면 기준): 깊이를 줄이세요')
    return surface_z(ws, x, y) - press + pen_length(ws)


def zero_offsets(lo, hi, step):
    """Zero-line offsets lo, lo+step, ... up to hi (inclusive), thin → thick. E.g. -0.2, 0.2, 0.1 → [-0.2, -0.1, 0.0, 0.1, 0.2]."""
    if step <= 0 or hi < lo:
        raise ValueError(f'구간 {lo}~{hi} mm, 간격 {step} mm가 올바르지 않음')
    n = int(math.floor((hi - lo) / step + 1e-6))
    return [round(lo + step * i, 3) for i in range(n + 1)]


def zero_slots(size_mm, margin, pitch, line, n, start=0):
    """Where zero lines go on the paper: (row, col, u, v_top) for n lines, left → right from the top-left margin,
    wrapping to the next row; `start` skips slots already used on this sheet. Too many → ValueError."""
    w, h = size_mm
    per_row = int((w - 2 * margin) // pitch) + 1
    rows = int((h - 2 * margin - line) // (line + 10)) + 1
    if start + n > per_row * rows:
        raise ValueError(f'선 {n}개(+{start}칸)가 종이 한 장({rows}줄 × {per_row}칸 = {per_row * rows})에 안 들어감: '
                         f'--range를 좁히거나 --step을 키우세요 (새 종이면 --col 0)')
    out = []
    for k in range(start, start + n):
        r, c = divmod(k, per_row)
        out.append((r, c, margin + c * pitch, h - margin - r * (line + 10)))
    return out


def heights_to_plane(probes, old_plane=None):
    """probes: {name: (x, y, z)} → plane. With one point, keep the old tilt and only shift the height."""
    pts = list(probes.values())
    if len(pts) >= 3:
        return fit_plane(pts)
    if old_plane is None:
        raise ValueError('one-point update needs a previous plane (measure 3 or 5 points first)')
    x, y, z = pts[0]
    c = z - old_plane['a'] * x - old_plane['b'] * y
    return {**old_plane, 'c': float(c), 'shift_mm': float(c - old_plane['c'])}


def center_deviation(plane, probes):
    """How far the centre probe lies from the plane through the corner probes (flatness check)."""
    corners = {k: v for k, v in probes.items() if k != 'C'}
    if 'C' not in probes or len(corners) < 3:
        return None
    p = fit_plane(list(corners.values()))
    x, y, z = probes['C']
    return float(z - (p['a'] * x + p['b'] * y + p['c']))


def check_workspace(sec, max_rms=0.3, max_center=0.2, max_tilt_deg=1.0):
    """Human-readable warnings for a freshly measured workspace section."""
    w, p = [], sec['plane']
    if p.get('rms_mm', 0) > max_rms:
        w.append(f"평면 잔차 RMS {p['rms_mm']:.2f} mm > {max_rms}: 한 점이 잘못 찍혔거나 종이가 뜸 → 다시 측정")
    cd = sec.get('center_dev_mm')
    if cd is not None and abs(cd) > max_center:
        w.append(f'가운데가 모서리 평면에서 {cd:+.2f} mm 벗어남 (> {max_center}): 판이 휘었거나 종이가 뜸')
    tilt = math.degrees(math.atan(math.hypot(p['a'], p['b'])))
    if tilt > max_tilt_deg:
        w.append(f'작업면 기울기 {tilt:.2f}° > {max_tilt_deg}°: 판이 기울었는지 확인 (보정은 되지만 붓 수직이 틀어짐)')
    return w


# ---------- file ----------
def empty_workspace():
    return {'version': 0, 'updated': None,
            'pen': {'length_mm': None, 'measured': None},
            'workspace': None,
            'pen_zero': None,
            'remeasure': {'pen': '붓펜 교체·잡는 위치 변경 → pen 다음 zero',
                          'workspace': '판·종이 위치를 옮겼을 때 → workspace (높이만이면 --heights 1)',
                          'pen_zero': '붓펜을 다시 집었거나 교체, 잉크 상태 변화 → zero만',
                          'poses': '거치대·판 위치를 옮겼을 때 → pose NAME (paper_pick은 판과 같이 움직임)'}}


# ───────── 붓펜 종류 (12/18): 굵은 붓펜·얇은 붓펜마다 길이·0점·측정표를 따로 두고 바꿔 끼움 ─────────
# 지금 쓰는 값은 예전처럼 pen.tilt·pen_zero (모든 코드가 여기를 읽음). pens.<종류>는 그 붓펜의 저장본,
# pen_type은 지금 꽂힌 붓펜. 저장할 때마다 지금 값을 그 종류의 저장본에도 적는다 (save).
PEN_TYPES = {'thick': '굵은 붓펜', 'thin': '얇은 붓펜'}


def pen_type(ws):
    return (ws or {}).get('pen_type') or 'thick'


def remember_pen(ws):
    """지금 값(pen.tilt·pen_zero) → pens.<지금 종류>. 측정표 경로(lut)는 그대로 둔다."""
    tilt, pz = (ws.get('pen') or {}).get('tilt'), ws.get('pen_zero')
    if not tilt and not pz:
        return
    prof = ws.setdefault('pens', {}).setdefault(pen_type(ws), {})
    if tilt:
        prof['tilt'] = copy.deepcopy(tilt)
    if pz:
        prof['pen_zero'] = copy.deepcopy(pz)


def use_pen(ws, kind):
    """붓펜 종류 바꾸기: 지금 값을 지금 종류에 남기고, 새 종류의 저장본을 지금 값으로. → 안내 문장 목록"""
    if kind not in PEN_TYPES:
        raise ValueError(f'붓펜 종류는 {", ".join(PEN_TYPES)} (받은 값 {kind!r})')
    remember_pen(ws)
    prof = ws.setdefault('pens', {}).get(kind) or {}
    ws['pen_type'] = kind
    msgs = [f'붓펜 종류: {PEN_TYPES[kind]}']
    if prof.get('tilt'):
        ws.setdefault('pen', {})['tilt'] = copy.deepcopy(prof['tilt'])
        msgs.append(f"길이 {prof['tilt']['length_mm']} mm (측정 {prof['tilt'].get('measured', '-')})")
    else:
        msgs.append('이 붓펜 길이는 아직 안 잼 → 지금 길이를 그대로 씀, calibrate.py pen --touch 권장')
    if prof.get('pen_zero'):
        ws['pen_zero'] = copy.deepcopy(prof['pen_zero'])
        msgs.append(f"0점 {prof['pen_zero']['offset_mm']:+.2f} mm (측정 {prof['pen_zero'].get('measured', '-')})")
    else:
        msgs.append('이 붓펜 0점은 아직 안 잼 → 붓펜 교체 점검 또는 calibrate.py zero')
    msgs.append(f"측정표 {prof.get('lut') or '기본 (robot.yaml writing.lut)'}")
    return msgs


def lut_path(cfg, ws):
    """지금 붓펜의 깊이↔굵기 측정표 경로: pens.<종류>.lut가 있으면 그것, 없으면 robot.yaml writing.lut"""
    p = (((ws or {}).get('pens') or {}).get(pen_type(ws)) or {}).get('lut')
    return p or (cfg.get('writing') or {}).get('lut')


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
    remember_pen(ws)
    ws['version'] = int(ws.get('version', 0)) + 1
    ws['updated'] = time.strftime('%Y-%m-%dT%H:%M:%S')
    # 임시 파일에 쓰고 바꿔치기: 로봇 노드가 글씨마다 이 파일을 읽으므로 반쯤 쓰인 파일을 읽지 않게 (12/15 QA)
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(json.dumps(ws, indent=1, ensure_ascii=False))
    os.replace(tmp, path)
    return path
