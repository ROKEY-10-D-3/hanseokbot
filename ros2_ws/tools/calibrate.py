"""Work-area calibration → ros2_ws/config/workspace.json (previous versions kept in config/history/).

xy once, heights by the robot: hold the gripper vertically over the TL margin point (15 mm right of and
below the paper's top-left corner), lower it to 5-10 mm above the paper, press Enter. With the paper size the
robot computes the other margin corners + the centre, travels there and finds the surface with force/compliance
control. The five points are saved in workspace.json (`workspace.points`) for other scripts.

  show                         현재 값, 측정 시각, 다시 잴 조건
  tcp --name N --length L      티치펜던트에 등록한 붓펜 TCP 이름·길이 기록 (로봇 불필요)
  anchor [X Y Z A B C]         기준점 TL 자세를 한 번 저장 (인자 없으면 현재 로봇 자세)
  workspace                    저장된 기준점으로 5점 높이 자동 측정 (기준점 없으면 손으로 잡기)
      --heights N              저장된 xy 그대로 높이만 다시: N=1(가운데, 기울기 유지) / 3 / 4 / 5
      --anchor X Y Z A B C     손으로 잡는 대신 기준점 TL 자세 직접 입력 (티치펜던트 값, Z는 시작 높이)
      --plan                   로봇 없이 찍을 점만 출력
      --ask                    확인마다 Enter 대기 (기본은 연속 진행)
  check                        기준점 5곳을 평면 위 2 mm에 띄워 지나감 → 간격이 고른지 눈으로 확인
  zero                         붓펜을 집은 뒤: 위에서부터 1 mm씩 내려가며 짧은 선 → 먹 묻으면 y → 0.2 mm 세밀 → 입력
      --coarse / --fine C / --set V   묻지 않고 단계별로: 거친 선 전부 → C 구간 세밀 → 읽은 값 저장
  pose NAME                    로봇을 그 자세로 옮겨 놓고 Enter → 자세 저장 (pen_holder, paper_pick, handover)
  pose NAME X Y Z A B C        펜던트 값을 직접 넣어 저장 (A B C는 0 180 0으로 바뀜). TCP는 로봇에서 읽을 때와 같아야 함
                               (pen_holder = pen_station.tcp GripperDA_v1, 그 밖 = robot.tcp). 로봇에서 읽는 쪽을 권장

Heights are measured with the gripper fingertips at a fixed width (robot.yaml probe_grip_width_mm, probe_tcp) before the pen is picked up;
the TCP length difference and the pen's grip position are absorbed by `zero`.
Run after `sod` and a bringup (`sodvir` first, then `sodreal`):  python3 ros2_ws/tools/calibrate.py workspace
"""
from __future__ import annotations

import argparse
import math
import sys
import time
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import workspace_lib as W  # noqa: E402

CONFIG = HERE.parent / 'config'
FRAME_KEYS = ('origin', 'x_axis', 'rotation_deg', 'size_mm', 'top_left_xy', 'right_axis', 'down_axis',
              'anchor_xy', 'margin_mm')


def connect(cfg, tcp=None):
    from dsr_robot import Robot
    return Robot(cfg['robot'], 'hanseokbot_calibrate', tcp=tcp, tcps=cfg.get('tcps'))


def cmd_show(ws, cfg):
    print(f"workspace.json v{ws.get('version')} (갱신 {ws.get('updated')})")
    t = ws.get('tcp') or {}
    print(f"- tcp(붓펜): {t.get('name')} 길이 {t.get('length_mm')} mm (측정 {t.get('measured')})")
    w = ws.get('workspace')
    if w:
        p = w['plane']
        tilt = math.degrees(math.atan(math.hypot(p['a'], p['b'])))
        print(f"- workspace: 기준점 TL {w['anchor_xy']} (여백 {w['margin_mm']:g} mm), 종이 {w['size_mm']} mm (오른쪽 {w['right_axis']}, "
              f"아래 {w['down_axis']}), xy 측정 {w.get('xy_measured')}")
        print(f"  높이: 기울기 {tilt:.2f}°, 가운데 편차 {w.get('center_dev_mm')} mm, "
              f"{len(w['probes'])}점 ({w['probe_tcp']}, 그리퍼 폭 {w.get('probe_grip_width_mm')} mm), 측정 {w['heights_measured']}")
    else:
        print('- workspace: 미측정 → calibrate.py workspace')
    z = ws.get('pen_zero')
    if z:
        print(f"- pen_zero: {z['offset_mm']} mm (측정 {z['measured']}){' ← 다시 재야 함' if z.get('stale') else ''}")
    else:
        print('- pen_zero: 미측정 → 붓펜을 집고 calibrate.py zero')
    for n, v in (ws.get('poses') or {}).items():
        print(f"- pose {n}: {[round(x, 1) for x in v['posx']]} (측정 {v['measured']})")
    missing = [n for n in cfg.get('poses', {}) if n not in (ws.get('poses') or {})]
    if missing:
        print(f"- 아직 안 가르친 pose: {', '.join(missing)} → calibrate.py pose NAME")
    print('다시 잴 조건:')
    for k, v in ws['remeasure'].items():
        print(f'  {k}: {v}')


