"""Brush-pen depth↔width experiment on the M0609 (DSR_ROBOT2 API, same style as the course examples).

Steps (run in order; results go to brush_lut/data/<date>/):
  probe  : jog the pen tip (or a rigid probe on the same TCP) to touch each paper corner, press Enter
           to record → surface.json (plane z = ax + by + c, paper origin)
  zero   : short lines at several offsets around the plane; enter the first offset that leaves ink
           → zero_offset in surface.json
  lines  : depth sweep, `repeats` x 100 mm lines per depth, one direction per run (--dir h|v)

Every step has --plan: print and save the plan without moving the robot (no ROS needed).
Run against the emulator first (`sodvir`), then the real robot (`sodreal`) at low speed.

usage (from brush_lut/, after `sod` and a bringup in another terminal):
  python3 draw_lines.py probe  --out data/2026-12-12
  python3 draw_lines.py zero   --out data/2026-12-12
  python3 draw_lines.py lines  --out data/2026-12-12 --dir h      (then --dir v)
"""
from __future__ import annotations

import argparse
import csv
import json
import time
from pathlib import Path

import yaml

from lutlib import fit_plane, layout, pen_z

HERE = Path(__file__).resolve().parent


def load_cfg(path):
    return yaml.safe_load(Path(path).read_text())


class Robot:
    """Thin wrapper so --plan runs without ROS."""

    def __init__(self, cfg):
        import rclpy
        import DR_init
        r = cfg['robot']
        DR_init.__dsr__id, DR_init.__dsr__model = r['id'], r['model']
        rclpy.init()
        self.node = rclpy.create_node('brush_lut', namespace=r['id'])
        DR_init.__dsr__node = self.node
        from DSR_ROBOT2 import set_tool, set_tcp, movel, get_current_posx, wait
        from DR_common2 import posx
        self.movel, self.posx, self.get_current_posx, self.wait = movel, posx, get_current_posx, wait
        set_tool(r['tool'])
        set_tcp(r['tcp'])
        self.ori = r['orientation']
        self.tv, self.ta = r['travel_vel'], r['travel_acc']

    def move(self, x, y, z, vel=None, acc=None):
        self.movel(self.posx(x, y, z, *self.ori), vel=vel or self.tv, acc=acc or self.ta)

    def current(self):
        p = self.get_current_posx()
        p = p[0] if isinstance(p, tuple) else p
        return [float(v) for v in p[:3]]

    def close(self):
        import rclpy
        self.node.destroy_node()
        rclpy.shutdown()


def stroke(robot, surface, cfg, x0, y0, x1, y1, depth, speed, acc, log):
    """Approach above start, press to depth, draw the line, lift. Logs the commanded values."""
    safe = cfg['robot']['safe_height']
    z0, z1 = pen_z(surface, x0, y0, depth), pen_z(surface, x1, y1, depth)
    log.append({'x0': round(x0, 2), 'y0': round(y0, 2), 'x1': round(x1, 2), 'y1': round(y1, 2),
                'z0': round(z0, 3), 'z1': round(z1, 3), 'speed': speed, 't': time.strftime('%H:%M:%S')})
    if robot is None:
        return
    robot.move(x0, y0, z0 + safe)
    robot.move(x0, y0, z0, vel=5, acc=20)          # slow touch-down
    robot.move(x1, y1, z1, vel=speed, acc=acc)
    robot.move(x1, y1, z1 + safe, vel=10, acc=20)


def cmd_probe(cfg, out, robot):
    names = ['원점(x·y 최소) 모서리', 'x 방향 모서리', '대각 모서리', 'y 방향 모서리']
    pts = []
    for n in names:
        if robot is None:
            print(f'[plan] {n}: 붓 끝을 종이에 막 닿게 맞춘 뒤 Enter → 현재 위치 기록')
            continue
        input(f'{n}에 붓 끝이 막 닿게 맞추고 Enter: ')
        pts.append(robot.current())
        print('  기록', [round(v, 2) for v in pts[-1]])
    if robot is None:
        return
    plane = fit_plane(pts)
    surface = {'points': pts, 'plane': plane, 'origin': pts[0][:2], 'zero_offset': 0.0,
               'paper': cfg['paper'], 'time': time.strftime('%Y-%m-%d %H:%M:%S')}
    (out / 'surface.json').write_text(json.dumps(surface, indent=1, ensure_ascii=False))
    print(f"평면 a={plane['a']:.5f} b={plane['b']:.5f} c={plane['c']:.2f}, 잔차 RMS {plane['rms_mm']:.3f} mm")
    if plane['rms_mm'] > 0.3:
        print('경고: 잔차가 0.3 mm보다 큼 — 종이가 뜨거나 측정이 흔들렸을 수 있음. 다시 측정 권장')


