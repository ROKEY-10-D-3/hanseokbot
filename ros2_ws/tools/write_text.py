"""Write a short text with the brush pen, from the top-left of the writing area (test script).

  python3 ros2_ws/tools/write_text.py              # 가나다, 40 mm cells, home → write → home
  python3 ros2_ws/tools/write_text.py 한석봇 --cell-mm 35 --plan
  python3 ros2_ws/tools/write_text.py "가나 다라마" --cell-mm 30 --row 2 --col 3   # 2nd line, 3rd cell, wraps

Layout: rows × columns of square cells inside the writing area (paper minus margin). Columns per row =
floor(area width / cell); line pitch = --line-mm (default 1.15 × cell). Text starts at (--row, --col), fills the
row left to right and wraps to column 1 of the next row. A space leaves its cell empty. Refuses (before
moving) if the text runs below the writing area.

Glyphs: glyph_data adopted robot file (1000 units/em, y down, points [x, y, width] in writing order).
Cell (r, c) top-left = paper (margin + (c−1)·cell, top − margin − (r−1)·line); em y = −880 is the cell top.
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


INK_BOTTOM = 1.02   # glyph ink reaches 1.02 × cell below the cell top (em y up to +138 with top at −880)


def layout(ws, n, cell, row=1, col=1, line=None):
    """Cells for n characters from (row, col) with wrapping. → [(row, col, u_left, v_top)] in paper mm."""
    w = ws['workspace']
    m, (pw, ph) = w['margin_mm'], w['size_mm']
    line = 1.15 * cell if line is None else line
    ncol = int((pw - 2 * m) // cell + 1e-9)
    if ncol < 1:
        raise ValueError(f'칸 {cell} mm가 쓰기 영역 가로 {pw - 2 * m} mm보다 큼')
    if not (row >= 1 and 1 <= col <= ncol):
        raise ValueError(f'시작 위치 {row}줄 {col}칸이 잘못됨 (한 줄 {ncol}칸)')
    nrow = int((ph - 2 * m - INK_BOTTOM * cell) // line + 1 + 1e-9)
    cells = []
    for i in range(n):
        k = (col - 1) + i
        r, c = row + k // ncol, k % ncol + 1
        if r > nrow:
            raise ValueError(f'{n}자가 쓰기 영역({pw - 2 * m}×{ph - 2 * m} mm, {nrow}줄×{ncol}칸)을 넘음: '
                             f'{i + 1}번째 글자가 {r}줄')
        cells.append((r, c, m + (c - 1) * cell, ph - m - (r - 1) * line))
    return cells


def plan_text(ws, glyphs, text, cell, pmin, pmax, w_full=110.0, min_step=0.3, row=1, col=1, line=None):
    """→ list of strokes, each a list of (x, y, z, press) in the base frame."""
    s = cell / EM
    flat = {**ws, 'pen_zero': None}
    strokes = []
    for ch, (_, _, u0, vtop) in zip(text, layout(ws, len(text), cell, row, col, line)):
        if ch == ' ':
            continue
        if ch not in glyphs:
            raise KeyError(f"'{ch}'는 글자 데이터에 없음")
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
    ap.add_argument('--cell-mm', type=float, default=20.0, help='글자 칸 크기 [mm] (기본 20)')
    ap.add_argument('--row', type=int, default=1, help='시작 줄 (1부터)')
    ap.add_argument('--col', type=int, default=1, help='시작 칸 (1부터)')
    ap.add_argument('--line-mm', type=float, help='줄 간격 [mm] (기본 칸 × 1.15)')
    ap.add_argument('--press-min', type=float, help='가장 가는 획 누름 [mm, 평면 기준] (기본 pen_zero)')
    ap.add_argument('--press-max', type=float, help='가장 굵은 획 누름 (기본 zero.max_press_mm)')
    ap.add_argument('--speed', type=float, default=20.0, help='획 속도 [mm/s]')
    ap.add_argument('--glyphs', help='글자 데이터 파일 (기본 glyph_data 채택안)')
    ap.add_argument('--plan', action='store_true', help='로봇을 움직이지 않고 배치·획만 출력')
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
    strokes = plan_text(ws, load_glyphs(a.glyphs), a.text, a.cell_mm, pmin, pmax,
                        row=a.row, col=a.col, line=a.line_mm)
    n = sum(len(s) for s in strokes)
    line = 1.15 * a.cell_mm if a.line_mm is None else a.line_mm
    print(f"'{a.text}' {a.cell_mm:g} mm 칸, 줄 간격 {line:g} mm, 획 {len(strokes)}개 점 {n}개, "
          f"누름 {pmin}~{pmax} mm, 속도 {a.speed} mm/s")
    for ch, (r_, c_, u, v) in zip(a.text, layout(ws, len(a.text), a.cell_mm, a.row, a.col, a.line_mm)):
        print(f"  '{ch}' {r_}줄 {c_}칸: 종이 좌상단에서 오른쪽 {u:.0f} mm, 아래 {ws['workspace']['size_mm'][1] - v:.0f} mm")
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