def cmd_tcp(ws, a):
    ws['tcp'] = {'name': a.name, 'length_mm': a.length, 'measured': time.strftime('%Y-%m-%d %H:%M')}
    if ws.get('pen_zero'):
        ws['pen_zero']['stale'] = True
        print('주의: 붓펜 TCP가 바뀌었으니 zero를 다시 재세요')
    return True


def cmd_workspace(ws, cfg, a):
    pc, rc = cfg['paper'], cfg['robot']
    probe_tcp, safe = rc.get('probe_tcp') or rc['tcp'], rc['safe_height']
    n = a.heights or 5
    if n not in W.PROBE_SETS:
        raise SystemExit(f'--heights 는 {sorted(W.PROBE_SETS)} 중 하나')
    if a.anchor and len(a.anchor) not in (2, 6):
        raise SystemExit('--anchor 는 X Y 또는 X Y Z A B C')
    old = ws.get('workspace')
    anchor_pose = None
    if a.heights:                                   # reuse the stored xy frame
        if not old:
            raise SystemExit('저장된 workspace가 없음: 먼저 calibrate.py workspace (처음 측정)')
        frame = {k: old[k] for k in FRAME_KEYS}
        anchor_pose = old.get('anchor_pose')
    elif a.anchor or ws.get('anchor'):
        if not a.anchor:
            st = ws['anchor']
            if st['margin_mm'] != pc['margin_mm']:
                raise SystemExit(f"저장된 기준점은 여백 {st['margin_mm']} mm 기준, 지금 설정은 {pc['margin_mm']} mm: anchor 다시 저장")
            a.anchor = st['pose']
        anchor_pose = list(a.anchor) if len(a.anchor) == 6 else None
        frame = W.frame_from_anchor(a.anchor[:2], pc['size_mm'], pc['margin_mm'], pc['right_axis'], pc['down_axis'])
    elif a.plan:
        raise SystemExit('--plan 은 --anchor X Y (또는 --heights) 가 필요')
    else:
        frame = None
    robot = None if a.plan else connect(cfg, tcp=probe_tcp)
    if robot:
        robot.home()                                    # every test run starts and ends at home
    probes, log = {}, {}
    try:
        if robot:
            print(f'TCP {probe_tcp} (그리퍼 손끝). 붓펜은 아직 집지 않습니다.')
            gw = rc['probe_grip_width_mm']
            ask(a, f"그리퍼가 {'완전히 닫혔는지' if gw == 0 else f'폭 {gw} mm인지'} 확인 후 Enter (폭에 따라 손끝 높이가 달라짐): ")
        if frame is None:
            print(f"기준점 TL: 종이 왼쪽 위 모서리에서 오른쪽·아래로 각 {pc['margin_mm']:g} mm인 곳.")
            input('그리퍼를 수직으로 세워 TL 위로 옮기고, 종이 위 5~10 mm까지 내린 뒤 Enter: ')
            anchor_pose = fix_orientation(robot.pose(), cfg)
            print('    기준점 자세 (x y z rx ry rz):', [round(v, 2) for v in anchor_pose])
            frame = W.frame_from_anchor(anchor_pose[:2], pc['size_mm'], pc['margin_mm'], pc['right_axis'],
                                        pc['down_axis'])
        elif robot and not old:
            ask(a, f'로봇이 기준점 {[round(v, 1) for v in frame["anchor_xy"]]} 위로 움직입니다. 경로가 비었는지 보고 Enter: ')
        tmp = {'workspace': frame}
        for name, u, v in W.probe_uv(frame['size_mm'], pc['margin_mm'], W.PROBE_SETS[n]):
            x, y = W.paper_to_base(tmp, u, v)
            print(f'{name} {W.PROBE_NAMES[name]}: 종이 ({u:g}, {v:g}) mm → 로봇 ({x:.1f}, {y:.1f})')
            if robot is None:
                continue
            app = cfg['touch']['approach_mm']
            if probes:                                                 # floor known from the previous point
                start_z = list(probes.values())[-1][2] + app
            elif old and a.heights:                                    # known plane from the last measurement
                start_z = W.surface_z({'workspace': old}, x, y) + app
            elif anchor_pose and len(anchor_pose) == 6:
                start_z = anchor_pose[2]                               # first point: the height set by hand at TL
            else:
                raise SystemExit('시작 높이를 모름: --anchor 에 Z까지(6개) 주거나 손으로 기준점을 잡으세요')
            cur = robot.current()
            if math.hypot(cur[0] - x, cur[1] - y) > 1.0:              # not already above this point
                air = start_z if probes else start_z + app            # first point: hand height + approach
                if cur[2] < air:
                    robot.line(cur[0], cur[1], air)                    # straight up first
                robot.travel(x, y, air)                                # movejx in the air
            robot.line(x, y, start_z)                                  # movel to the start height
            contact, info = robot.touch_down(cfg['touch'])             # force/compliance descent
            if not contact:
                raise SystemExit(f"중단: 접촉 못 찾음 ({info['reason']}) — 시작 높이·옆 장애물 확인 후 다시 실행")
            print(f"    z {contact[2]:.3f} (ΔFz {info['contact_dfz_n']:.2f} N)")
            probes[name], log[name] = contact, info
            robot.line(x, y, contact[2] + cfg['touch']['approach_mm'])
    finally:
        if robot is not None:
            robot.end()
    if a.plan:
        return False
    plane = W.heights_to_plane(probes, old['plane'] if (old and n == 1) else None)
    now = time.strftime('%Y-%m-%d %H:%M')
    sec = {**frame, 'plane': plane, 'anchor_pose': anchor_pose, 'probes': probes, 'margin_mm': pc['margin_mm'],
           'center_dev_mm': W.center_deviation(plane, probes), 'probe_tcp': probe_tcp,
           'probe_grip_width_mm': rc['probe_grip_width_mm'],
           'heights_measured': now, 'xy_measured': old.get('xy_measured') if a.heights else now,
           'touch': {'settings': cfg['touch'], 'log': log}}
    sec['points'] = W.named_points({'workspace': sec})
    p = plane
    print(f"평면 z = {p['a']:.5f}x + {p['b']:.5f}y + {p['c']:.3f}"
          + (f", 잔차 RMS {p['rms_mm']:.3f} mm" if n > 3 else '')
          + (f", 가운데 편차 {sec['center_dev_mm']:+.3f} mm" if sec['center_dev_mm'] is not None else '')
          + (f", 높이 변화 {p['shift_mm']:+.3f} mm" if 'shift_mm' in p else ''))
    for k, v in sec['points'].items():
        print(f"  {k} {W.PROBE_NAMES[k]}: {v['xyz']}")
    warns = W.check_workspace(sec)
    for w in warns:
        print('경고:', w)
    if warns and a.ask and input('경고가 있습니다. 그래도 저장할까요? [y/N] ').strip().lower() != 'y':
        return False
    ws['workspace'] = sec
    if ws.get('pen_zero'):
        ws['pen_zero']['stale'] = True
        print('참고: 높이를 다시 쟀으니 붓펜을 집은 뒤 zero도 다시 재세요')
    return True


