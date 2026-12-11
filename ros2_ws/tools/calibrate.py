"""Work-area calibration → ros2_ws/config/workspace.json (previous versions kept in config/history/).

Measure only what changed (see `show`):
  show                       현재 값, 측정 시각, 다시 잴 조건
  tcp --name N --length L    티치펜던트에 등록한 붓펜 TCP 이름·길이 기록 (로봇 불필요)
  workspace                  종이 네 점 A→B→C→D에 붓 끝을 맞추고 Enter → 평면·종이 좌표계
      --touch                xy만 손으로 대충 잡고 Enter → 힘·순응 제어로 내려가 바닥(z)을 자동으로 찾음
      --manual               로봇 연결 없이 티치펜던트에 보이는 x y z를 직접 입력
      --points FILE.json     {"A":[x,y,z],...} 파일에서 읽기 (재계산·시험용)
  check                      네 모서리·가운데를 평면 위 2 mm에 띄워 지나감 → 간격이 고른지 눈으로 확인
  zero                       평면 기준 offset별 짧은 선 → 처음 먹이 묻은 offset 입력
  pose NAME                  로봇을 그 자세로 옮겨 놓고 Enter → 자세(x y z rx ry rz) 저장
                             NAME: pen_holder(붓펜 거치대), paper_pick(종이 집기), handover(건네기)
  --plan                     check/zero에서 로봇을 움직이지 않고 동작만 출력

Run from anywhere; after `sod` and a bringup (`sodvir` first, then `sodreal`).
  python3 ros2_ws/tools/calibrate.py workspace
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import workspace_lib as W  # noqa: E402

CONFIG = HERE.parent / 'config'


def robot_or_none(cfg, plan):
    if plan:
        return None
    from dsr_robot import Robot
    return Robot(cfg['robot'], 'hanseokbot_calibrate')


def cmd_show(ws, cfg):
    print(f"workspace.json v{ws.get('version')} (갱신 {ws.get('updated')})")
    t = ws.get('tcp') or {}
    print(f"- tcp: {t.get('name')} 길이 {t.get('length_mm')} mm (측정 {t.get('measured')})")
    w = ws.get('workspace')
    if w:
        p = w['plane']
        print(f"- workspace: 원점 {w['origin']}, 회전 {w['rotation_deg']:.2f}°, 크기 {w['measured_size_mm']} mm, "
              f"평면 RMS {p['rms_mm']:.3f} mm (측정 {w['measured']})")
    else:
        print('- workspace: 미측정 → calibrate.py workspace')
    z = ws.get('pen_zero')
    print(f"- pen_zero: {z['offset_mm']} mm (측정 {z['measured']})" if z else '- pen_zero: 미측정 → calibrate.py zero')
    for n, v in (ws.get('poses') or {}).items():
        print(f"- pose {n}: {[round(x, 1) for x in v['posx']]} (측정 {v['measured']})")
    missing = [n for n in cfg.get('poses', {}) if n not in (ws.get('poses') or {})]
    if missing:
        print(f"- 아직 안 가르친 pose: {', '.join(missing)} → calibrate.py pose NAME")
    print('다시 잴 조건:')
    for k, v in ws['remeasure'].items():
        print(f'  {k}: {v}')


def cmd_tcp(ws, a):
    ws['tcp'].update({'name': a.name, 'length_mm': a.length, 'measured': time.strftime('%Y-%m-%d %H:%M')})
    if ws.get('pen_zero'):
        print('주의: TCP가 바뀌면 붓 끝 높이도 바뀜 → zero를 다시 재세요')
        ws['pen_zero']['stale'] = True
    return True


def read_corners(a, robot, cfg):
    if a.points:
        pts = json.loads(Path(a.points).read_text())
        return {k: [float(v) for v in pts[k]] for k in W.CORNERS}, {}
    pts, touch_log = {}, {}
    print('종이를 글씨 쓰는 방향으로 봤을 때 A 왼쪽 아래 → B 오른쪽 아래 → C 오른쪽 위 → D 왼쪽 위 순서.')
    print('각 모서리에서 붓 끝이 종이에 "막 닿게"(먹이 묻기 직전) 맞춥니다. 모서리에서 5 mm 안쪽을 권장.')
    if a.touch:
        print('--touch: 붓 끝을 각 점 위 5~20 mm에 손으로 옮겨 두고 Enter → 수직 자세로 맞춘 뒤 힘 제어로 내려가 바닥을 찾습니다.')
    for k in W.CORNERS:
        if a.touch:
            while True:
                input(f'{k} {W.CORNER_NAMES[k]} 위에 두고 Enter: ')
                x, y, z = robot.current()
                robot.move(x, y, z, vel=10, acc=20)          # same point, pen-vertical orientation
                contact, info = robot.touch_down(cfg['touch'])
                print(f"    결과: {info['reason']} (접촉 ΔFz {info['contact_dfz_n']:.2f} N, 최대 {info['peak_n']:.2f} N)")
                if contact:
                    pts[k] = contact
                    touch_log[k] = info
                    break
                if input('    접촉 못 찾음. 다시 시도? [Y/n] ').strip().lower() == 'n':
                    raise SystemExit('중단')
        elif robot is None:
            raw = input(f'{k} {W.CORNER_NAMES[k]}: 티치펜던트의 x y z 입력 (공백 구분): ')
            pts[k] = [float(v) for v in raw.replace(',', ' ').split()[:3]]
        else:
            input(f'{k} {W.CORNER_NAMES[k]}에 맞추고 Enter: ')
            pts[k] = robot.current()
        print('   ', [round(v, 2) for v in pts[k]])
    return pts, touch_log


def cmd_workspace(ws, cfg, a):
    if a.touch and (a.manual or a.points):
        raise SystemExit('--touch는 로봇 연결이 필요 (--manual/--points와 같이 못 씀)')
    robot = None if (a.manual or a.points) else robot_or_none(cfg, False)
    try:
        corners, touch_log = read_corners(a, robot, cfg)
    finally:
        if robot is not None:
            robot.close()
    sec = W.frame_from_corners(corners)
    sec['plane'] = W.fit_plane([corners[k] for k in W.CORNERS])
    sec['corners'] = corners
    sec['measured'] = time.strftime('%Y-%m-%d %H:%M')
    sec['tcp_at_measure'] = (ws.get('tcp') or {}).get('name')
    sec['method'] = 'touch (force control)' if a.touch else ('manual input' if a.manual else ('file' if a.points else 'hand alignment'))
    if touch_log:
        sec['touch'] = {'settings': cfg['touch'], 'log': touch_log}
    p = sec['plane']
    print(f"원점 {sec['origin']}, 회전 {sec['rotation_deg']:.2f}°, 잰 크기 {sec['measured_size_mm']} mm, "
          f"직각 오차 {sec['skew_deg']}°, 평면 RMS {p['rms_mm']:.3f} mm (최대 {p['max_resid_mm']:.3f})")
    warns = W.check_workspace(sec, cfg['paper']['size_mm'])
    for w in warns:
        print('경고:', w)
    if warns and input('경고가 있습니다. 그래도 저장할까요? [y/N] ').strip().lower() != 'y':
        return False
    ws['workspace'] = sec
    if ws.get('pen_zero'):
        ws['pen_zero']['stale'] = True
        print('참고: 작업면이 바뀌었으니 zero도 다시 재는 것을 권장')
    return True


def need_workspace(ws):
    if not ws.get('workspace'):
        raise SystemExit('workspace 미측정: 먼저 calibrate.py workspace')


def cmd_check(ws, cfg, a):
    need_workspace(ws)
    robot = robot_or_none(cfg, a.plan)
    (wu, wv), m = cfg['paper']['size_mm'], cfg['paper']['margin_mm']
    pts = [('A', m, m), ('B', wu - m, m), ('C', wu - m, wv - m), ('D', m, wv - m), ('가운데', wu / 2, wv / 2)]
    safe = cfg['robot']['safe_height']
    try:
        for name, u, v in pts:
            x, y = W.paper_to_base(ws, u, v)
            z = W.surface_z(ws, x, y) + 2.0
            print(f'{name}: x {x:.1f} y {y:.1f} → 종이 위 2 mm (z {z:.2f})')
            if robot:
                robot.move(x, y, z + safe)
                robot.move(x, y, z, vel=10, acc=20)
                input('  붓 끝과 종이 간격이 약 2 mm인지 보고 Enter: ')
                robot.move(x, y, z + safe)
    finally:
        if robot:
            robot.close()
    return False


def cmd_zero(ws, cfg, a):
    need_workspace(ws)
    robot = robot_or_none(cfg, a.plan)
    z, m, safe = cfg['zero'], cfg['paper']['margin_mm'], cfg['robot']['safe_height']
    tmp = {**ws, 'pen_zero': None}  # search around the touch plane
    try:
        for k, off in enumerate(z['offsets_mm']):
            u = m + k * 12
            (x0, y0), (x1, y1) = W.paper_to_base(ws, u, m + z['line_mm']), W.paper_to_base(ws, u, m)
            z0, z1 = W.pen_z(tmp, x0, y0, off), W.pen_z(tmp, x1, y1, off)
            print(f'{k + 1:2d}번 offset {off:+.1f} mm: ({x0:.1f},{y0:.1f},{z0:.2f}) → ({x1:.1f},{y1:.1f},{z1:.2f})')
            if robot:
                robot.move(x0, y0, z0 + safe)
                robot.move(x0, y0, z0, vel=5, acc=20)
                robot.move(x1, y1, z1, vel=z['speed'], acc=50)
                robot.move(x1, y1, z1 + safe, vel=10, acc=20)
    finally:
        if robot:
            robot.close()
    if a.plan:
        return False
    v = input('먹이 처음 묻은 선의 offset(mm)을 입력 (예: 0.4): ').strip()
    ws['pen_zero'] = {'offset_mm': float(v), 'measured': time.strftime('%Y-%m-%d %H:%M'),
                      'tcp_at_measure': (ws.get('tcp') or {}).get('name')}
    return True


def cmd_pose(ws, cfg, a):
    names = cfg.get('poses', {})
    if a.name not in names:
        raise SystemExit(f"pose 이름은 {list(names)} 중 하나 (robot.yaml poses에 추가 가능)")
    robot = robot_or_none(cfg, False)
    try:
        input(f"{a.name}: {names[a.name]} — 로봇을 그 자세로 옮기고 Enter: ")
        p = robot.pose()
    finally:
        robot.close()
    print('   ', [round(v, 2) for v in p])
    ws.setdefault('poses', {})[a.name] = {'posx': p, 'measured': time.strftime('%Y-%m-%d %H:%M'),
                                          'note': names[a.name], 'tcp_at_measure': (ws.get('tcp') or {}).get('name')}
    return True


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('step', choices=['show', 'tcp', 'workspace', 'check', 'zero', 'pose'])
    ap.add_argument('extra', nargs='*', help='pose 이름 (pose 단계)')
    ap.add_argument('--name')
    ap.add_argument('--length', type=float)
    ap.add_argument('--manual', action='store_true')
    ap.add_argument('--touch', action='store_true')
    ap.add_argument('--points')
    ap.add_argument('--plan', action='store_true')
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
               'pose': lambda: cmd_pose(ws, cfg, a)}[a.step]()
    if changed:
        out = W.save(a.file, ws, Path(a.file).parent / 'history')
        print(f"저장 {out} (v{ws['version']})")


if __name__ == '__main__':
    main()
