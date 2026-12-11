"""Write a short text with the brush pen, from the top-left of the writing area (test script).

  python3 ros2_ws/tools/write_text.py              # 가나다, 40 mm cells, home → write → home
  python3 ros2_ws/tools/write_text.py 한석봇 --cell-mm 35 --plan

Glyphs: glyph_data adopted robot file (1000 units/em, y down, points [x, y, width] in writing order).
Layout: cell i starts at paper (margin + i·cell, top − margin); em y = −880 is the cell top.
Press (mm below the probed plane) = press_min + (press_max − press_min)·clip(width / width_full).
press_min defaults to pen_zero (first ink), press_max to zero.max_press_mm (3.6, deeper grinds).
No depth↔width LUT yet: this linear mapping is a first test only.
Needs workspace.json with workspace + pen_zero (calibrate.py workspace, zero).
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import workspace_lib as W  # noqa: E402

ROOT = HERE.parents[1]
CONFIG = HERE.parent / 'config'
EM, EM_TOP = 1000.0, -880.0


def load_glyphs(path=None):
    if path is None:
        adopted = json.loads((ROOT / 'glyph_data/data/adopted.json').read_text())
        path = ROOT / 'glyph_data' / adopted['robot_glyphs']
    return json.loads(Path(path).read_text())


def press_of(w, pmin, pmax, w_full):
    return pmin + (pmax - pmin) * min(1.0, max(0.0, w / w_full))


def plan_text(ws, glyphs, text, cell, pmin, pmax, w_full=110.0, min_step=0.3):
    """→ list of strokes, each a list of (x, y, z, press) in the base frame."""
    w = ws['workspace']
    m, (pw, ph) = w['margin_mm'], w['size_mm']
    s = cell / EM
    if m + len(text) * cell > pw - m + 1e-9:
        raise ValueError(f'{len(text)}자 × {cell} mm가 쓰기 영역 가로 {pw - 2 * m} mm를 넘음')
    flat = {**ws, 'pen_zero': None}
    strokes = []
    for i, ch in enumerate(text):
        if ch not in glyphs:
            raise KeyError(f"'{ch}'는 글자 데이터에 없음")
        u0, vtop = m + i * cell, ph - m
        for st in glyphs[ch]['s']:
            out, last = [], None
            for x, y, wd in st['p']:
                u, v = u0 + x * s, vtop - (y - EM_TOP) * s
                if last and math.hypot(u - last[0], v - last[1]) < min_step:
                    continue                                   # movesx dislikes near-duplicate points
                last = (u, v)
                bx, by = W.paper_to_base(ws, u, v)
                pr = press_of(wd, pmin, pmax, w_full)
                out.append((bx, by, W.pen_z(flat, bx, by, pr), pr))
            if out:
                strokes.append(out)
    return strokes


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('text', nargs='?', default='가나다')
    ap.add_argument('--cell-mm', type=float, default=40.0)
    ap.add_argument('--press-min', type=float, help='가장 가는 획 누름 [mm, 평면 기준] (기본 pen_zero)')
    ap.add_argument('--press-max', type=float, help='가장 굵은 획 누름 (기본 zero.max_press_mm)')
    ap.add_argument('--speed', type=float, default=20.0, help='획 속도 [mm/s]')
    ap.add_argument('--glyphs')
    ap.add_argument('--plan', action='store_true')
    a = ap.parse_args()
    cfg = yaml.safe_load((CONFIG / 'robot.yaml').read_text())
    ws = W.load(CONFIG / 'workspace.json')
    if not ws.get('workspace') or not ws.get('pen_zero'):
        raise SystemExit('workspace.json에 workspace/pen_zero가 없음: calibrate.py workspace → zero 먼저')
    lim = cfg['zero']['max_press_mm']
    pmin = ws['pen_zero']['offset_mm'] if a.press_min is None else a.press_min
    pmax = lim if a.press_max is None else a.press_max
    if not pmin <= pmax <= lim:
        raise SystemExit(f'누름 범위 {pmin}~{pmax} mm가 올바르지 않음 (한계 {lim} mm)')
    strokes = plan_text(ws, load_glyphs(a.glyphs), a.text, a.cell_mm, pmin, pmax)
    n = sum(len(s) for s in strokes)
    print(f"'{a.text}' {a.cell_mm:g} mm 칸, 획 {len(strokes)}개 점 {n}개, 누름 {pmin}~{pmax} mm, 속도 {a.speed} mm/s")
    for k, st in enumerate(strokes, 1):
        print(f'  획 {k}: 점 {len(st)}개, 시작 ({st[0][0]:.1f}, {st[0][1]:.1f}), 누름 {min(p[3] for p in st):.2f}~{max(p[3] for p in st):.2f}')
    if a.plan:
        return
    from dsr_robot import Robot
    r = Robot(cfg['robot'], 'hanseokbot_write', tcps=cfg.get('tcps'))
    safe = cfg['robot']['safe_height']
    try:
        r.home()
        for st in strokes:
            x, y, z, _ = st[0]
            r.travel(x, y, z + safe)                               # movejx in the air
            r.line(x, y, z)                                        # movel down onto the stroke start
            if len(st) > 1:
                r.spline([p[:3] for p in st[1:]], vel=a.speed, acc=50)   # movesx along the stroke
            x, y, z, _ = st[-1]
            r.line(x, y, z + safe)
        print('완료')
    finally:
        r.end()


if __name__ == '__main__':
    main()