def ask(a, msg):
    """Confirmation prompt; only with --ask (otherwise the message is printed and the run continues)."""
    if a.ask:
        input(msg)
    else:
        print(msg + '(건너뜀, --ask면 Enter 대기)')


def need_workspace(ws):
    if not ws.get('workspace'):
        raise SystemExit('workspace 미측정: 먼저 calibrate.py workspace')


def cmd_check(ws, cfg, a):
    need_workspace(ws)
    w = ws['workspace']
    robot = None if a.plan else connect(cfg, tcp=w.get('probe_tcp'))
    if robot:
        robot.home()                                    # every test run starts and ends at home
    safe = cfg['robot']['safe_height']
    try:
        for name, pt in w['points'].items():
            x, y, z = pt['xyz']
            z += 2.0
            print(f'{name} {W.PROBE_NAMES[name]}: ({x:.1f}, {y:.1f}) → 종이 위 2 mm (z {z:.2f})')
            if robot:
                robot.travel(x, y, z + safe)
                robot.line(x, y, z)
                input('  손끝과 종이 간격이 약 2 mm인지 보고 Enter: ')
                robot.line(x, y, z + safe)
    finally:
        if robot:
            robot.end()
    return False


def cmd_zero(ws, cfg, a):
    """Find where the pen starts to ink, relative to the probed plane.
    Coarse: from well above the paper, one short line per step going DOWN (thin → thick); you answer whether
    it inked, it stops at the first ink. Fine: 0.2 mm steps over the last coarse mm. Force guard stops early."""
    need_workspace(ws)
    w = ws['workspace']
    z, m, safe = cfg['zero'], w['margin_mm'], cfg['robot']['safe_height']
    if a.set is not None:                              # record the value read from the paper, no motion
        if a.set > z['max_press_mm']:
            raise SystemExit(f"0점 {a.set} mm가 누름 한계 {z['max_press_mm']} mm보다 깊음")
        ws['pen_zero'] = {'offset_mm': a.set, 'max_press_mm': z['max_press_mm'], 'measured': time.strftime('%Y-%m-%d %H:%M'),
                          'tcp_at_measure': cfg['robot']['tcp'], 'plane_from': w.get('probe_tcp')}
        print(f'pen_zero {a.set:+.2f} mm 저장')
        return True
    tmp = {**ws, 'pen_zero': None}                     # offsets relative to the touch plane
    robot = None if a.plan else connect(cfg)            # pen TCP (robot.yaml robot.tcp)
    if robot:
        robot.home()                                    # every test run starts and ends at home

    def draw(row, k, off):
        u, v0 = m + k * z['pitch_mm'], m + row * (z['line_mm'] + 10)
        (x0, y0), (x1, y1) = W.paper_to_base(ws, u, v0 + z['line_mm']), W.paper_to_base(ws, u, v0)
        z0, z1 = W.pen_z(tmp, x0, y0, off), W.pen_z(tmp, x1, y1, off)
        print(f'  {"거친" if row == 0 else "세밀"} {k + 1}번 offset {off:+.1f} mm (z {z0:.2f})')
        if robot is None:
            return False
        robot.travel(x0, y0, z0 + safe)
        f0 = robot.force()[2]
        robot.line(x0, y0, z0)
        dfz = abs(robot.force()[2] - f0)
        if dfz >= z['max_force_n']:                     # stiff pen pressed too hard: stop here
            robot.line(x0, y0, z0 + safe)
            print(f'    힘 {dfz:.1f} N ≥ {z["max_force_n"]} N → 여기서 멈춤 (이미 닿은 것으로 봄)')
            return True
        robot.line(x1, y1, z1, vel=z['speed'], acc=50)
        robot.line(x1, y1, z1 + safe)
        return False

    try:
        if robot:
            ask(a, f'붓펜을 집었는지 확인 후 Enter (TCP {robot.tcp}): ')
        c = z['coarse_start_mm']
        coarse = []
        while c <= min(z['coarse_max_mm'], z['max_press_mm']) + 1e-9:
            coarse.append(round(c, 3))
            c += z['coarse_step_mm']
        if a.range:                                    # fine lines over a chosen span, e.g. first ink → max press
            lo, hi = a.range
            if hi > z['max_press_mm']:
                raise SystemExit(f"--range 끝 {hi} mm > 누름 한계 {z['max_press_mm']} mm (robot.yaml zero.max_press_mm)")
            n = int(round((hi - lo) / 0.2))
            span = [round(lo + 0.2 * i, 3) for i in range(n + 1)]
            print(f'세분화 {lo:+.1f} → {hi:+.1f} mm, 0.2 mm 간격 {len(span)}개 (위 줄)')
            for k, off in enumerate(span, start=a.col):   # --col: continue right of earlier lines
                if draw(1, k, off):
                    break
            print('왼쪽부터 처음 먹이 묻은 선의 offset을 보고 → zero --set <값>')
            return False
        first = a.fine
        for k, off in enumerate(coarse if a.fine is None else []):
            hard = draw(0, k, off)
            if robot is None:
                continue
            if hard or (not a.coarse and input('    먹이 묻었나요? [y/N] ').strip().lower() == 'y'):
                first = off
                break
        if a.plan:
            return False
        if a.coarse:                                   # non-interactive: look at the paper, then --fine C
            print('거친 선을 다 그었습니다. 왼쪽부터 몇 번째 선에서 먹이 처음 묻었는지 보고 → zero --fine <그 offset>')
            return False
        if first is None:
            raise SystemExit(f'{coarse[-1]:+.1f} mm까지 먹이 안 묻음: 붓펜 길이(robot.yaml tcps BrushPen)를 확인하세요')
        fine = [round(first - z['coarse_step_mm'] + 0.2 * (i + 1), 3) for i in range(int(round(z['coarse_step_mm'] / 0.2)))]
        print(f'세밀: {fine}')
        for k, off in enumerate(fine):
            draw(1, k, off)
        if a.fine is not None:                         # non-interactive: look at the paper, then --set V
            print(f'세밀 선을 그었습니다 {fine}. 처음 먹이 묻은 값을 보고 → zero --set <값>')
            return False
    finally:
        if robot:
            robot.end()
    v = input(f'세밀 줄에서 먹이 처음 묻은 offset(mm)을 입력 (후보 {fine}): ').strip()
    ws['pen_zero'] = {'offset_mm': float(v), 'max_press_mm': z['max_press_mm'], 'measured': time.strftime('%Y-%m-%d %H:%M'),
                      'tcp_at_measure': cfg['robot']['tcp'], 'plane_from': w.get('probe_tcp')}
    return True