def load_surface(out, plan):
    f = out / 'surface.json'
    if f.exists():
        return json.loads(f.read_text())
    if plan:  # dummy flat surface for previewing the plan
        return {'plane': {'a': 0.0, 'b': 0.0, 'c': 0.0}, 'origin': [400.0, -150.0], 'zero_offset': 0.0}
    raise SystemExit(f'{f} 없음: 먼저 probe 단계를 실행')


def write_csv(path, rows):
    with path.open('w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print('기록', path)


def cmd_zero(cfg, out, robot, plan):
    s = load_surface(out, plan)
    z = cfg['zero']
    ox, oy = s['origin']
    m = cfg['paper']['margin']
    rows = []
    for k, off in enumerate(z['offsets']):
        x0, y0 = ox + m + k * 15, oy + m
        log = []
        # offset is applied as depth around the plane (zero_offset ignored while searching for it)
        stroke(robot, {**s, 'zero_offset': 0.0}, cfg, x0, y0 + z['length'], x0, y0, off,
               cfg['lines']['speed'], cfg['lines']['acc'], log)
        rows.append({'index': k + 1, 'offset': off, **log[0]})
    write_csv(out / 'zero_plan.csv' if plan else out / 'zero.csv', rows)
    if robot is not None:
        v = input('먹이 처음 묻은 선의 offset 값(mm)을 입력: ').strip()
        s['zero_offset'] = float(v)
        (out / 'surface.json').write_text(json.dumps(s, indent=1, ensure_ascii=False))
        print('zero_offset 저장', s['zero_offset'])


def cmd_lines(cfg, out, robot, plan, direction):
    s = load_surface(out, plan)
    L, P = cfg['lines'], cfg['paper']
    sheets = layout(L['depths'], L['repeats'], direction, L['length'], L['spacing'], L['gap'],
                    P['width'], P['height'], P['margin'])
    ox, oy = s['origin']
    rows = []
    for sheet in sheets:
        if robot is not None and sheet[0]['sheet'] > 1:
            input(f"종이 {sheet[0]['sheet']}장째로 바꾸고(같은 위치에 고정) Enter: ")
        for ln in sheet:
            log = []
            (sx, sy), (ex, ey) = ln['start'], ln['end']
            stroke(robot, s, cfg, ox + sx, oy + sy, ox + ex, oy + ey, ln['depth'], L['speed'], L['acc'], log)
            rows.append({k: ln[k] for k in ('sheet', 'index', 'row', 'col', 'dir', 'depth', 'repeat')} | log[0])
            if robot is not None:
                print(f"  {ln['sheet']}장 {ln['index']}번 깊이 {ln['depth']} mm 반복 {ln['repeat']}")
    name = f'lines_{direction}_plan.csv' if plan else f'lines_{direction}.csv'
    write_csv(out / name, rows)
    print(f'{len(sheets)}장, 선 {len(rows)}개')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('step', choices=['probe', 'zero', 'lines'])
    ap.add_argument('--out', required=True, help='결과 폴더 (예: data/2026-12-12)')
    ap.add_argument('--dir', choices=['h', 'v'], default='h', help='lines 방향: h 가로, v 세로')
    ap.add_argument('--config', default=str(HERE / 'config.yaml'))
    ap.add_argument('--plan', action='store_true', help='로봇을 움직이지 않고 계획만 저장')
    a = ap.parse_args()
    cfg = load_cfg(a.config)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / f'config_{a.step}.yaml').write_text(Path(a.config).read_text())  # keep the settings used
    robot = None if a.plan else Robot(cfg)
    try:
        if a.step == 'probe':
            cmd_probe(cfg, out, robot)
        elif a.step == 'zero':
            cmd_zero(cfg, out, robot, a.plan)
        else:
            cmd_lines(cfg, out, robot, a.plan, a.dir)
    finally:
        if robot is not None:
            robot.close()


if __name__ == '__main__':
    main()
