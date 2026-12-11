"""Work-area calibration → ros2_ws/config/workspace.json (previous versions kept in config/history/).

Measure only what changed (see `show`):
  show                       현재 값, 측정 시각, 다시 잴 조건
  tcp --name N --length L    티치펜던트에 등록한 붓펜 TCP 이름·길이 기록 (로봇 불필요)
  workspace                  종이 네 모서리 A→B→C→D에 붓 끝을 맞추고 Enter → 평면·종이 좌표계
      --manual               로봇 연결 없이 티치펜던트에 보이는 x y z를 직접 입력
      --points FILE.json     {"A":[x,y,z],...} 파일에서 읽기 (재계산·시험용)
  check                      네 모서리·가운데를 평면 위 2 mm에 띄워 지나감 → 간격이 고른지 눈으로 확인
  zero                       평면 기준 offset별 짧은 선 → 처음 먹이 묻은 offset 입력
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
    print('다시 잴 조건:')
    for k, v in ws['remeasure'].items():
        print(f'  {k}: {v}')


def cmd_tcp(ws, a):
    ws['tcp'].update({'name': a.name, 'length_mm': a.length, 'measured': time.strftime('%Y-%m-%d %H:%M')})
    if ws.get('pen_zero'):
        print('주의: TCP가 바뀌면 붓 끝 높이도 바뀜 → zero를 다시 재세요')
        ws['pen_zero']['stale'] = True
    return True


def read_corners(a, robot):
    if a.points:
        pts = json.loads(Path(a.points).read_text())
        return {k: [float(v) for v in pts[k]] for k in W.CORNERS}
    pts = {}
    print('종이를 글씨 쓰는 방향으로 봤을 때 A 왼쪽 아래 → B 오른쪽 아래 → C 오른쪽 위 → D 왼쪽 위 순서.')
    print('각 모서리에서 붓 끝이 종이에 "막 닿게"(먹이 묻기 직전) 맞춥니다. 모서리에서 5 mm 안쪽을 권장.')
    for k in W.CORNERS:
        if robot is None:
            raw = input(f'{k} {W.CORNER_NAMES[k]}: 티치펜던트의 x y z 입력 (공백 구분): ')
            pts[k] = [float(v) for v in raw.replace(',', ' ').split()[:3]]
        else:
            input(f'{k} {W.CORNER_NAMES[k]}에 맞추고 Enter: ')
            pts[k] = robot.current()
        print('   ', [round(v, 2) for v in pts[k]])
    return pts


def cmd_workspace(ws, cfg, a):
    robot = None if (a.manual or a.points) else robot_or_none(cfg, False)
    try:
        corners = read_corners(a, robot)
    finally:
        if robot is not None:
            robot.close()
    sec = W.frame_from_corners(corners)
    sec['plane'] = W.fit_plane([corners[k] for k in W.CORNERS])
    sec['corners'] = corners
    sec['measured'] = time.strftime('%Y-%m-%d %H:%M')
    sec['tcp_at_measure'] = (ws.get('tcp') or {}).get('name')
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


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('step', choices=['show', 'tcp', 'workspace', 'check', 'zero'])
    ap.add_argument('--name')
    ap.add_argument('--length', type=float)
    ap.add_argument('--manual', action='store_true')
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
    changed = {'tcp': lambda: cmd_tcp(ws, a), 'workspace': lambda: cmd_workspace(ws, cfg, a),
               'check': lambda: cmd_check(ws, cfg, a), 'zero': lambda: cmd_zero(ws, cfg, a)}[a.step]()
    if changed:
        out = W.save(a.file, ws, Path(a.file).parent / 'history')
        print(f"저장 {out} (v{ws['version']})")


if __name__ == '__main__':
    main()