def fix_orientation(pose, cfg, limit_deg=1.0):
    """Keep x y z of a taught pose and replace A B C with robot.yaml orientation (fixed end effector).
    Warns when the taught pose was tilted or twisted more than limit_deg: then x y was read with a tilted tool,
    so re-teach it with the tool straight down (pendant A B C = orientation)."""
    ori = [float(v) for v in cfg['robot']['orientation']]
    tilt, twist = W.tool_tilt(pose[3:6])
    ref_tilt, ref_twist = W.tool_tilt(ori)
    if abs(tilt - ref_tilt) > limit_deg or abs(twist - ref_twist) > limit_deg:
        print(f'    경고: 가르친 자세가 고정 자세 {ori}에서 기울기 {tilt - ref_tilt:.1f}°, 비틀림 {twist - ref_twist:.1f}° 다름 '
              f'→ 펜던트에서 A B C를 {ori}로 맞춘 뒤 x y만 조그로 다시 가르치세요')
    return [float(v) for v in pose[:3]] + ori


def cmd_anchor(ws, cfg, a):
    """Store the TL anchor pose once (x y z rx ry rz); workspace then uses it without arguments."""
    if a.extra:
        if len(a.extra) != 6:
            raise SystemExit('anchor X Y Z A B C (6개) 또는 인자 없이(현재 로봇 자세)')
        pose = [float(v) for v in a.extra]
    else:
        robot = connect(cfg, tcp=cfg['robot'].get('probe_tcp'))
        try:
            input('그리퍼를 수직으로 세워 기준점 TL 위 5~10 mm에 두고 Enter: ')
            pose = robot.pose()
        finally:
            robot.close()
    pose = fix_orientation(pose, cfg)
    ws['anchor'] = {'pose': pose, 'margin_mm': cfg['paper']['margin_mm'], 'tcp': cfg['robot'].get('probe_tcp'),
                    'measured': time.strftime('%Y-%m-%d %H:%M')}
    print('기준점 저장:', [round(v, 2) for v in pose])
    return True


