"""Write a short text with the brush pen, from the top-left of the writing area (test script).

  python3 ros2_ws/tools/write_text.py              # 가나다, 30 mm cells, home → write → home
  python3 ros2_ws/tools/write_text.py 한석봇 --cell-mm 35 --plan
  python3 ros2_ws/tools/write_text.py "가나 다라마" --cell-mm 30 --row 2 --col 3   # 2nd line, 3rd cell, wraps

Layout: rows × columns of square cells inside the writing area (paper minus margin). Columns per row =
floor(area width / cell); line pitch = --line-mm (default 1.15 × cell). Text starts at (--row, --col), fills the
row left to right and wraps to column 1 of the next row. A space leaves its cell empty. Refuses (before
moving) if the text runs below the writing area.

Glyphs: glyph_data adopted robot file (1000 units/em, y down, points [x, y, width] in writing order).
Cell (r, c) top-left = paper (margin + (c−1)·cell, top − margin − (r−1)·line); em y = −880 is the cell top.
Depth (mm below the first-ink height pen_zero) = depth_min + (depth_max − depth_min)·clip(width / width_full).
depth_min defaults to 0 (first ink), depth_max to robot.yaml zero.max_depth_mm (2.6, never deeper: the limit is
stored with pen_zero). Depths are relative to pen_zero, so they stay valid after a pen change.
Cell 30 mm by default (2026-12-12: matches the thickest stroke; 5 cells × 3 rows).
No depth↔width LUT yet: this linear mapping is a first test only.
Each stroke is one movesx: entry point (--lead-mm behind the start along the first direction, --lift-mm above
it; default 0.5 / 3 mm = almost vertical: a slanted 3 / 2 mm entry touched early and left tails, 2026-12-12) -> stroke points -> exit point (ahead of the end, above it). The pen touches and leaves the paper while
moving, so there is no stop on the paper (a stop leaves a big ink dot, 2026-12-12). --const-vel (default)
asks movesx for constant speed (vel_opt=DR_MVS_VEL_CONST, installed DSR_ROBOT2.py; real-robot behaviour
확인 필요).
Needs workspace.json with workspace + pen + pen_zero (calibrate.py workspace, pen, zero).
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


def glyph_status(ch, glyph):
    """glyph_data checker verdict for one glyph: '통과' / '검토 …' / '오류 …' ('' if the checker is unavailable)."""
    try:
        sys.path.insert(0, str(ROOT / 'glyph_data' / 'src'))
        from gungseo_strokes.checker import check_glyph
        from gungseo_strokes.hangul import standard_strokes
        st, err, rev, _ = check_glyph(ch, glyph, standard_strokes(ch), [])
    except Exception:                                      # non-hangul or checker missing
        return ''
    return st + ('' if st == '통과' else ' ' + ' | '.join(err or rev))


def stroke_path(st, lead, lift, min_dir=1.0):
    """-> (entry, points, exit) for one stroke [(x, y, z, press), ...] in base mm: entry = lead mm behind the
    start along the first direction (first point >= min_dir away), lift mm higher; exit likewise past the end."""
    def unit(a, pts):
        for b in pts:
            d = math.hypot(b[0] - a[0], b[1] - a[1])
            if d >= min_dir:
                return (b[0] - a[0]) / d, (b[1] - a[1]) / d
        return 0.0, 0.0
    s0, s1 = st[0], st[-1]
    u0 = unit(s0, st[1:]); u1 = unit(s1, st[-2::-1])                 # u1 points back from the end
    entry = (s0[0] - lead * u0[0], s0[1] - lead * u0[1], s0[2] + lift)
    exit_ = (s1[0] - lead * u1[0], s1[1] - lead * u1[1], s1[2] + lift)
    return entry, [tuple(p[:3]) for p in st], exit_


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('text', nargs='?', default='가나다')
    ap.add_argument('--cell-mm', type=float, default=30.0, help='글자 칸 크기 [mm] (기본 30: 최대 굵기에 맞춤, 2026-12-12)')
    ap.add_argument('--row', type=int, default=1, help='시작 줄 (1부터)')
    ap.add_argument('--col', type=int, default=1, help='시작 칸 (1부터)')
    ap.add_argument('--line-mm', type=float, help='줄 간격 [mm] (기본 칸 × 1.15)')
    ap.add_argument('--depth-min', type=float, default=0.0, help='가장 가는 획 깊이 [mm, 0점 기준] (기본 0 = 먹이 처음 묻는 곳)')
    ap.add_argument('--depth-max', type=float, help='가장 굵은 획 깊이 [mm, 0점 기준] (기본·한계 zero.max_depth_mm 2.6)')
    ap.add_argument('--speed', type=float, default=40.0, help='획 속도 [mm/s] (기본 40, 2026-12-12 실기)')
    ap.add_argument('--acc', type=float, default=400.0, help='획 가속도 [mm/s²] (기본 400: 40 mm/s까지 2 mm, 공중 진입 안에서 끝남)')
    ap.add_argument('--lead-mm', type=float, default=0.5, help='획 시작 전·끝 뒤 공중 진입·이탈 거리 [mm] (기본 0.5, 3이면 시작 꼬리)')
    ap.add_argument('--lift-mm', type=float, default=3.0, help='진입·이탈점 높이 (획 첫·끝 점 위) [mm] (기본 3)')
    ap.add_argument('--no-const-vel', dest='const_vel', action='store_false', help='등속 옵션 끄기')
    ap.add_argument('--glyphs', help='글자 데이터 파일 (기본 glyph_data 채택안)')
    ap.add_argument('--plan', action='store_true', help='로봇을 움직이지 않고 배치·획만 출력')
    a = ap.parse_args()
    cfg = yaml.safe_load((CONFIG / 'robot.yaml').read_text())
    ws = W.load(CONFIG / 'workspace.json')
    if not ws.get('workspace') or not ws.get('pen_zero'):
        raise SystemExit('workspace.json에 workspace/pen_zero가 없음: calibrate.py workspace → zero 먼저')
    if (ws.get('pen') or {}).get('length_mm') is None:
        raise SystemExit('붓펜 길이 없음: calibrate.py pen --length <그리퍼 손끝→붓 끝 mm> → zero')
    if ws['pen_zero'].get('stale'):
        print('경고: pen_zero가 붓펜 길이·작업면 변경 뒤 다시 재지 않은 값입니다 (calibrate.py zero 권장)')
    pz = ws['pen_zero']
    dlim = pz.get('max_depth_mm', cfg['zero']['max_depth_mm'])
    dmax = dlim if a.depth_max is None else a.depth_max
    if not 0 <= a.depth_min <= dmax <= dlim + 1e-9:
        raise SystemExit(f'깊이 {a.depth_min}~{dmax} mm가 올바르지 않음 (0점 기준, 한계 {dlim} mm)')
    pmin, pmax = pz['offset_mm'] + a.depth_min, pz['offset_mm'] + dmax          # plane-relative press for plan_text
    glyphs = load_glyphs(a.glyphs)
    strokes = plan_text(ws, glyphs, a.text, a.cell_mm, pmin, pmax,
                        row=a.row, col=a.col, line=a.line_mm)
    n = sum(len(s) for s in strokes)
    line = 1.15 * a.cell_mm if a.line_mm is None else a.line_mm
    print(f"'{a.text}' {a.cell_mm:g} mm 칸, 줄 간격 {line:g} mm, 획 {len(strokes)}개 점 {n}개, "
          f"깊이 0점 +{a.depth_min:g}~+{dmax:g} mm (평면 기준 {pmin:+.2f}~{pmax:+.2f}), 속도 {a.speed} mm/s{' 등속' if a.const_vel else ''}, "
          f"진입·이탈 {a.lead_mm:g} mm 앞뒤 {a.lift_mm:g} mm 위")
    for ch, (r_, c_, u, v) in zip(a.text, layout(ws, len(a.text), a.cell_mm, a.row, a.col, a.line_mm)):
        print(f"  '{ch}' {r_}줄 {c_}칸: 종이 좌상단에서 오른쪽 {u:.0f} mm, 아래 {ws['workspace']['size_mm'][1] - v:.0f} mm"
              + (f"  [검사 {glyph_status(ch, glyphs[ch])}]" if ch != ' ' else ''))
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
            entry, pts, exit_ = stroke_path(st, a.lead_mm, a.lift_mm)
            r.travel(entry[0], entry[1], entry[2] + safe)          # movejx in the air
            r.line(*entry)                                         # movel down to the entry point (still in the air)
            r.spline(pts + [exit_], vel=a.speed, acc=a.acc, const_vel=a.const_vel)   # touch, write, leave: no stop
            r.line(exit_[0], exit_[1], exit_[2] + safe)
        print('완료')
    finally:
        r.end()


if __name__ == '__main__':
    main()
