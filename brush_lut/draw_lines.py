"""Brush-pen depth↔width lines on the M0609.

Before this: work-area calibration (ros2_ws/tools/calibrate.py workspace → check → zero), which writes
ros2_ws/config/workspace.json. This script reads it and draws `repeats` lines per depth.

Each line moves exactly like a stroke of write_text.py (2026-12-12): air entry lead_mm behind / lift_mm above the
start, one movesx through points resample_mm apart at constant speed, air exit — no stop on the paper (a stop
leaves an ink blob). The TCP position is logged during each line (speed check, mean / 10–90 % in the CSV).

usage (from brush_lut/, after `sod` and a bringup in another terminal):
  python3 draw_lines.py --out data/2026-12-13 --dir h      (then --dir v)
  python3 draw_lines.py --out data/2026-12-13 --dir hr --depths 0.4,1.2,2.0 --repeats 2   # direction check (← lines)
  python3 draw_lines.py --out data/2026-12-13 --dir h --plan   # no robot: save the plan only
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
TOOLS = HERE.parent / 'ros2_ws' / 'tools'
CONFIG = HERE.parent / 'ros2_ws' / 'config'
sys.path.insert(0, str(TOOLS))
import workspace_lib as W  # noqa: E402
from lutlib import layout  # noqa: E402
import write_text_tilt as T  # noqa: E402  (stroke_path, resample, speed_summary: same motion as writing)


def demo_workspace(size, margin):
    """Flat, unrotated work area for --plan without a measured workspace.json."""
    ws = W.empty_workspace()
    frame = W.frame_from_anchor([415, -15], size, margin, '+x', '-y')
    ws['workspace'] = {**frame, 'plane': {'a': 0.0, 'b': 0.0, 'c': 0.0}}
    ws['pen_zero'] = {'offset_mm': 0.0}
    ws['pen'] = {'length_mm': 0.0}                  # plan only: z printed = pen-tip z (real runs add calibrate.py pen)
    return ws


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--out', required=True, help='결과 폴더 (예: data/2026-12-12)')
    ap.add_argument('--dir', choices=['h', 'v', 'hr', 'vr'], default='h',
                    help='h 가로(→), v 세로(↓), hr 가로 거꾸로(←), vr 세로 거꾸로(↑): 방향에 따라 굵기가 다른지 볼 때')
    ap.add_argument('--depths', help='깊이 목록 덮어쓰기, 쉼표로 (예: 0.4,1.2,2.0). 기본 config.yaml')
    ap.add_argument('--repeats', type=int, help='반복 횟수 덮어쓰기 (기본 config.yaml)')
    ap.add_argument('--plan', action='store_true', help='로봇을 움직이지 않고 계획만 저장')
    ap.add_argument('--cols-reverse', action='store_true',
                    help='한 장 배치에서 마지막 열부터 긋기 (열=위치와 반복=시간 효과 가르기)')
    ap.add_argument('--sheet', type=int, help='이 장만 긋기 (종이를 바꿔 가며 장마다 따로 실행)')
    ap.add_argument('--vertical', action='store_true',
                    help='예전 수직 잡기로 씀. 기본은 기울여 깊게 잡기 (robot.yaml tilt_grip, pen_station.py pick과 같아야 함)')
    ap.add_argument('--tilt', type=float, default=None, help='그리퍼 기울기 [deg] (기본 robot.yaml tilt_grip.tilt_deg)')
    ap.add_argument('--grip-z', type=float, default=None, help='기울여 잡은 손끝 z [mm] (기본 robot.yaml tilt_grip.grip_z_mm)')
    ap.add_argument('--config', default=str(HERE / 'config.yaml'))
    ap.add_argument('--robot-config', default=str(CONFIG / 'robot.yaml'))
    ap.add_argument('--workspace', default=str(CONFIG / 'workspace.json'))
    a = ap.parse_args()
    L = yaml.safe_load(Path(a.config).read_text(encoding='utf-8'))['lines']
    rc = yaml.safe_load(Path(a.robot_config).read_text(encoding='utf-8'))
    if a.depths:
        L['depths'] = [float(v) for v in a.depths.split(',')]
    if a.repeats:
        L['repeats'] = a.repeats
    size, margin = rc['paper']['size_mm'], rc['paper']['margin_mm']

    ws = W.load(a.workspace)
    if not ws.get('workspace') or not ws.get('pen_zero'):
        if not a.plan:
            raise SystemExit('workspace.json에 workspace/pen_zero가 없음: ros2_ws/tools/calibrate.py workspace → zero 먼저')
        ws = demo_workspace(size, margin)
    if (ws.get('pen_zero') or {}).get('stale'):
        print('경고: pen_zero가 붓펜 길이·작업면 변경 뒤 다시 재지 않은 값입니다 (calibrate.py zero 권장)')
    ori = None
    if (ws.get('pen') or {}).get('length_mm') is not None:   # demo workspace (--plan without calibration) has no pen
        try:                                          # 붓펜 잡는 방식 (기본 기울여 잡기, 2026-12-15): 글씨와 같아야 측정표가 맞음
            ws, grip, _, msgs = W.setup_grip(ws, rc, a.vertical, a.tilt, a.grip_z)
        except ValueError as e:
            raise SystemExit(str(e))
        ori = grip['ori']
        for m_ in msgs:
            print(m_)

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / f'settings_{a.dir}.json').write_text(json.dumps(
        {'lines': L, 'robot': rc, 'workspace_version': ws.get('version'), 'workspace': ws}, indent=1, ensure_ascii=False))

    robot = None
    if not a.plan:
        from dsr_robot import Robot
        robot = Robot(rc['robot'] if ori is None else {**rc['robot'], 'orientation': ori}, 'brush_lut', tcps=rc.get('tcps'))
        robot.home()                                        # start at home
    safe = rc['robot']['safe_height']
    sheets = layout(L['depths'], L['repeats'], a.dir, L['length'], L['spacing'], L['gap'], size[0], size[1], margin,
                    sweep=L.get('order') == 'sweep', cols_reverse=a.cols_reverse)
    rows = []
    try:
        for sheet in sheets:
            if a.sheet and sheet[0]['sheet'] != a.sheet:
                continue
            if robot is not None and sheet[0]['sheet'] > 1 and not a.sheet:
                robot.home(lift_mm=50)                          # out of the way while the paper is changed
                input(f"종이 {sheet[0]['sheet']}장째로 바꾸고(같은 위치에 고정) Enter: ")
            for ln in sheet:
                (x0, y0), (x1, y1) = W.paper_to_base(ws, *ln['start']), W.paper_to_base(ws, *ln['end'])
                z0, z1 = W.pen_z(ws, x0, y0, ln['depth']), W.pen_z(ws, x1, y1, ln['depth'])
                row = ({k: ln.get(k, ln['index']) for k in ('sheet', 'index', 'order', 'row', 'col', 'dir', 'depth', 'repeat')}
                       | {'x0': round(x0, 2), 'y0': round(y0, 2), 'x1': round(x1, 2), 'y1': round(y1, 2),
                          'z0': round(z0, 3), 'z1': round(z1, 3), 'speed': L['speed'],
                          't': time.strftime('%H:%M:%S'), 'v_mean': '', 'v_p10': '', 'v_p90': ''})
                rows.append(row)
                if robot is None:
                    continue
                st = T.resample([(x0, y0, z0, ln['depth']), (x1, y1, z1, ln['depth'])], L['resample_mm'])
                entry, pts, exit_ = T.stroke_path(st, L['lead_mm'], L['lift_mm'])
                robot.travel(entry[0], entry[1], entry[2] + safe)   # movejx in the air
                robot.line(*entry)                                  # movel down to the entry point (still in the air)
                log = []
                robot.spline(pts + [exit_], vel=L['speed'], acc=L['acc'], const_vel=True, log=log)   # touch, draw, leave
                robot.line(exit_[0], exit_[1], exit_[2] + safe)
                m = T.speed_summary(log, L['speed'])
                if m:
                    row.update(v_mean=round(m['mean'], 1), v_p10=round(m['p10'], 1), v_p90=round(m['p90'], 1))
                print(f"  {ln['sheet']}장 {ln['row']}줄 {ln['col']}열 깊이 {ln['depth']} mm 반복 {ln['repeat']}"
                      + (f"  속도 평균 {m['mean']:.1f}, 10~90% {m['p10']:.1f}~{m['p90']:.1f} mm/s" if m else ''))
    finally:
        if robot is not None:
            robot.end()                                     # lift and end at home
    tag = f'_s{a.sheet}' if a.sheet else ''
    path = out / (f'lines_{a.dir}{tag}_plan.csv' if a.plan else f'lines_{a.dir}{tag}.csv')
    rows.sort(key=lambda r: (r['sheet'], r['index']))         # scan (row-major) order for measure_width
    with path.open('w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f'기록 {path}: {len(sheets)}장, 선 {len(rows)}개')


if __name__ == '__main__':
    main()