def cmd_pose(ws, cfg, a):
    names = cfg.get('poses', {})
    if a.name not in names:
        raise SystemExit(f"pose 이름은 {list(names)} 중 하나 (robot.yaml poses에 추가 가능)")
    tcp = pose_tcp(cfg, a.name)
    nums = a.extra[1:] if a.extra and a.extra[0] == a.name else a.extra
    if nums:                                    # pendant values typed in: pose NAME X Y Z A B C
        if len(nums) != 6:
            raise SystemExit('pose NAME X Y Z A B C (6개) 또는 NAME만(현재 로봇 자세)')
        p = fix_orientation([float(v) for v in nums], cfg)
        source = f'펜던트 값 입력 (TCP 확인 필요: 펜던트 TCP가 {tcp}여야 함)'
    else:
        robot = connect(cfg, tcp=tcp)
        try:
            input(f"{a.name}: {names[a.name]} — 로봇을 그 자세로 옮기고 Enter: ")
            p = fix_orientation(robot.pose(), cfg)
        finally:
            robot.close()
        source = f"로봇에서 읽음 (TCP {tcp})"
    print('   ', [round(v, 2) for v in p], '—', source)
    ws.setdefault('poses', {})[a.name] = {'posx': p, 'measured': time.strftime('%Y-%m-%d %H:%M'),
                                          'note': names[a.name], 'tcp_at_measure': tcp, 'source': source}
    return True


def pose_tcp(cfg, name):
    """TCP a taught pose is read in = the TCP the tool that uses it moves with (pen_holder → pen_station.tcp)."""
    if name == 'pen_holder':
        return (cfg.get('pen_station') or {}).get('tcp') or cfg['robot']['tcp']
    return cfg['robot']['tcp']


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('step', choices=['show', 'tcp', 'anchor', 'workspace', 'check', 'zero', 'pose'])
    ap.add_argument('extra', nargs='*', help='pose 이름 (pose 단계) / X Y Z A B C (anchor 단계)')
    ap.add_argument('--name')
    ap.add_argument('--length', type=float)
    ap.add_argument('--heights', type=int)
    ap.add_argument('--anchor', type=float, nargs='+', metavar='V')
    ap.add_argument('--plan', action='store_true')
    ap.add_argument('--coarse', action='store_true', help='zero: 거친 선을 묻지 않고 모두 긋기')
    ap.add_argument('--fine', type=float, help='zero: 이 거친 offset(처음 묻은 선) 아래 1 mm를 0.2 mm로 긋기')
    ap.add_argument('--range', type=float, nargs=2, metavar=('FROM', 'TO'),
                    help='zero: FROM~TO mm를 0.2 mm 간격으로 긋기 (예: 처음 묻은 곳 ~ 최대 굵기)')
    ap.add_argument('--col', type=int, default=0, help='zero --range: 이 칸부터 긋기 (앞 선과 겹치지 않게)')
    ap.add_argument('--set', type=float, help='zero: 종이에서 읽은 0점 offset 저장 (로봇 안 움직임)')
    ap.add_argument('--ask', action='store_true', help='확인마다 Enter 대기 (기본은 바로 진행, 경고가 있어도 저장하고 이전 값은 history에)')
    ap.add_argument('--file', default=str(CONFIG / 'workspace.json'))
    ap.add_argument('--config', default=str(CONFIG / 'robot.yaml'))
    a = ap.parse_args()
    cfg = yaml.safe_load(Path(a.config).read_text())
    ws = W.load(a.file)
    if a.step == 'show':
        return cmd_show(ws, cfg)
    if a.step == 'tcp' and (a.name is None or a.length is None):
        raise SystemExit('tcp: --name 과 --length 가 필요')
    if a.step == 'pose':
        a.name = a.name or (a.extra[0] if a.extra else None)
    changed = {'tcp': lambda: cmd_tcp(ws, a), 'workspace': lambda: cmd_workspace(ws, cfg, a),
               'check': lambda: cmd_check(ws, cfg, a), 'zero': lambda: cmd_zero(ws, cfg, a),
               'pose': lambda: cmd_pose(ws, cfg, a), 'anchor': lambda: cmd_anchor(ws, cfg, a)}[a.step]()
    if changed:
        out = W.save(a.file, ws, Path(a.file).parent / 'history')
        print(f"저장 {out} (v{ws['version']})")


if __name__ == '__main__':
    main()
