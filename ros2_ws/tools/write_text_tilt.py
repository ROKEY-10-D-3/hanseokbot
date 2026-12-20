"""Write a short text with the brush pen, centered on the paper (test script).

2026-12-15: write_text.py를 이 파일로 합침 (본체). write_text.py는 같은 모듈을 가리키는 호환용 별칭.

붓펜은 늘 기울여 깊게 잡은 상태 (2026-12-15 기본, 12/18 유일한 방식, robot.yaml tilt_grip, pen_station.py pick과 같은 자세): 모든 이동을
그 자세(A 90, B 180 − 30, C 90)로 하고, 붓펜은 수직 그대로라 붓 끝 높이 계산은 같으며 손끝 아래 붓펜 길이만 짧다
(calibrate.py pen --touch를 기울여 잡은 채로 잰 값, 없으면 잡는 z − 거치대 붓 끝 계산값 + 경고).
세로획 끝처리 --end needle(D1 현침, 12/15부터 기본)/hold(D2 수로, 12/14~12/15 기본)/off, 역입 --reverse-mm(서예식 굵기 맞춤 기본).


  python3 ros2_ws/tools/write_text_tilt.py              # 가나다, home → write → home
  python3 ros2_ws/tools/write_text_tilt.py 한석봇 --plan                          # 배치·획만 출력 (로봇 안 움직임)
  python3 ros2_ws/tools/write_text_tilt.py "사랑해 대한민국" --hover-mm 30        # 30 mm 위 허공 시험
  python3 ros2_ws/tools/write_text_tilt.py "가나 다라마" --align top_left --row 2 --col 3   # 예전 방식: 2nd line, 3rd cell, wraps

Layout (default --align center, 2026-12-14): paper_layout.arrange() — word wrap, each line centered, the block
centered vertically, a space inside a line = half a cell. See docs/2026-12-14/PAPER_LAYOUT.md.
Layout --align top_left (before 2026-12-14): rows × columns of square cells inside the writing area (paper minus margin). Columns per row =
floor(area width / cell); line pitch = --line-mm (default 1.15 × cell). Text starts at (--row, --col), fills the
row left to right and wraps to column 1 of the next row. A space leaves its cell empty. Refuses (before
moving) if the text runs below the writing area.

Glyphs: glyph_data adopted robot file (1000 units/em, y down, points [x, y, width] in writing order).
Cell (r, c) top-left = paper (margin + (c−1)·cell, top − margin − (r−1)·line); em y = −880 is the cell top.
Depth (mm below the first-ink height pen_zero) = depth_min + (depth_max − depth_min)·clip(width / width_full).
depth_min defaults to 0 (first ink), depth_max to robot.yaml zero.max_depth_mm (2.2 since 12/13, never deeper: the limit is
stored with pen_zero). Depths are relative to pen_zero, so they stay valid after a pen change.
Cell 30 mm by default (2026-12-12: matches the thickest stroke; 5 cells × 3 rows).
With a LUT (robot.yaml writing.lut or --lut): width mm = width × W/110 (thickest stroke = pen's widest line W) → depth
from the table; --true-width uses cell/1000 instead (only sensible if the cell is about W/110 × 1000).
Each stroke is one movesx: entry point (--lead-mm behind the start along the first direction, --lift-mm above
it; default 0.5 / 3 mm = almost vertical: a slanted 3 / 2 mm entry touched early and left tails, 2026-12-12) -> stroke points -> exit point (ahead of the end, above it). The pen touches and leaves the paper while
moving, so there is no stop on the paper (a stop leaves a big ink dot, 2026-12-12). --const-vel (default)
asks movesx for constant speed (vel_opt=DR_MVS_VEL_CONST, installed DSR_ROBOT2.py; real-robot behaviour
확인 필요).
--resample MM (default 1.5, segments >= 1.05 mm): re-place each stroke's points every MM mm along its length, corners kept, so movesx
gets evenly spaced waypoints (font points: 0.01–15 mm apart). Speed log (default on, --no-log): each stroke runs as
amovesx while the TCP position is polled → ros2_ws/logs/write_<time>.csv and one speed line per stroke.
Needs workspace.json with workspace + pen + pen_zero (calibrate.py workspace, pen, zero).
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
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


def lut_press(lut, offset, dmin, dmax, mm_per_unit=None, w_full=110.0):
    """Width → press through the measured depth↔width table (brush_lut lut.json, one direction's points).

    A point's width in mm is width × mm_per_unit; the depth that draws it is read back from the table
    (2026-12-13: the cell stays 30 mm for the pen, so by default mm_per_unit = W / w_full, the thickest glyph
    stroke = the pen's widest line W at dmax; cell/1000 would put 60 % of the points at dmax)
    (linear interpolation, widths made non-decreasing) and clipped to [dmin, dmax]. Returns press = offset + depth.
    Widths outside the pen's range are clipped: f.clipped counts (thinner, thicker) points.
    """
    d = [p['depth_mm'] for p in lut]
    wd = list(np.maximum.accumulate([p['width_mm'] for p in lut]))
    lo, hi = float(np.interp(dmin, d, wd)), float(np.interp(dmax, d, wd))
    mm_per_unit = hi / w_full if mm_per_unit is None else mm_per_unit

    def f(w, *_):
        target = w * mm_per_unit
        f.clipped[0] += target < lo
        f.clipped[1] += target > hi
        return offset + min(dmax, max(dmin, float(np.interp(target, wd, d))))
    f.range, f.clipped, f.mm_per_unit = (lo, hi), [0, 0], mm_per_unit
    return f


INK_BOTTOM = 1.02   # glyph ink reaches 1.02 × cell below the cell top (em y up to +138 with top at −880)


def grid(size_mm, margin, cell, line=None):
    """Columns × rows of cells that fit the writing area (paper minus margin). → (ncol, nrow).
    The same numbers limit the HMI input (export_layout.py → hmi/static/layout.json); a space takes a cell."""
    pw, ph = size_mm
    line = 1.15 * cell if line is None else line
    ncol = int((pw - 2 * margin) // cell + 1e-9)
    nrow = int((ph - 2 * margin - INK_BOTTOM * cell) // line + 1 + 1e-9)
    return max(ncol, 0), max(nrow, 0)


def layout(ws, n, cell, row=1, col=1, line=None):
    """Cells for n characters from (row, col) with wrapping. → [(row, col, u_left, v_top)] in paper mm."""
    w = ws['workspace']
    m, (pw, ph) = w['margin_mm'], w['size_mm']
    line = 1.15 * cell if line is None else line
    ncol, nrow = grid((pw, ph), m, cell, line)
    if ncol < 1:
        raise ValueError(f'칸 {cell} mm가 쓰기 영역 가로 {pw - 2 * m} mm보다 큼')
    if not (row >= 1 and 1 <= col <= ncol):
        raise ValueError(f'시작 위치 {row}줄 {col}칸이 잘못됨 (한 줄 {ncol}칸)')
    cells = []
    for i in range(n):
        k = (col - 1) + i
        r, c = row + k // ncol, k % ncol + 1
        if r > nrow:
            raise ValueError(f'{n}자가 쓰기 영역({pw - 2 * m}×{ph - 2 * m} mm, {nrow}줄×{ncol}칸)을 넘음: '
                             f'{i + 1}번째 글자가 {r}줄')
        cells.append((r, c, m + (c - 1) * cell, ph - m - (r - 1) * line))
    return cells


def plan_text(ws, glyphs, text, cell, pmin, pmax, w_full=110.0, min_step=0.3, row=1, col=1, line=None, press=None,
              places=None):
    """→ list of strokes, each a list of (x, y, z, press) in the base frame.
    places: [(ch, u_left, v_top, size_mm)] from paper_layout (--align center). None = layout() grid from (row, col)."""
    flat = {**ws, 'pen_zero': None}
    if places is None:
        places = [(ch, u0, vtop, cell) for ch, (_, _, u0, vtop) in zip(text, layout(ws, len(text), cell, row, col, line))]
    strokes = []
    for ch, u0, vtop, size in places:
        s = size / EM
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
                pr = press(wd) if press else press_of(wd, pmin, pmax, w_full)
                out.append((bx, by, W.pen_z(flat, bx, by, pr), pr))
            if out:
                strokes.append(out)
    return strokes


def center_places(ws, text, cell, line):
    """--align center: paper_layout.arrange() (가운데 정렬, 2026-12-14 채택) → [(ch, u_left, v_top, size)], 줄 정보.
    paper_layout은 위쪽 원점(y 아래), write_text는 아래쪽 원점(v 위) → v_top = 종이 세로 − y."""
    import paper_layout as PL
    w = ws['workspace']
    (pw, ph), m = w['size_mm'], w['margin_mm']
    spec = PL.PaperSpec(paper_w=float(pw), paper_h=float(ph), margin=float(m), cell=float(cell),
                        line_ratio=float(line) / float(cell), ink_bottom=INK_BOTTOM)
    r = PL.arrange(text, spec, 'center', hangul_only=False)   # 글자 검사는 글자 데이터로 (main의 missing)
    if not r['ok']:
        raise ValueError('가운데 정렬 배치 실패: ' + '; '.join(r['errors']))
    return [(c['ch'], c['x'], ph - c['y'], c['size']) for c in r['cells']], r['lines']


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


MIN_SEG_MM = 1.05   # movesx refuses constant speed if any segment is < 1 mm ("CONSTANT SPEED IS NOT AVAILABLE ...
                    # Trans-dist near Zero (limit=1mm)") and then runs at ~9 mm/s for a 40 mm/s target (real robot
                    # 2026-12-13: 0.96–0.99 mm segments → 9.5 mm/s; all >= 1.43 mm → 31 mm/s, alarm gone)


def resample(st, step, corner_deg=30.0, min_seg=MIN_SEG_MM):
    """Re-place a stroke's points evenly along its length: [(x, y, z, press), ...] → same, about `step` mm apart.
    Points where the direction turns by >= corner_deg are kept (corners stay sharp) unless that would leave a piece
    shorter than min_seg (the corner is then dropped); each piece is split into equal parts >= step (one part if the
    piece is shorter than step), so no segment is shorter than min_seg except a whole stroke that short.
    All fields are interpolated linearly (z is linear in x, y and press, so this is exact
    for the plane). Why: font points are dense at corners and stroke heads and sparse on straight runs (가 ㅏ: gaps
    0.01–15 mm at 30 mm cells); movesx speed seemed to follow the spacing (2026-12-12, 추정 — check with the log).
    step <= 0 → unchanged."""
    if step <= 0 or len(st) < 2:
        return list(st)
    keep = [0]
    for i in range(1, len(st) - 1):
        a = (st[i][0] - st[i - 1][0], st[i][1] - st[i - 1][1])
        b = (st[i + 1][0] - st[i][0], st[i + 1][1] - st[i][1])
        na, nb = math.hypot(*a), math.hypot(*b)
        if na and nb:
            c = (a[0] * b[0] + a[1] * b[1]) / (na * nb)
            if math.degrees(math.acos(max(-1.0, min(1.0, c)))) >= corner_deg:
                keep.append(i)
    keep.append(len(st) - 1)
    cum_all = [0.0]
    for p, q in zip(st, st[1:]):
        cum_all.append(cum_all[-1] + math.hypot(q[0] - p[0], q[1] - p[1]))
    merged = [keep[0]]
    for i in keep[1:-1]:
        if cum_all[i] - cum_all[merged[-1]] >= min_seg and cum_all[-1] - cum_all[i] >= min_seg:
            merged.append(i)
    merged.append(keep[-1])
    keep = merged
    out = [tuple(st[0])]
    for i0, i1 in zip(keep, keep[1:]):
        seg = st[i0:i1 + 1]
        cum = [0.0]
        for p, q in zip(seg, seg[1:]):
            cum.append(cum[-1] + math.hypot(q[0] - p[0], q[1] - p[1]))
        n = max(1, math.floor(cum[-1] / max(step, min_seg) + 1e-9))
        j = 0
        for k in range(1, n + 1):
            d = cum[-1] * k / n
            while j < len(seg) - 2 and cum[j + 1] < d:
                j += 1
            span = cum[j + 1] - cum[j]
            f = 0.0 if span == 0 else (d - cum[j]) / span
            out.append(tuple(p + f * (q - p) for p, q in zip(seg[j], seg[j + 1])))
    # chords across bends are shorter than the arc: drop points closer than min_seg (straight-line) to the last kept
    # one; the end point always stays (its predecessor goes instead)
    res = [out[0]]
    for q in out[1:]:
        if math.hypot(q[0] - res[-1][0], q[1] - res[-1][1]) >= min_seg:
            res.append(q)
    if res[-1] != out[-1]:
        if len(res) > 1 and math.hypot(out[-1][0] - res[-1][0], out[-1][1] - res[-1][1]) < min_seg:
            res.pop()
        res.append(out[-1])
    return res


def drag_comp(st, k, offset, ramp_mm=2.0, tan_mm=1.5, min_seg=MIN_SEG_MM):
    """끌림 보상 (12/13): a pressed brush tip trails the fingertip by about lag = k × depth (depth = press − offset,
    mm below first ink), so the ink path is the command path pulled back along the motion (on a curve the trailing
    tip runs on a smaller circle: ㅇ came out like a 6). Each point is moved ahead along its smoothed direction
    (points within tan_mm before/after) by lag; the lag grows from 0 over the first ramp_mm (the tip lands
    unbent) and stays full to the end (the stroke reaches its end). On a circle of radius r this gives radius
    sqrt(r² + lag²) turned ahead, which a trailing tip draws as r. z is kept (plane height changes < 0.01 mm).
    Points closer than min_seg after the move are dropped (movesx constant speed). k <= 0 → unchanged."""
    if k <= 0 or len(st) < 2:
        return list(st)
    cum = [0.0]
    for a, b in zip(st, st[1:]):
        cum.append(cum[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))
    out = []
    for i, p in enumerate(st):
        j0 = max([j for j in range(i + 1) if cum[i] - cum[j] >= tan_mm] or [0])
        j1 = min([j for j in range(i, len(st)) if cum[j] - cum[i] >= tan_mm] or [len(st) - 1])
        dx, dy = st[j1][0] - st[j0][0], st[j1][1] - st[j0][1]
        n = math.hypot(dx, dy)
        lag = k * max(0.0, p[3] - offset) * (min(1.0, cum[i] / ramp_mm) if ramp_mm > 0 else 1.0)
        ux, uy = (dx / n, dy / n) if n > 1e-9 else (0.0, 0.0)
        out.append((p[0] + lag * ux, p[1] + lag * uy) + tuple(p[2:]))
    res = [out[0]]
    for q in out[1:-1]:
        if math.hypot(q[0] - res[-1][0], q[1] - res[-1][1]) >= min_seg:
            res.append(q)
    if len(res) > 1 and math.hypot(out[-1][0] - res[-1][0], out[-1][1] - res[-1][1]) < min_seg:
        res.pop()
    res.append(out[-1])
    return res


def turn_rate(st, window=3.0):
    """Per point: how fast the path turns [deg/mm] = direction change between the chord window/2 mm before and
    the chord window/2 mm after the point, divided by window. Ends use what exists (0 where a side is missing)."""
    n = len(st)
    if n < 3:
        return [0.0] * n
    cum = [0.0]
    for p, q in zip(st, st[1:]):
        cum.append(cum[-1] + math.hypot(q[0] - p[0], q[1] - p[1]))
    half, out = window / 2.0, []
    for i in range(n):
        j = i
        while j > 0 and cum[i] - cum[j] < half:
            j -= 1
        k = i
        while k < n - 1 and cum[k] - cum[i] < half:
            k += 1
        a = (st[i][0] - st[j][0], st[i][1] - st[j][1])
        b = (st[k][0] - st[i][0], st[k][1] - st[i][1])
        na, nb = math.hypot(*a), math.hypot(*b)
        if not na or not nb:
            out.append(0.0)
            continue
        c = max(-1.0, min(1.0, (a[0] * b[0] + a[1] * b[1]) / (na * nb)))
        out.append(math.degrees(math.acos(c)) / (max(window, cum[k] - cum[j]) / 2.0))   # chord midpoints ~ window/2 apart
    return out


def is_ring(st, gap=1.0, min_len=8.0):
    """닫힌 획(ㅇ·ㅎ의 동그라미): 시작점과 끝점이 gap mm 안이고 길이가 min_len mm 이상."""
    if len(st) < 4 or math.dist(st[0][:2], st[-1][:2]) > gap:
        return False
    return sum(math.dist(p[:2], q[:2]) for p, q in zip(st, st[1:])) >= min_len


def curve_ease(st, offset, k, full_deg_per_mm=12.0, window=3.0, sustain=2.0, ring=True):
    """곡선 누름 줄이기 (12/15 ㅇ 물방울): where the path turns fast the pressed brush swings round like a drop and
    the line gets thicker than on a straight run at the same depth. Depth (press − offset) × (1 − k × s), s = turn
    rate / full_deg_per_mm clipped to 0..1 (12 °/mm ≈ a circle of radius 4.8 mm = ㅇ at 25 mm cells: full cut).
    Only SUSTAINED turning counts: a point's rate is the lowest rate within ±sustain mm, so a single corner or a
    stroke-head hook (turning in one place, straight on both sides) is left alone and a ring keeps its rate.
    z follows the press (same x, y). k <= 0 → unchanged.
    ring: a closed stroke (is_ring) is read as a loop, so the cut holds up to both ends. Without it the ends count
    as not turning (one side missing) and the last 2-3 mm of ㅇ went back to full depth (12/15: 1.15 → 1.6 mm).
    ring=False = the 12/15 20:54 run (compare_log)."""
    if k <= 0 or len(st) < 3:
        return list(st)
    if ring and is_ring(st):
        body = list(st[:-1])                                    # 끝점 ≈ 시작점 → 하나만 두고 세 바퀴 이어 가운데 바퀴를 씀
        n = len(body)
        loop = curve_ease(body * 3, offset, k, full_deg_per_mm, window, sustain, ring=False)
        ratio = [(q[3] - offset) / (p[3] - offset) if p[3] > offset else 1.0 for p, q in zip(body, loop[n:2 * n])]
        out = []
        for p, r in zip(st, ratio + ratio[:1]):
            press = offset + (p[3] - offset) * r if p[3] > offset else p[3]
            out.append((p[0], p[1], p[2] + (p[3] - press), press) + tuple(p[4:]))
        return out
    raw = turn_rate(st, window)
    cum = [0.0]
    for p, q in zip(st, st[1:]):
        cum.append(cum[-1] + math.hypot(q[0] - p[0], q[1] - p[1]))
    rates = [min(r for r, c in zip(raw, cum) if abs(c - cum[i]) <= sustain) for i in range(len(st))]
    out = []
    for p, r in zip(st, rates):
        if p[3] <= offset:
            out.append(tuple(p))
            continue
        s_ = min(1.0, r / full_deg_per_mm)
        press = offset + (p[3] - offset) * (1.0 - k * s_)
        out.append((p[0], p[1], p[2] + (p[3] - press), press) + tuple(p[4:]))
    return out


def start_slope(st, offset, slope):
    """시작 깊이 경사 (경로 v2 B1, Zingrebe 2023: dropping the brush straight down leaves an ink blob, so the start
    pressure is limited): depth (press − offset, below first ink) is capped at slope × path length from the start,
    so the brush lands at first-ink height ON the start point and presses in gradually INSIDE the stroke (12/13 ⑧
    --land-mm put the slope before the start and left tails). z follows the press change (z = plane − press + pen
    length at the same x, y). slope <= 0 → unchanged."""
    if slope <= 0 or len(st) < 2:
        return list(st)
    out, cum = [], 0.0
    for i, p in enumerate(st):
        if i:
            cum += math.hypot(p[0] - st[i - 1][0], p[1] - st[i - 1][1])
        press = min(p[3], offset + slope * cum) if p[3] > offset else p[3]
        out.append((p[0], p[1], p[2] + (p[3] - press), press) + tuple(p[4:]))
    return out


def slope_for(st, slope, ring_slope):
    """획의 시작 깊이 경사: 닫힌 획(ㅇ)은 ring_slope (얕은 시작이 닫히는 끝과 맞붙어 눈에 띔, 12/15), 나머지는 slope.
    ring_slope 0 = 구분 안 함."""
    return ring_slope if ring_slope > 0 and is_ring(st) else slope


def reverse_entry(st, ws, offset, dist=1.5, side=0.4, ratio=0.5, min_len=None):
    """역입 (12/13): the brush lands a little AHEAD on the stroke's own path and first moves backwards to the start,
    then turns and writes the stroke over that same piece, so the landing mark is hidden inside the stroke and the
    head is drawn by a moving brush. Prepends one point A = start + dist·u + side·dist·n (u = first direction from
    the start, n = u turned left, i.e. paper-up for a left→right stroke; the small side offset keeps the turn below
    180° so the spline does not loop at a cusp) at depth ratio × the start depth (light touch). z of A is recomputed
    for the plane. Strokes shorter than min_len (default 2·dist) are left as they are. dist <= 0 → unchanged."""
    if dist <= 0 or len(st) < 2:
        return list(st)
    cum, j = 0.0, 1
    while j < len(st) and math.hypot(st[j][0] - st[0][0], st[j][1] - st[0][1]) < 1.0:
        j += 1
    total = sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(st, st[1:]))
    if j >= len(st) or total < (2 * dist if min_len is None else min_len):
        return list(st)
    dx, dy = st[j][0] - st[0][0], st[j][1] - st[0][1]
    n = math.hypot(dx, dy)
    ux, uy = dx / n, dy / n
    ax, ay = st[0][0] + dist * (ux - side * uy), st[0][1] + dist * (uy + side * ux)
    press = offset + ratio * max(0.0, st[0][3] - offset)
    flat = {**ws, 'pen_zero': None}
    return [(ax, ay, W.pen_z(flat, ax, ay, press), press)] + list(st)


def head_width(st, offset, lut_rows, within=3.0):
    """Font target width [mm] at a stroke's head = width (measured table) at the deepest press within the first
    `within` mm, BEFORE the start slope thins the head. No table → None."""
    if not lut_rows or len(st) < 2:
        return None
    c = _cum(st)
    d = max(p[3] - offset for p, ci in zip(st, c) if ci <= within)
    dd = [r['depth_mm'] for r in lut_rows]
    ww = list(np.maximum.accumulate([r['width_mm'] for r in lut_rows]))
    return float(np.interp(d, dd, ww))


def reverse_back(st, ws, offset, width, k=0.5, max_mm=1.5, side_k=0.12, depth=0.2, min_seg=MIN_SEG_MM):
    """역입, 서예 방식 (逆锋入笔, Guo 2025), 획 굵기에 맞춤 (12/14 실기: 고정 1~2.5 mm·옆 0.5 mm는 가는 획 머리
    밖으로 궤적이 드러남 → 굵기 비례로).
    The brush lands INSIDE the stroke a little ahead of the start S (P), sweeps backwards PAST S by
    d = k × head width (capped at max_mm) to B at a shallow depth (`depth` mm below first ink), then writes the
    stroke on from its second point (S itself is skipped). So the reverse goes only about half the head width
    behind S (inside the font's rounded head) and the landing mark is covered by the stroke.
    Segment lengths stay >= min_seg (movesx constant speed, 12/13 ⑤): P sits a = max(0.3, min_seg − d) mm ahead of S.
    Sideways: P is e = side_k × width to the right, B e to the left (u = stroke direction), so the turn at B is
    about 165° rather than a full 180° fold (12/13 ⑪) while staying inside the stroke.
    → (stroke, d) — unchanged and d = 0 when the head is too thin/short or there is no width."""
    if not width or len(st) < 3:
        return list(st), 0.0
    j = 1
    while j < len(st) and math.hypot(st[j][0] - st[0][0], st[j][1] - st[0][1]) < 1.0:
        j += 1
    if j >= len(st):
        return list(st), 0.0
    dx, dy = st[j][0] - st[0][0], st[j][1] - st[0][1]
    n = math.hypot(dx, dy)
    ux, uy = dx / n, dy / n
    nx, ny = -uy, ux                                     # left of the stroke direction
    d = min(max_mm, k * width)
    if d < 0.2:
        return list(st), 0.0
    a = max(0.3, min_seg - d)
    e = side_k * width
    sx, sy = st[0][0], st[0][1]
    px, py = sx + a * ux - e * nx, sy + a * uy - e * ny
    bx, by = sx - d * ux + e * nx, sy - d * uy + e * ny
    rest = list(st[1:])
    while rest and math.hypot(rest[0][0] - bx, rest[0][1] - by) < min_seg:
        rest.pop(0)
    if len(rest) < 1:
        return list(st), 0.0
    flat = {**ws, 'pen_zero': None}
    p0 = (px, py, W.pen_z(flat, px, py, st[0][3]), st[0][3])           # land at the start's depth (first ink)
    press = offset + max(0.0, depth)
    return [p0, (bx, by, W.pen_z(flat, bx, by, press), press)] + rest, d


def _cum(st):
    c = [0.0]
    for a, b in zip(st, st[1:]):
        c.append(c[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))
    return c


def vertical_stroke(st, ws, min_len=5.0, ratio=2.5, straight=0.85):
    """세로획: goes DOWN the paper at least min_len mm, sideways less than 1/ratio of that (within ≈ ±22° of
    straight down), and nearly straight (start→end chord ≥ straight × path length): ㅣ·ㅏ·ㅓ·ㅜ 기둥 (0.92~0.98),
    ㅁ·ㅂ 세로. Not ㄱ (가로 → 세로 꺾임, chord ≈ 0.5 × path), ㅅ 삐침/오른쪽 획, 가로획, upward strokes."""
    if len(st) < 2:
        return False
    if math.hypot(st[-1][0] - st[0][0], st[-1][1] - st[0][1]) < straight * _cum(st)[-1]:
        return False
    o = np.array(W.paper_to_base(ws, 0.0, 0.0))
    right = np.array(W.paper_to_base(ws, 1.0, 0.0)) - o
    up = np.array(W.paper_to_base(ws, 0.0, 1.0)) - o
    down, right = -up / np.linalg.norm(up), right / np.linalg.norm(right)
    d = np.array([st[-1][0] - st[0][0], st[-1][1] - st[0][1]])
    dv, dh = float(d @ down), float(d @ right)
    return dv >= min_len and abs(dh) * ratio < dv


def needle_end(st, offset, taper):
    """세로획 끝처리 D1 현침 (12/14 세로획 시험 write_text_vtest.py에서 고름, 그 파일은 12/18 지움): over the last `taper` mm (at most half the stroke) the depth
    falls in a straight line from its value there to 0 at the end; the brush keeps moving while it lifts slowly
    (the font's own tail is about 5 mm). Normal exit (ahead of the end). 12/14 '사' test (vertical grip): the
    hooked tail stayed — tried again here with the tilted, deeper grip. z follows the press change."""
    c = _cum(st)
    L = c[-1]
    taper = min(taper, 0.5 * L)
    if taper <= 0 or len(st) < 2:
        return list(st)
    i = next(k for k in range(1, len(st)) if c[k] >= L - taper)
    f = 0.0 if c[i] == c[i - 1] else (L - taper - c[i - 1]) / (c[i] - c[i - 1])
    d0 = st[i - 1][3] + f * (st[i][3] - st[i - 1][3]) - offset
    out = []
    for p, ci in zip(st, c):
        if ci >= L - taper:
            press = offset + max(0.0, d0 * (L - ci) / taper)
            p = (p[0], p[1], p[2] + (p[3] - press), press) + tuple(p[4:])
        out.append(p)
    return out


def hold_end(st, offset, keep):
    """세로획 끝처리 (D2 수로, 2026-12-14 채택): after the deepest point of the last 40 % of the stroke, depth
    (press − offset) stays ≥ keep × that depth to the end; the caller then lifts straight up over the end point
    (exit lead 0). Why: the font's 세로 기둥 ends with a ~5 mm taper (깊이 1.8 → 0) that was drawn while moving and
    lifting a bent brush → hooked, wobbling tails; holding the depth and lifting in place gives a round end
    (docs/2026-12-14/TROUBLESHOOTING.md ①). z follows the press change. keep <= 0 → unchanged."""
    if keep <= 0 or len(st) < 2:
        return list(st)
    c = _cum(st)
    tail = [i for i, ci in enumerate(c) if ci >= 0.6 * c[-1]]
    if not tail:
        return list(st)
    i_max = max(tail, key=lambda i: st[i][3])
    floor = offset + keep * max(0.0, st[i_max][3] - offset)
    return [(p[0], p[1], p[2] + (p[3] - max(p[3], floor)), max(p[3], floor)) + tuple(p[4:]) if i >= i_max else p
            for i, p in enumerate(st)]


def gaps(strokes):
    """Point spacing [mm, xy] over all strokes → (min, median, max), or None."""
    g = sorted(math.hypot(b[0] - a[0], b[1] - a[1]) for st in strokes for a, b in zip(st, st[1:]))
    return (g[0], g[len(g) // 2], g[-1]) if g else None


def speed_profile(samples, min_dt=0.05):
    """[(t, x, y, z), ...] → [(t, v mm/s)]: speed over windows of at least min_dt s (one service round trip is
    noisy). Repeated identical samples (stale pose, case ⑭) simply widen the window."""
    out, j = [], 0
    for i in range(1, len(samples)):
        while j < i - 1 and samples[i][0] - samples[j + 1][0] >= min_dt:
            j += 1
        dt = samples[i][0] - samples[j][0]
        if dt >= min_dt:
            out.append((samples[i][0], math.dist(samples[i][1:], samples[j][1:]) / dt))
    return out


def speed_summary(samples, target):
    """One stroke's log → dict: samples, mean sample interval [ms], duration [s], path [mm], speed mean / p10 / p90 /
    max [mm/s], share of time more than 20 % off the target speed (accel/decel at both ends included)."""
    if len(samples) < 2:
        return None
    prof = speed_profile(samples)
    vs = sorted(v for _, v in prof)
    dur = samples[-1][0] - samples[0][0]
    path = sum(math.dist(a[1:], b[1:]) for a, b in zip(samples, samples[1:]))
    q = (lambda f: vs[min(len(vs) - 1, int(f * len(vs)))]) if vs else (lambda f: float('nan'))
    off = sum(1 for v in vs if abs(v - target) > 0.2 * target) / len(vs) if vs else float('nan')
    return {'n': len(samples), 'dt_ms': 1000 * dur / (len(samples) - 1), 'dur_s': dur, 'path_mm': path,
            'mean': path / dur if dur else float('nan'), 'p10': q(0.1), 'p90': q(0.9), 'max': vs[-1] if vs else float('nan'),
            'off20': off}


def write_log(path, meta, logs):
    """CSV: '# key: value' header lines, then stroke,t_s,x,y,z (t from each stroke's first sample)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        for k, v in meta.items():
            f.write(f'# {k}: {v}\n')
        f.write('stroke,t_s,x,y,z\n')
        for k, s in enumerate(logs, 1):
            for t, x, y, z in s:
                f.write(f'{k},{t - s[0][0]:.4f},{x:.3f},{y:.3f},{z:.3f}\n')


def stroke_path(st, lead, lift, min_dir=1.0, ink_z=None, exit_lead=None):
    """-> (entry, points, exit) for one stroke [(x, y, z, press), ...] in base mm: entry = lead mm behind the
    start along the first direction (first point >= min_dir away), lift mm higher; exit likewise past the end.
    ink_z: function (x, y) -> TCP z with the tip at first-ink height. Given, entry/exit are lift mm above THAT
    height (--land-mm, 12/13 ⑧) instead of above the pressed first/last point, so the movel ends just above the
    paper and the spline only drops lift + depth.
    exit_lead: horizontal distance of the exit point past the end (default lead). 획 끝 들기 (12/13 저녁 시험):
    the logs showed the tip still on paper ~0.5 mm past the end (it rises while moving lead mm forward); 0 lifts
    straight up from the end point. If that leg is shorter than MIN_SEG_MM, the exit goes higher, not further."""
    def unit(a, pts):
        for b in pts:
            d = math.hypot(b[0] - a[0], b[1] - a[1])
            if d >= min_dir:
                return (b[0] - a[0]) / d, (b[1] - a[1]) / d
        return 0.0, 0.0
    s0, s1 = st[0], st[-1]
    u0 = unit(s0, st[1:]); u1 = unit(s1, st[-2::-1])                 # u1 points back from the end
    ex, ey = s0[0] - lead * u0[0], s0[1] - lead * u0[1]
    el = lead if exit_lead is None else exit_lead
    xx, xy = s1[0] - el * u1[0], s1[1] - el * u1[1]
    if ink_z is None:
        entry, exit_ = (ex, ey, s0[2] + lift), (xx, xy, s1[2] + lift)
    else:
        entry, exit_ = (ex, ey, ink_z(ex, ey) + lift), (xx, xy, ink_z(xx, xy) + lift)
    # movesx refuses constant speed if any segment is < 1 mm (MIN_SEG_MM, 12/13 ⑤). Low entries (--land-mm 0.5,
    # lead 0.5 → 0.71 mm) did exactly that: 12/13 ⑧ test 3 ran at ~6 mm/s instead of 20. Push entry/exit further
    # back along the stroke direction (same height) until the segment is long enough.
    def stretch(pt, s, u):
        d = math.dist(pt, s[:3])
        if d >= MIN_SEG_MM or (u[0] == 0.0 and u[1] == 0.0):
            return pt
        h = pt[2] - s[2]
        need = math.sqrt(max(0.0, MIN_SEG_MM ** 2 - h * h))                   # horizontal distance required
        return (s[0] - need * u[0], s[1] - need * u[1], pt[2])
    def raise_(pt, s):
        if math.dist(pt, s[:3]) >= MIN_SEG_MM:
            return pt
        d = math.hypot(pt[0] - s[0], pt[1] - s[1])
        return (pt[0], pt[1], s[2] + math.sqrt(max(0.0, MIN_SEG_MM ** 2 - d * d)))
    entry = stretch(entry, s0, u0)
    exit_ = stretch(exit_, s1, u1) if exit_lead is None else raise_(exit_, s1)
    return entry, [tuple(p[:3]) for p in st], exit_


def warmup_strokes(ws, press, length=20.0, top_mm=15.0, n=1, gap=5.0, step=1.5):
    """길들이기 선 (12/13 ③: 처음 긋는 선이 가늚 = 붓이 덜 풀림): n short horizontal lines top_mm below the paper
    top, centred left-right as a group (the paper's corner fixtures are at the corners), gap mm apart. Where:
    place_warmup() (inside the writing area since 2026-12-15 — the margin is never inked). → strokes [(x, y, z, press), ...] like
    plan_text's. press is plane-relative."""
    w = ws['workspace']
    pw, ph = w['size_mm']
    flat = {**ws, 'pen_zero': None}
    k = max(1, int(length // step))
    u_left = pw / 2 - (n * length + (n - 1) * gap) / 2
    out = []
    for j in range(n):
        st = []
        for i in range(k + 1):
            u, v = u_left + j * (length + gap) + length * i / k, ph - top_mm
            bx, by = W.paper_to_base(ws, u, v)
            st.append((bx, by, W.pen_z(flat, bx, by, press), press))
        out.append(st)
    return out



WARMUP_EDGE_MM = 2.0      # 길들이기 선 중심: 쓰기 영역 위·아래 가장자리에서 이만큼 안쪽 (선 반폭 약 0.75 mm + 여유)
WARMUP_CLEAR_MM = 3.0     # 길들이기 선 중심 ↔ 글자 중심선 최소 거리 (두 먹 반폭 약 0.75 + 1.0 + 여유)


PAD_STATE = Path(__file__).resolve().parent.parent / 'state' / 'warmup_pad.json'


def load_pad(cfg):
    """robot.yaml warmup_pad (12/15 연습지) → dict, or None when u_left_mm is not set (= 예전처럼 종이 안)."""
    pad = (cfg or {}).get('warmup_pad') or {}
    return pad if pad.get('u_left_mm') is not None else None


def pad_warmup(ws, pad, press, length, n=1, advance=True, state=PAD_STATE):
    """길들이기 선을 연습지에 (12/15): the practice sheet lies left of the paper (reading view) on the same table;
    lines go only in its top-left corner (its right half is next to the fixture). Each run uses the next row
    (pad.rows rows, pad.pitch_mm apart, from pad.inset_mm below/right of the sheet's top-left corner), then starts
    over. Heights: the paper's plane extended (the sheet is outside the clear file: ~0.1-0.2 mm lower, fine at
    depth 1.0). → (strokes, row). advance=False (--plan) → the row is not used up."""
    u_left, v_top = float(pad['u_left_mm']), float(pad.get('v_top_mm', ws['workspace']['size_mm'][1]))
    inset, rows, pitch = float(pad.get('inset_mm', 15.0)), int(pad.get('rows', 8)), float(pad.get('pitch_mm', 5.0))
    max_u = float(pad.get('max_u_mm', 100.0))          # 왼쪽 위만: 연습지 왼쪽 끝에서 이 안쪽까지만
    gap = 5.0
    if inset + n * length + (n - 1) * gap > max_u:
        raise SystemExit(f'연습지 길들이기 선 {n}개 × {length:g} mm가 왼쪽 {max_u:g} mm 안에 안 들어감')
    try:
        row = int(json.loads(Path(state).read_text()).get('next', 0)) % rows
    except (OSError, ValueError):
        row = 0
    if advance:
        Path(state).parent.mkdir(parents=True, exist_ok=True)
        Path(state).write_text(json.dumps({'next': (row + 1) % rows, 'time': time.strftime('%Y-%m-%d %H:%M:%S')}) + '\n')
    flat = {**ws, 'pen_zero': None}
    step = 1.5
    k = max(1, int(length // step))
    v = v_top - inset - row * pitch
    out = []
    for j in range(n):
        st = []
        for i in range(k + 1):
            u = u_left + inset + j * (length + gap) + length * i / k
            bx, by = W.paper_to_base(ws, u, v)
            st.append((bx, by, W.pen_z(flat, bx, by, press), press))
        out.append(st)
    return out, row


def place_warmup(ws, strokes, press, length, n, top_mm=None):
    """길들이기 선 위치 고르기 (2026-12-15, 여백 25 mm·여백에는 붓펜이 닿지 않음): inside the writing area, first the
    top band (WARMUP_EDGE_MM below the area's top edge), else the bottom band, whichever is >= WARMUP_CLEAR_MM away
    from every glyph point; top_mm given → only that (must be inside the area). → (strokes, top_mm, clearance).
    No room (e.g. 3 full rows) → SystemExit: write without --warmup or warm up on a test sheet."""
    u0, v0, u1, v1 = W.writing_area(ws)
    ph = ws['workspace']['size_mm'][1]
    lo, hi = (ph - v1) + WARMUP_EDGE_MM, (ph - v0) - WARMUP_EDGE_MM        # allowed top_mm range (from the paper top)
    cands = [top_mm] if top_mm is not None else [lo, hi]
    for t in cands:
        if not lo - 1e-9 <= t <= hi + 1e-9:
            raise SystemExit(f'--warmup-top-mm {t:g}: 쓰기 영역 안({lo:g}~{hi:g} mm)이어야 함 (여백에는 붓펜이 닿지 않음)')
        warm = warmup_strokes(ws, press, length, t, n)
        gap = clearance(strokes, warm) if strokes else math.inf
        if gap >= WARMUP_CLEAR_MM:
            return warm, t, gap
    raise SystemExit(f'길들이기 선을 놓을 빈 곳이 없음 (쓰기 영역 위·아래 모두 글자와 {WARMUP_CLEAR_MM:g} mm 안): '
                     f'--warmup 없이 쓰거나, 시험 종이에서 길들인 뒤 작품 종이로 바꾸기')


def ink_outside(ws, groups, offset, lut_rows=None, tol=0.05):
    """여백 침범 검사 (2026-12-15): every point that leaves ink (press > first-ink offset) must keep its ink disc
    (half the width at that depth: measured table, else 0.6 mm) inside the writing area. groups: {name: strokes}.
    → [(name, stroke no., u, v, mm into the margin)] (empty = OK)."""
    u0, v0, u1, v1 = W.writing_area(ws)
    if lut_rows:
        dd = [r['depth_mm'] for r in lut_rows]
        ww = list(np.maximum.accumulate([r['width_mm'] for r in lut_rows]))
        half = lambda d: float(np.interp(d, dd, ww)) / 2                    # noqa: E731
    else:
        half = lambda d: 0.6                                                # noqa: E731
    bad = []
    for name, sts in groups.items():
        for k, st in enumerate(sts or [], 1):
            for p in st:
                d = p[3] - offset
                if d <= 1e-6:
                    continue
                u, v = W.base_to_paper(ws, p[0], p[1])
                r = half(d)
                over = max(u0 - (u - r), (u + r) - u1, v0 - (v - r), (v + r) - v1)
                if over > tol:
                    bad.append((name, k, u, v, over))
    return bad


def mark_strokes(ws, press, arm=4.0, step=2.0):
    """기준 표식 (12/13, 사진 측정용 — 로봇은 카메라를 쓰지 않음, 사진은 오프라인 채점만): an L at each corner of the
    writing area (paper inset margin_mm on every side), arms arm mm pointing INTO the area along its edges. Inward
    only, so nothing comes closer to the paper corners than the 20 mm margin (12/11 ①: at 15 mm the gripper touched
    the corner fixture). The L corners are known in the robot frame, so a photo can be rectified to robot paper mm
    (homography) independently of where the paper edge lies. → (strokes like plan_text's, [(u, v) corner] in paper mm,
    order TL, TR, BR, BL). press is plane-relative."""
    w = ws['workspace']
    m, (pw, ph) = w['margin_mm'], w['size_mm']
    flat = {**ws, 'pen_zero': None}
    k = max(1, int(round(arm / step)))
    m += W.MARK_INSET_MM               # 2026-12-15: ㄱ자 꼭짓점을 조금 안쪽으로 → 먹이 여백에 안 닿음 (score_photo도 같은 값)
    corners = [(m, ph - m, 1, -1), (pw - m, ph - m, -1, -1), (pw - m, m, -1, 1), (m, m, 1, 1)]
    out = []
    for u, v, du, dv in corners:
        pts = [(u, v + dv * arm * (1 - i / k)) for i in range(k)] + [(u + du * arm * i / k, v) for i in range(k + 1)]
        st = []
        for pu, pv in pts:
            bx, by = W.paper_to_base(ws, pu, pv)
            st.append((bx, by, W.pen_z(flat, bx, by, press), press))
        out.append(st)
    return out, [(u, v) for u, v, _, _ in corners]


def clearance(strokes, marks):
    """Smallest xy distance [mm] between any point of strokes and any segment of marks (both base-frame strokes)."""
    best = math.inf
    for mk in marks:
        for a, b in zip(mk, mk[1:]):
            ax, ay = b[0] - a[0], b[1] - a[1]
            n2 = ax * ax + ay * ay
            for st in strokes:
                for p in st:
                    t = 0.0 if n2 == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * ax + (p[1] - a[1]) * ay) / n2))
                    best = min(best, math.hypot(p[0] - a[0] - t * ax, p[1] - a[1] - t * ay))
    return best


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('text', nargs='?', default='가나다')
    ap.add_argument('--cell-mm', type=float, help='글자 칸 크기 [mm] (기본 robot.yaml writing.cell_mm = 25)')
    ap.add_argument('--align', choices=('center', 'top_left'), default='center',
                    help='글자 배치: center = 가운데 정렬(기본, paper_layout.py, 어절 단위 줄바꿈·줄 안 띄어쓰기 반 칸), '
                         'top_left = 예전 방식(왼쪽 위 칸부터, --row·--col)')
    ap.add_argument('--hover-mm', type=float, default=None, metavar='MM',
                    help='모든 점(획·진입·이탈·표식·길들이기)을 MM 위로 올려 씀. 기본 robot.yaml tilt_grip.hover_mm '
                         '(12/15 0.6 → 지금 0: 그 높이를 pen_zero에 넣음). '
                         '0 = 올리지 않음, 30 = 허공 시험 (종이에 안 닿음)')
    ap.add_argument('--row', type=int, default=1, help='시작 줄 (1부터, --align top_left에서만)')
    ap.add_argument('--col', type=int, default=1, help='시작 칸 (1부터, --align top_left에서만)')
    ap.add_argument('--line-mm', type=float, help='줄 간격 [mm] (기본 칸 × robot.yaml writing.line_ratio 1.15)')
    ap.add_argument('--depth-min', type=float, default=0.0, help='가장 가는 획 깊이 [mm, 0점 기준] (기본 0 = 먹이 처음 묻는 곳)')
    ap.add_argument('--depth-max', type=float, help='가장 굵은 획 깊이 [mm, 0점 기준] (기본·한계 zero.max_depth_mm 2.2)')
    ap.add_argument('--lut', help='깊이↔굵기 측정표 lut.json (기본 robot.yaml writing.lut). none이면 깊이 직선 비례')
    ap.add_argument('--true-width', action='store_true',
                    help='획 굵기를 칸과 같은 배율(칸/1000 mm)로. 기본은 가장 굵은 획 = 붓 최대 굵기 (25~30 mm 칸에선 기본 권장)')
    ap.add_argument('--speed', type=float, default=6.0, help='획 속도 [mm/s] (기본 6: 12/13 ⑧ 시험 3 느린 쪽이 더 고움(사용자 결정). 이전 20, 40은 반동·떨림. 측정표는 20 mm/s로 잼)')
    ap.add_argument('--acc', type=float, default=100.0, help='획 가속도 [mm/s²] (기본 100: 20 mm/s까지 2 mm, 12/13 400→100)')
    ap.add_argument('--approach-speed', type=float, default=10.0,
                    help='획 전 내리기·획 후 올리기 속도 [mm/s] (기본 10: 12/13 robot.yaml fine_l 30은 너무 빠름)')
    ap.add_argument('--approach-acc', type=float, default=30.0, help='내리기·올리기 가속 [mm/s²] (기본 30)')
    ap.add_argument('--smooth-air', action=argparse.BooleanOptionalAction, default=False,
                    help='부드러운 공중 이동 (12/15): 획 끝 → 위로 → 다음 획 위 → 내려가기를 moveb 한 번으로 이어 '
                         '모서리에서 멈추지 않음 (기본 끔 = movel·movejx·movel). --no-smooth-air = 설정 파일에서 켰어도 끔')
    ap.add_argument('--text-join', action=argparse.BooleanOptionalAction, default=False,
                    help='획 멈춤 없이 잇기 (12/16): 여러 획을 둥근 공중 길로 이어 한 번에 씀. 로봇 노드와 같은 코드'
                         '(robot_io.write_joined). --smooth-air보다 우선. 획별 속도 기록은 안 남음. 실기 1회')
    ap.add_argument('--text-join-speed', type=float, default=30.0, help='--text-join 공중 속도 [mm/s] (기본 30)')
    ap.add_argument('--text-join-up-mm', type=float, default=4.0, help='--text-join 드는 높이 [mm] (기본 4)')
    ap.add_argument('--air-speed', type=float, default=30.0, help='--smooth-air 이동 속도 [mm/s] (기본 30)')
    ap.add_argument('--air-acc', type=float, default=100.0, help='--smooth-air 가속 [mm/s²] (기본 100)')
    ap.add_argument('--air-radius', type=float, default=2.0, help='--smooth-air 모서리 블렌딩 반지름 [mm] (기본 2, 위로 높이의 절반까지)')
    ap.add_argument('--lead-mm', type=float, default=0.5, help='획 시작 전·끝 뒤 공중 진입·이탈 거리 [mm] (기본 0.5, 3이면 시작 꼬리)')
    ap.add_argument('--lift-mm', type=float, default=3.0, help='진입·이탈점 높이 (획 첫·끝 점 위) [mm] (기본 3)')
    ap.add_argument('--land-mm', type=float, metavar='MM',
                    help='닿기 개선(12/13 ⑧, 시험): 진입·이탈점을 첫 먹 높이 위 MM에 둠(기본: 획 첫·끝 점 위 --lift-mm). '
                         'movel(--approach-speed)이 종이 바로 위에서 멈추고 스플라인 안의 높이 차이가 작아짐. '
                         '--lead-mm 1.5~2와 함께 (닿는 기울기 완만, 꼬리 = lead × MM/(MM+깊이))')
    ap.add_argument('--exit-lead-mm', type=float, metavar='MM',
                    help='획 끝 들기(12/13 저녁, 시험): 이탈점을 끝점 뒤 MM에 둠(기본: --lead-mm). 0 = 끝점 바로 위로 들기. '
                         '로그상 끝점 뒤 약 0.5 mm까지 닿아 있었음(앞으로 가면서 올라감). 이탈 구간이 1.05 mm보다 짧으면 더 높이 듦')
    ap.add_argument('--marks', action='store_true',
                    help='기준 표식: 쓰기 영역 네 꼭짓점(여백선에서 0.75 mm 안쪽)에 안쪽으로 뻗는 ㄱ자 4개를 글씨 전에 그음. '
                         '사진 채점(오프라인)에서 호모그래피 기준점. 글자와 가까우면 경고. 기본 끔')
    ap.add_argument('--marks-arm', type=float, default=4.0, help='기준 표식 팔 길이 [mm] (기본 4)')
    ap.add_argument('--marks-depth', type=float, default=1.0, help='기준 표식 깊이 [mm, 0점 기준] (기본 1.0)')
    ap.add_argument('--warmup', action='store_true',
                    help='길들이기 선: 글씨 전에 쓰기 영역 안 위쪽(또는 아래쪽) 가장자리 가운데에 짧은 가로선 1개 (12/13 ③ 첫 선이 가늚, 12/15 여백에서 쓰기 영역 안으로). 기본 끔')
    ap.add_argument('--warmup-mm', type=float, default=20.0, help='길들이기 선 길이 [mm] (기본 20)')
    ap.add_argument('--warmup-depth', type=float, default=1.6, help='길들이기 선 깊이 [mm, 0점 기준] (기본 1.6)')
    ap.add_argument('--warmup-n', type=int, default=1, help='길들이기 선 개수 (가로로 나란히, 붓이 말랐으면 3)')
    ap.add_argument('--warmup-top-mm', type=float, default=None,
                    help='길들이기 선 위치: 종이 위 끝에서 [mm] (기본: 쓰기 영역 안 위쪽 가장자리, 글자와 가까우면 아래쪽 가장자리. '
                         '여백에는 긋지 않음, 2026-12-15)')
    ap.add_argument('--start-slope', type=float, default=0.5, metavar='A',
                    help='시작 깊이 경사 (경로 v2 B1, 기본 0.5 — 12/13 채택, 0 = 끔): 시작점에서 첫 먹 깊이로 닿고 획 안에서 '
                         '깊이 ≤ A × 시작점에서 거리[mm]로 점점 누름 (시험 0.5·1.0). --land-mm을 안 주면 0.5로 '
                         '(진입을 시작점 바로 위로 낮춤)')
    ap.add_argument('--reverse-mm', type=float, default=0.0, metavar='MM',
                    help='역입 켜기 (기본 0 = 끔). 서예식(기본)에서는 시작점 뒤로 가는 거리의 최대값 [mm] (실제 = 머리 굵기 × '
                         '--reverse-k), 예전 방식(--reverse-style ahead)에서는 시작점 앞 거리. 예: 1.5')
    ap.add_argument('--reverse-ratio', type=float, default=0.5,
                    help='예전 방식(--reverse-style ahead)만: 역입 첫 점 깊이 = 시작 깊이 × 이 값 (기본 0.5. 시작 깊이 경사가 켜져 있으면 시작 깊이가 0이라 효과 없음)')
    ap.add_argument('--reverse-style', choices=('back', 'ahead'), default='back',
                    help='역입 방식: back = 서예식(기본, 12/14): 시작점에 닿아 획 반대쪽(뒤)으로 --reverse-mm 갔다가 돌아와 획 / '
                         'ahead = 예전 방식: 시작점 앞에 먼저 닿아 시작점으로 거슬러 감')
    ap.add_argument('--reverse-k', type=float, default=0.5, metavar='K',
                    help='서예식 역입: 시작점 뒤로 가는 거리 = 획 머리 굵기 × K (기본 0.5 = 머리 반지름만큼, 폰트 머리 안). '
                         '--reverse-mm은 그 최대값')
    ap.add_argument('--reverse-side-k', type=float, default=0.12, metavar='K',
                    help='서예식 역입: 옆으로 비키는 폭 = 머리 굵기 × K (기본 0.12, 꺾임이 180°로 접히지 않을 만큼만)')
    ap.add_argument('--reverse-depth', type=float, default=0.2, metavar='MM',
                    help='서예식 역입에서 뒤로 간 점의 깊이 [mm, 0점 기준] (기본 0.2 = 아주 얕게, Guo 2025: 역입은 최소 누름)')
    ap.add_argument('--ring-slope', type=float, default=1.0, metavar='MM_PER_MM',
                    help='닫힌 획(ㅇ)의 시작 깊이 경사. 0 = --start-slope와 같게 (--start-slope 0이면 안 씀)')
    ap.add_argument('--curve-k', type=float, default=0.0, metavar='K',
                    help='곡선 누름 줄이기 (12/15 ㅇ 물방울): 빨리 도는 곳(12°/mm 이상 = ㅇ)의 깊이를 × (1 − K)까지 줄임 '
                         '(0 = 끔, 시험 0.3)')
    ap.add_argument('--drag-k', type=float, default=0.0, metavar='K',
                    help='끌림 보상: 붓끝이 뒤로 처지는 거리 = K × 깊이[mm]만큼 경로를 진행 방향으로 앞당김 (0 = 끔, 시험 0.6·1.2)')
    ap.add_argument('--end', choices=('hold', 'needle', 'off'), default='needle',
                    help='세로획 끝처리 방식 (12/15 D2 → D1 기본): needle = D1 현침(기본, --needle-mm에 걸쳐 움직이며 천천히 들기) / '
                         'hold = D2 수로(--end-hold, 끝점 바로 위로 들기) / '
                         'off = 데이터 그대로')
    ap.add_argument('--needle-mm', type=float, default=8.0, metavar='MM',
                    help='D1 현침: 끝에서 깊이를 0까지 줄이는 길이 [mm] (기본 8, 짧은 획은 길이의 절반까지)')
    ap.add_argument('--end-hold', type=float, default=0.8, metavar='K',
                    help='세로획 끝처리 (D2 수로, 12/14 채택, 기본 0.8, 0 = 끔): 세로획(아래로 5 mm 이상, 수직 ±22°)은 끝 쪽 최대 '
                         '깊이 × K를 끝까지 유지하고 끝점 바로 위로 들기. 움직이며 들 때 생기던 갈고리 꼬리를 없앰. '
                         'ㅅ 삐침 등 비스듬한 획은 그대로 (적용하면 끝이 덩어리, 깊이 2.47 mm로 한계 넘음)')
    ap.add_argument('--no-const-vel', dest='const_vel', action='store_false', help='등속 옵션 끄기')
    ap.add_argument('--resample', type=float, default=1.5, metavar='MM',
                    help='획 점을 길이 기준 MM 이상 간격으로 다시 찍기 (꺾이는 점 유지, 구간은 1.05 mm 이상). '
                         '기본 1.5. 0 = 끔: 1 mm 미만 구간이 생겨 로봇이 등속을 거부하고 약 9 mm/s로 느려짐 (12/13)')
    ap.add_argument('--no-log', dest='log', action='store_false',
                    help='속도 기록 끄기 (기본: 획마다 손끝 위치를 기록해 ros2_ws/logs/에 CSV, 획별 속도 요약 출력)')
    ap.add_argument('--log-file', help='속도 기록 CSV 경로 (기본 ros2_ws/logs/write_<시각>.csv)')
    ap.add_argument('--log-force', action='store_true',
                    help='E5 1단계: 획마다 힘(get_tool_force Fz)도 기록 → write_tilt_<시각>_force.csv, 획 시작 전 공중에 멈춰 기준값. '
                         '분석: python3 ros2_ws/tools/force_log.py <파일>')
    ap.add_argument('--force-limit', type=float, default=1.2, metavar='N',
                    help='E5 과도한 누름 문턱: 쓰는 중 ΔFz(획 시작 전 공중 기준, + = 누름)가 N을 넘으면 멈춤 '
                         '(기본 config/options.json force_limit)')
    ap.add_argument('--force-hold', type=float, default=None, metavar='S',
                    help='E5: 문턱을 S초 넘게 계속 넘어야 멈춤 (기본 robot.yaml force_guard.hold_s = 0.1)')
    ap.add_argument('--no-force-guard', dest='force_guard', action='store_false',
                    help='E5 과도한 누름 감시 끄기 (기본: 켬 — 획마다 진입점에서 공중 기준을 읽고 쓰는 중 힘을 봄)')
    ap.add_argument('--press-test', type=int, default=None, metavar='K',
                    help='E5 시험: K번째 글자(띄어쓰기 빼고 1부터)만 --press-extra만큼 일부러 깊게 눌러 씀 → 감시가 멈추는지 확인')
    ap.add_argument('--press-extra', type=float, default=1.9, metavar='MM',
                    help='--press-test 더 누르는 깊이 [mm] (기본 1.9: --hover-mm 0.6이면 최대 0점 아래 3.5 mm, 12/15 계단 시험에서 '
                         '+4.5 N 나온 깊이). 0점 아래 --press-max를 넘으면 거부')
    ap.add_argument('--press-max', type=float, default=3.5, metavar='MM',
                    help='--press-test 가장 깊은 점 상한 [mm, 0점 아래] (기본 3.5 = 계단 시험 범위, 최대 4.5). '
                         '12/15 쓰는 중 3.5 mm는 ΔFz +0.9 N뿐 → 4.0·4.5 mm 시험용. 붓끝이 벌어질 수 있음 — 여분 붓펜')
    ap.add_argument('--force-steps', action='store_true',
                    help='E5 1단계: 글씨 대신 쓰기 영역 위에서 아래로 깊이마다 점을 하나씩 찍으며 멈춰서 Fz 읽기 '
                         '→ ros2_ws/logs/force_steps_<시각>.csv. 점마다 공중 기준을 내려오며 읽고(관절 마찰 방향 맞춤) 바로 그 깊이로')
    ap.add_argument('--steps', default='0,0.5,1,1.5,2,2.5,3,3.5', metavar='MM,...',
                    help='--force-steps 종이 깊이 [mm, 0점 기준, 얕은 → 깊은, 점 하나씩] (기본 0 ~ 3.5: 2.2 mm 한계를 넘으므로 '
                         '--allow-deep 필요)')
    ap.add_argument('--steps-base', type=float, default=-3.0, metavar='MM',
                    help='--force-steps 점마다 기준을 읽는 공중 깊이 [mm, 음수] (기본 -3: 12/15 tilt 0점이 1 mm 넘게 틀려도 공중). '
                         '점 사이는 그보다 1 mm 위로 이동')
    ap.add_argument('--allow-deep', type=float, default=None, metavar='MM',
                    help='--force-steps 전용: 깊이 한계(max_depth_mm)를 넘어 MM까지 허용 (최대 5). 붓끝이 벌어질 수 있음 — 여분 붓펜 권장')
    ap.add_argument('--steps-stop', type=float, default=8.0, metavar='N',
                    help='--force-steps 안전값: 누른 힘 |ΔFz|가 N을 넘으면 더 깊은 점은 안 찍고 끝냄 (기본 8)')
    ap.add_argument('--steps-at', default=None, metavar='U,V',
                    help='--force-steps 첫 점: 종이 좌표 mm, 왼쪽 아래 (0,0) (기본 쓰기 영역 오른쪽 위 꼭짓점에서 10 mm씩 안쪽 = 175,113)')
    ap.add_argument('--steps-pitch', type=float, default=10.0, metavar='MM',
                    help='--force-steps 점 사이 간격, 아래로 [mm] (기본 10: 깊은 점은 먹 점이 큼)')
    ap.add_argument('--steps-n', type=int, default=20, metavar='N', help='--force-steps 읽을 때마다 읽는 횟수 (기본 20)')
    ap.add_argument('--steps-settle', type=float, default=0.5, metavar='S', help='--force-steps 멈춘 뒤 읽기 전 기다림 [s] (기본 0.5)')
    ap.add_argument('--glyphs', help='글자 데이터 파일 (기본 glyph_data 채택안)')
    ap.add_argument('--plan', action='store_true', help='로봇을 움직이지 않고 배치·획만 출력')
    ap.add_argument('--tilt', type=float, default=None,
                    help='그리퍼 기울기 [deg, 0~45] (기본 robot.yaml tilt_grip.tilt_deg = 30): 자세 A 90, B 180 − tilt, C 90')
    ap.add_argument('--grip-z', type=float, default=None,
                    help='붓펜을 잡은 손끝 z [mm] (기본 robot.yaml tilt_grip.grip_z_mm = 105.87) → 손끝 아래 붓펜 길이 계산')
    ap.add_argument('--pen-length-mm', type=float,
                    help='손끝 → 붓 끝 길이를 직접 [mm] (기본: 기울여 잡고 잰 값 pen.tilt, 없으면 --grip-z − 거치대 붓 끝 높이)')
    # 기본값 = config/options.json (PyQt 관리자 '보정·설정' 탭이 고침, 2026-12-15). 명령줄에 준 옵션이 이 값보다 우선
    import options_lib
    _opts = options_lib.load_options()
    ap.set_defaults(**_opts)
    a = ap.parse_args()
    _ch = options_lib.changed(_opts)
    if _ch:
        print('옵션 파일(config/options.json) 기본값: ' + ', '.join(f'{k}={v}' for k, v in _ch.items()))
    cfg = yaml.safe_load((CONFIG / 'robot.yaml').read_text())
    ws = W.load(CONFIG / 'workspace.json')
    wcfg = cfg.get('writing') or {}
    if a.cell_mm is None:
        a.cell_mm = float(wcfg.get('cell_mm', 30.0))
    if a.line_mm is None:
        a.line_mm = a.cell_mm * float(wcfg.get('line_ratio', 1.15))
    if not ws.get('workspace') or not ws.get('pen_zero'):
        raise SystemExit('workspace.json에 workspace/pen_zero가 없음: calibrate.py workspace → zero 먼저')
    if (ws.get('pen') or {}).get('length_mm') is None:
        raise SystemExit('붓펜 길이 없음: calibrate.py pen --length <그리퍼 손끝→붓 끝 mm> → zero')
    if ws['pen_zero'].get('stale'):
        print('경고: pen_zero가 붓펜 길이·작업면 변경 뒤 다시 재지 않은 값입니다 (calibrate.py zero 권장)')
    # 붓펜 잡는 방식 = 기울여 깊게 잡기 (robot.yaml tilt_grip): 자세와 손끝 아래 붓펜 길이 (workspace.json은 그대로)
    try:
        ws, grip, a.pen_len, msgs = W.setup_grip(ws, cfg, a.tilt, a.grip_z, a.pen_length_mm)
    except ValueError as e:
        raise SystemExit(str(e))
    a.ori, a.tilt, a.grip_mode = grip['ori'], grip['tilt'], grip['mode']
    for m_ in msgs:
        print(m_)
    if a.hover_mm is None:                                 # 기본 robot.yaml tilt_grip.hover_mm (지금 0)
        a.hover_mm = float((cfg.get('tilt_grip') or {}).get('hover_mm', 0.0))
        if a.hover_mm:
            print(f'기본 hover {a.hover_mm:g} mm (robot.yaml tilt_grip.hover_mm, 안 올리려면 --hover-mm 0)')
    pz = ws['pen_zero']
    dlim = pz.get('max_depth_mm', cfg['zero']['max_depth_mm'])
    dmax = dlim if a.depth_max is None else a.depth_max
    if not 0 <= a.depth_min <= dmax <= dlim + 1e-9:
        raise SystemExit(f'깊이 {a.depth_min}~{dmax} mm가 올바르지 않음 (0점 기준, 한계 {dlim} mm)')
    if a.force_steps:
        return force_steps(a, cfg, ws, dlim)
    pmin, pmax = pz['offset_mm'] + a.depth_min, pz['offset_mm'] + dmax          # plane-relative press for plan_text
    glyphs = load_glyphs(a.glyphs)
    if not a.text.strip():
        raise SystemExit('문구가 비어 있음')
    missing = sorted(set(ch for ch in a.text if ch != ' ' and ch not in glyphs))
    if missing:                                    # 2026-12-14 로컬 시험: '닳'이 KeyError traceback으로 끝남 → 한 줄로
        raise SystemExit(f"글자 데이터에 없음: {' '.join(missing)} (로봇 명령 전에 멈춤)")
    lut_path = a.lut or W.lut_path(cfg, ws)        # 지금 붓펜 종류의 측정표 (12/18)
    lut_rows = None
    press = None
    if lut_path and lut_path != 'none':
        lp = Path(lut_path) if Path(lut_path).is_absolute() else ROOT / lut_path
        lut_rows = json.loads(lp.read_text())['h']
        press = lut_press(lut_rows, pz['offset_mm'], a.depth_min, dmax,
                          a.cell_mm / EM if a.true_width else None)
        print(f'측정표 {lp.relative_to(ROOT) if lp.is_relative_to(ROOT) else lp}: 획 굵기 = 폭 × {press.mm_per_unit:.4f} mm '
              f'→ 깊이 (붓 굵기 {press.range[0]:.2f}~{press.range[1]:.2f} mm'
              + (', 칸과 같은 배율)' if a.true_width else ', 가장 굵은 획 110 단위 = 최대 굵기)'))
    else:
        print('측정표 없음: 깊이 직선 비례')
    if a.align == 'center':
        if (a.row, a.col) != (1, 1):
            raise SystemExit('--row·--col은 --align top_left(예전 방식)에서만 씀')
        try:
            places, lines = center_places(ws, a.text, a.cell_mm, a.line_mm)
        except ValueError as e:
            raise SystemExit(str(e))
        print(f"가운데 정렬: {len(lines)}줄 {' / '.join(lines)}")
    else:
        places = [(ch, u, v, a.cell_mm) for ch, (_, _, u, v) in
                  zip(a.text, layout(ws, len(a.text), a.cell_mm, a.row, a.col, a.line_mm))]
    strokes = plan_text(ws, glyphs, a.text, a.cell_mm, pmin, pmax, press=press, places=places)
    if press:
        n_pts = sum(len(st) for st in strokes)
        print(f'굵기 범위 밖 점: 가늘어서 깊이 하한 {press.clipped[0]}/{n_pts}, 굵어서 상한 {press.clipped[1]}/{n_pts}')
    g0 = gaps(strokes)
    if a.resample > 0:
        strokes = [resample(s, a.resample) for s in strokes]
        g1 = gaps(strokes)
        print(f'재분할 {a.resample:g} mm: 점 간격 최소/중앙/최대 {g0[0]:.2f}/{g0[1]:.2f}/{g0[2]:.2f} → '
              f'{g1[0]:.2f}/{g1[1]:.2f}/{g1[2]:.2f} mm')
    elif g0:
        print(f'점 간격 최소/중앙/최대 {g0[0]:.2f}/{g0[1]:.2f}/{g0[2]:.2f} mm (재분할 끔: 1 mm 미만 구간이면 등속 거부·약 9 mm/s)')
    end_up = [False] * len(strokes)                    # 세로획 끝처리: lift straight up over the end point
    if a.end == 'needle':                              # D1 현침: 끝을 길게 천천히 들기 (끝점 바로 위로 들지 않음)
        vert = [vertical_stroke(s, ws) for s in strokes]
        strokes = [needle_end(s, pz['offset_mm'], a.needle_mm) if v else s for s, v in zip(strokes, vert)]
        print(f'세로획 끝처리(D1 현침): {sum(vert)}/{len(strokes)}획 — 끝 {a.needle_mm:g} mm(짧은 획은 길이의 절반)에 걸쳐 '
              f'깊이를 직선으로 0까지, 움직이며 들기')
    elif a.end == 'hold' and a.end_hold > 0:
        for k, s in enumerate(strokes):
            if vertical_stroke(s, ws):
                strokes[k], end_up[k] = hold_end(s, pz['offset_mm'], a.end_hold), True
        print(f'세로획 끝처리(D2): {sum(end_up)}/{len(strokes)}획 — 끝 쪽 최대 깊이 × {a.end_hold:g} 유지, 끝점 바로 위로 들기')
    else:
        print('세로획 끝처리: 끔 (데이터 그대로, 움직이며 들기)')
    if a.curve_k > 0:
        strokes = [curve_ease(s, pz['offset_mm'], a.curve_k) for s in strokes]
        print(f'곡선 누름 줄이기 {a.curve_k:g}: 12°/mm 이상 도는 곳은 깊이 × {1 - a.curve_k:g}, 그보다 덜 돌면 비례해서 덜 줄임')
    head_w = [head_width(s, pz['offset_mm'], lut_rows) for s in strokes]     # 역입 크기용 (시작 깊이 경사 전)
    if a.start_slope > 0:
        if a.land_mm is None:
            a.land_mm = 0.5
        strokes = [start_slope(s, pz['offset_mm'], slope_for(s, a.start_slope, a.ring_slope)) for s in strokes]
        print(f'시작 깊이 경사 {a.start_slope:g} mm/mm: 시작점에서 첫 먹 깊이, 최대 깊이까지 '
              f'{dmax / a.start_slope:.1f} mm (진입 = 첫 먹 높이 위 {a.land_mm:g} mm, {a.lead_mm:g} mm 앞)')
    if a.drag_k > 0:
        strokes = [drag_comp(s, a.drag_k, pz['offset_mm']) for s in strokes]
        g2 = gaps(strokes)
        print(f'끌림 보상 {a.drag_k:g} × 깊이 (처음 2 mm는 서서히): 점 간격 최소/중앙/최대 {g2[0]:.2f}/{g2[1]:.2f}/{g2[2]:.2f} mm')
    if a.reverse_mm > 0:
        before = [len(s) for s in strokes]
        if a.reverse_style == 'back':
            if not 0 <= a.reverse_depth <= dlim:
                raise SystemExit(f'--reverse-depth {a.reverse_depth} mm가 0~{dlim} 밖')
            res = [reverse_back(s, ws, pz['offset_mm'], w, a.reverse_k, a.reverse_mm, a.reverse_side_k, a.reverse_depth)
                   for s, w in zip(strokes, head_w)]
            strokes = [r_[0] for r_ in res]
            ds = [r_[1] for r_ in res if r_[1] > 0]
            how = (f'서예식(굵기 맞춤): 획 안 시작점 앞에 닿아 시작점 뒤로 머리 굵기 × {a.reverse_k:g}'
                   f'(최대 {a.reverse_mm:g} mm, 실제 {min(ds):.2f}~{max(ds):.2f} mm' if ds else '(해당 획 없음')
            how += f', 옆 ±굵기 × {a.reverse_side_k:g}, 깊이 0점 +{a.reverse_depth:g} mm) 갔다가 획'
        else:
            strokes = [reverse_entry(s, ws, pz['offset_mm'], a.reverse_mm, ratio=a.reverse_ratio) for s in strokes]
            how = f'예전 방식: 시작점 앞 {a.reverse_mm:g} mm에 먼저 닿아 시작점으로 거슬러 감 (첫 점 깊이 × {a.reverse_ratio:g})'
        n_rev = sum(len(s) > b for s, b in zip(strokes, before))
        print(f'역입 {how}: {n_rev}/{len(strokes)}획')
    if a.exit_lead_mm is not None:
        print(f'획 끝 들기: 이탈점 = 끝점 뒤 {a.exit_lead_mm:g} mm (진입은 {a.lead_mm:g} mm), 이탈 구간이 1.05 mm보다 짧으면 더 높이')
    long_ = [k for k, s in enumerate(strokes, 1) if len(s) + 1 > 100]
    if long_:
        print(f'경고: 획 {long_}은 점이 100개를 넘어 중간에 멈춤(먹 점) — --resample 간격을 늘리세요')
    n = sum(len(s) for s in strokes)
    line = 1.15 * a.cell_mm if a.line_mm is None else a.line_mm
    print(f"'{a.text}' {a.cell_mm:g} mm 칸, 줄 간격 {line:g} mm, 획 {len(strokes)}개 점 {n}개, "
          f"깊이 0점 +{a.depth_min:g}~+{dmax:g} mm (평면 기준 {pmin:+.2f}~{pmax:+.2f}), 속도 {a.speed} mm/s{' 등속' if a.const_vel else ''}, "
          f"진입·이탈 {a.lead_mm:g} mm 앞뒤 {a.lift_mm:g} mm 위")
    for ch, u, v, _ in places:
        print(f"  '{ch}': 종이 좌상단에서 오른쪽 {u:.1f} mm, 아래 {ws['workspace']['size_mm'][1] - v:.1f} mm"
              + (f"  [검사 {glyph_status(ch, glyphs[ch])}]" if ch != ' ' else ''))
    ink_z = None
    if a.land_mm is not None:
        flat_ws = {**ws, 'pen_zero': None}
        ink_z = lambda x, y: W.pen_z(flat_ws, x, y, pz['offset_mm'])      # tip at first-ink height
        print(f'닿기: 진입·이탈점 = 첫 먹 높이 위 {a.land_mm:g} mm, {a.lead_mm:g} mm 앞뒤 '
              f'(시작점 전에 먹이 묻는 거리 = lead × {a.land_mm:g}/({a.land_mm:g}+시작 깊이), 깊이 1 mm면 '
              f'{a.lead_mm * a.land_mm / (a.land_mm + 1.0):.2f} mm)')
    for k, st in enumerate(strokes, 1):
        print(f'  획 {k}: 점 {len(st)}개, 시작 ({st[0][0]:.1f}, {st[0][1]:.1f}), 누름 {min(p[3] for p in st):.2f}~{max(p[3] for p in st):.2f}'
              + ('  [세로획 끝처리]' if end_up[k - 1] else ''))
    warm = None
    if a.warmup:
        if not 0 <= a.warmup_depth <= dlim:
            raise SystemExit(f'길들이기 깊이 {a.warmup_depth} mm가 0~{dlim} 밖')
        pad = load_pad(cfg)
        if pad:                                    # 연습지 (robot.yaml warmup_pad, 12/15): 작품 종이에 선을 남기지 않음
            warm, prow = pad_warmup(ws, pad, pz['offset_mm'] + a.warmup_depth, a.warmup_mm, a.warmup_n, advance=not a.plan)
            print(f'길들이기 선: {a.warmup_n}개 × {a.warmup_mm:g} mm, 깊이 {a.warmup_depth:g} mm, 연습지 왼쪽 위 {prow + 1}번째 줄 '
                  f'(종이 밖, robot.yaml warmup_pad)')
        else:
            warm, a.warmup_top_mm, wgap = place_warmup(ws, strokes, pz['offset_mm'] + a.warmup_depth, a.warmup_mm,
                                                       a.warmup_n, a.warmup_top_mm)
            print(f'길들이기 선: {a.warmup_n}개 × {a.warmup_mm:g} mm, 깊이 {a.warmup_depth:g} mm, '
                  f'종이 위 끝에서 {a.warmup_top_mm:g} mm 가운데 = 쓰기 영역 안 (글자 중심선까지 {wgap:.1f} mm, 속도 기록 안 함)')
    marks = None
    if a.marks:
        if not 0 <= a.marks_depth <= dlim:
            raise SystemExit(f'기준 표식 깊이 {a.marks_depth} mm가 0~{dlim} 밖')
        marks, corners = mark_strokes(ws, pz['offset_mm'] + a.marks_depth, a.marks_arm)
        gap = clearance(strokes, marks)
        print(f'기준 표식: 쓰기 영역 꼭짓점 4곳 ㄱ자(팔 {a.marks_arm:g} mm, 깊이 {a.marks_depth:g} mm, 종이 mm '
              + ', '.join(f'({u:g}, {v:g})' for u, v in corners) + f'), 글자 중심선까지 최소 {gap:.1f} mm'
              + (' — 경고: 2 mm 미만이면 먹이 닿을 수 있음 (--col 2 등으로 피하기)' if gap < 2.0 else ''))
    # 여백 침범 검사 (2026-12-15): 먹이 닿는 점이 하나라도 여백에 들어가면 로봇을 움직이기 전에 멈춤
    bad = ink_outside(ws, {'글자': strokes, '길들이기 선': None if load_pad(cfg) else warm, '기준 표식': marks},
                      pz['offset_mm'], lut_rows)
    if bad:
        lines = '\n'.join(f'  {n_} {k_}번째 획: 종이 ({u_:.1f}, {v_:.1f}) mm, 여백으로 {o_:.2f} mm'
                           for n_, k_, u_, v_, o_ in bad[:6])
        raise SystemExit(f"여백 침범 {len(bad)}점 — 로봇을 움직이지 않음 (여백 {ws['workspace']['margin_mm']:g} mm에는 "
                         f"붓펜이 닿으면 안 됨):\n{lines}")
    print(f"여백 검사: 먹 닿는 점 모두 쓰기 영역 안 (여백 {ws['workspace']['margin_mm']:g} mm)")
    if a.hover_mm:
        h = a.hover_mm
        up = lambda sts: [[(x, y, z + h, *rest) for x, y, z, *rest in st] for st in sts] if sts else sts
        strokes, warm, marks = up(strokes), up(warm), up(marks)
        if ink_z is not None:
            ink0 = ink_z
            ink_z = lambda x, y: ink0(x, y) + h
        print(f'전체를 {h:g} mm 위로 올려 씀 (--hover-mm)' + (' — 붓이 종이에 닿지 않음 (허공 시험)' if h >= 3.0 else ''))
    fg = cfg.get('force_guard') or {}
    a.force_hold = float(fg.get('hold_s', 0.1)) if a.force_hold is None else a.force_hold
    if a.force_guard:
        if not 0.5 <= a.force_limit <= 20.0 or not 0.0 <= a.force_hold <= 1.0:
            raise SystemExit('--force-limit는 0.5~20 N, --force-hold는 0~1 s')
        print(f'과도한 누름 감시 (E5): 획마다 진입점에서 멈춰 공중 기준을 읽고, 쓰는 중 ΔFz > +{a.force_limit:g} N이 '
              f'{a.force_hold:g} s 넘게 이어지면 멈춤 (길들이기 선·표식은 감시 안 함)')
    char_of = stroke_chars(glyphs, places)                 # 획 → 글자 순번 (띄어쓰기 뺀 0부터)
    chars = [ch for ch in a.text if ch != ' ']
    if a.press_test is not None:
        if not 0.0 < a.press_max <= 4.5:
            raise SystemExit('--press-max는 0~4.5 mm')
        strokes = press_test(strokes, char_of, chars, a.press_test, a.press_extra, pz['offset_mm'], a.hover_mm,
                             a.press_max)
    if a.plan:
        print(pen_plan_note(a, cfg))
        return
    import pen_state as PST
    r = open_robot(a, cfg)
    safe = cfg['robot']['safe_height']
    logs = []
    flogs = []                                             # 힘 기록: [(stroke no., flog, base, base_sd, cmd_max)]
    if a.log_force or a.force_guard:
        a.log = True                                       # 힘은 위치 기록과 같은 반복에서 읽음
    depth_at = lambda x, y, z: W.surface_z(ws, x, y) + W.pen_length(ws) - z - pz['offset_mm']
    from dsr_robot import ForceGuard, OverPress
    over = None
    air_times = []
    try:
        r.home()
        for warm_st in (warm or []) + (marks or []):                 # warm-up lines, then reference marks
            r.pen_check('길들이기 선·표식 전')
            entry, pts, exit_ = stroke_path(warm_st, a.lead_mm, a.lift_mm if a.land_mm is None else a.land_mm, ink_z=ink_z)
            r.travel(entry[0], entry[1], entry[2] + safe)
            r.line(*entry, vel=a.approach_speed, acc=a.approach_acc)
            r.spline(pts + [exit_], vel=a.speed, acc=a.acc, const_vel=a.const_vel)   # same motion as a stroke, no log
            r.line(exit_[0], exit_[1], exit_[2] + safe, vel=a.approach_speed, acc=a.approach_acc)
        t_write = time.monotonic()
        if a.text_join:
            paths = [stroke_path(st, a.lead_mm, a.lift_mm if a.land_mm is None else a.land_mm, ink_z=ink_z,
                                 exit_lead=0.0 if up_end else a.exit_lead_mm) for st, up_end in zip(strokes, end_up)]
            write_joined(r, a, safe, ink_z, paths)
            strokes = []                                   # 다 씀 → 아래 획별 쓰기는 건너뜀
        pending, last_end = None, None                     # --smooth-air: 앞 획의 이탈점 (아직 위로 안 뺌)
        for k, (st, up_end) in enumerate(zip(strokes, end_up), 1):
            r.pen_check(f'획 {k} 전')                              # E6: 획 사이마다 (획 안에서는 _movesx_logged가 감시)
            entry, pts, exit_ = stroke_path(st, a.lead_mm, a.lift_mm if a.land_mm is None else a.land_mm, ink_z=ink_z,
                                            exit_lead=0.0 if up_end else a.exit_lead_mm)
            if pending is not None:                        # 이탈점 → 위 → 다음 진입점 위 → 진입점: 한 번에, 모서리 안 멈춤
                ret = r.air(pending, entry, safe, a.air_speed, a.air_acc, a.air_radius)
                if ret is not None and ret != 0:
                    raise RuntimeError(f'획 {k} 공중 이동 거부 (moveb ret={ret})')
            else:
                r.travel(entry[0], entry[1], entry[2] + safe)          # movejx in the air
                r.line(*entry, vel=a.approach_speed, acc=a.approach_acc)   # movel down to the entry point (still in the air)
            log = [] if a.log else None
            flog = None
            if log is not None:
                logs.append(log)                               # 멈춰도 그때까지 기록이 남게 먼저 넣음
            where = f"획 {k}" + (f", '{chars[char_of[k - 1]]}'" if len(char_of) == len(strokes) else '')
            if a.log_force or a.force_guard:
                base, base_sd = r.force_still()                # 진입점(공중)에 멈춘 채 기준값
                flog = []
                flogs.append((k, flog, base, base_sd, max(p[3] for p in st) - pz['offset_mm']))
                if a.force_guard:
                    if math.isfinite(base[2]):
                        r.force_guard = ForceGuard(base[2], a.force_limit, a.force_hold, where)
                    else:
                        print(f'  경고: {where} 공중 기준 힘을 못 읽음 → 이 획은 과도한 누름 감시 안 함')
            if last_end is not None:                       # 앞 획 끝(종이에서 떨어짐) → 이 획 시작: 공중·멈춤 시간 전부
                air_times.append(time.monotonic() - last_end)
            try:
                r.spline(pts + [exit_], vel=a.speed, acc=a.acc, const_vel=a.const_vel, log=log, flog=flog)   # touch, write, leave: no stop
                last_end = time.monotonic()
            finally:
                guard, r.force_guard = getattr(r, 'force_guard', None), None
            if guard is not None and a.press_test is not None:
                print(f'  {where}: ΔFz 최대 {guard.peak:+.2f} N (문턱 {a.force_limit:g})')
            if a.smooth_air and k < len(strokes):
                pending = exit_                            # 다음 획에서 위로 빼기와 이동을 함께
            else:
                r.line(exit_[0], exit_[1], exit_[2] + safe, vel=a.approach_speed, acc=a.approach_acc)
        if air_times:
            print(f"공중 이동 {'부드럽게(moveb)' if a.smooth_air else '예전(movel·movejx·movel)'}: 획 사이 "
                  f"{len(air_times)}번(앞 획 끝 → 다음 획 시작, 힘 기준 읽기 포함), 합 {sum(air_times):.1f} s, 평균 {sum(air_times) / len(air_times):.2f} s")
        print(f"쓰는 시간 {time.monotonic() - t_write:.1f} s (첫 획으로 가기 시작 ~ 마지막 획 들기, 길들이기 선·홈 제외) — "
              + ('멈춤 없이 잇기' if a.text_join else '부드러운 이동' if a.smooth_air else '기존 이동'))
        print('완료')
    except PST.PenDropped as e:                            # E6: 멈춘 자리에서 위로 빼고(r.end) 기록 → 오류로 끝냄
        PST.save('empty', 'write_text_tilt', str(e))
        print(f'\n오류: {e}\n    로봇을 멈추고 위로 뺀 뒤 홈으로 갑니다. 붓펜이 어디 떨어졌는지 확인하세요 '
              f'(종이 위·책상). 다시 집기: python3 ros2_ws/tools/pen_station.py pick')
        raise SystemExit(2)
    except OverPress as e:                                 # E5: 이미 멈춤(stop_motion) → 위로 빼고 홈(r.end), 기록 남기고 오류로 끝냄
        over = e
        print(f'\n오류: {e}\n    로봇을 멈추고 위로 뺀 뒤 홈으로 갑니다. 확인할 것: 종이를 더 얹었거나 판 높이가 바뀌었는지, '
              f'0점·붓펜 길이(calibrate.py), 붓펜이 그리퍼에서 아래로 밀려났는지. 붓끝이 벌어졌는지도 보세요.')
        raise SystemExit(3)
    finally:
        r.end()
        if logs:
            path = report_log(a, logs)
            if flogs and (a.log_force or over is not None):
                report_force(a, path, flogs, depth_at, over)


def write_joined(r, a, safe, ink_z, paths):
    """--text-join: 로봇 노드의 RealIO.write_joined를 그대로 부른다 (감시·정지도 같음). 못 잇는 획은 하나씩."""
    from types import SimpleNamespace
    import fsm_core as F
    import robot_io as R
    io = R.RealIO()
    io.r, io._sol_home = r, True                           # r.home()을 이미 함
    io.stop_motion = r.stop_motion
    io.force_guard = (a.force_limit, a.force_hold) if a.force_guard else None
    io.force_log = [] if getattr(a, 'log_force', False) else None             # 이어 쓰기 중 힘 기록 (E5 한계 재검증, 12/20)
    io.writer = SimpleNamespace(SPEED=a.speed, ACC=a.acc, APPROACH=(a.approach_speed, a.approach_acc), safe=safe, ink_z=ink_z,
                                JOIN=True, JOIN_SPEED=a.text_join_speed, JOIN_UP=a.text_join_up_mm)
    if not io.join_for('text'):
        raise RuntimeError('--text-join: 설치된 두산 래퍼에 필요한 함수가 없음')
    io._ratio = None                                       # 지난 실행이 낮춘 속도 비율이 남았을 수 있음 → 먼저 100%로
    seen = [0.0]

    def check():
        if time.monotonic() - seen[0] > 0.1:               # E6: 붓펜 빠짐
            seen[0] = time.monotonic()
            r.pen_check('이어 쓰는 중')

    i, groups, prev = 0, 0, None
    try:
        while i < len(paths):
            n, prev = io.write_joined(paths[i:], check, lambda: None, previous=prev)
            if not n:
                io.write_stroke(paths[i], check, guard=a.force_guard, previous=prev, lift=i == len(paths) - 1)
                n, prev = 1, paths[i]
            i, groups = i + n, groups + 1
    except F.RobotFault as e:
        raise RuntimeError(f'{e.code} {e.msg}') from e
    finally:
        if io.force_log:
            save_join_force(a, io.force_log)
    print(f'멈춤 없이 잇기: 획 {len(paths)}개를 {groups}번에 나눠 씀')


JOIN_FORCE_COLS = ('t_s', 'group', 'stroke', 's_mm', 'near_paper', 'speed_ratio', 'x', 'y', 'z', 'fz', 'dfz')


def save_join_force(a, rows, now=None):
    """이어 쓰기 힘 기록을 CSV로 남기고 요약을 출력 (E5 한계 재검증, 12/20).
    dfz = fz − 묶음 시작 전 공중에 멈춰 읽은 기준. near_paper = 감시하는 구간(획 시작 1 mm 앞부터 획 끝까지).
    공중(near_paper 0)의 +쪽 최대가 '누르지 않아도 생기는 값'이라 한계는 이보다 커야 한다."""
    import datetime
    now = now or datetime.datetime.now()
    path = ROOT / 'ros2_ws/logs' / f"write_join_{now:%Y%m%d_%H%M%S}_force.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    t0 = rows[0][0]
    with open(path, 'w', encoding='utf-8') as f:
        f.write(f'# text: {a.text}\n# speed: {a.speed}\n# hover_mm: {a.hover_mm}\n'
                f'# force_guard: {f"+{a.force_limit:g}N/{a.force_hold:g}s" if a.force_guard else "off"}\n')
        f.write(','.join(JOIN_FORCE_COLS) + '\n')
        for r_ in rows:
            f.write(','.join(f'{v:.4f}' if isinstance(v, float) else str(v) for v in (r_[0] - t0, *r_[1:])) + '\n')
    print(f'이어 쓰기 힘 기록: {path}')
    for name, part in summarize_join_force(rows).items():
        if part:
            print(f"  {name}: 표본 {part['n']}, ΔFz 최대 {part['max']:+.2f} N, 99% {part['p99']:+.2f} N, 최소 {part['min']:+.2f} N")


def summarize_join_force(rows):
    """rows(JOIN_FORCE_COLS 순서) → {'종이 근처': {...}, '공중': {...}}. NaN은 뺌."""
    out = {}
    for name, flag in (('종이 근처', 1), ('공중', 0)):
        d = sorted(r_[10] for r_ in rows if r_[4] == flag and math.isfinite(r_[10]))
        out[name] = {'n': len(d), 'max': d[-1], 'min': d[0], 'p99': d[min(len(d) - 1, int(0.99 * len(d)))]} if d else None
    return out


def stroke_chars(glyphs, places):
    """Which character each planned stroke belongs to → [index among the non-space characters], same order as
    plan_text (one stroke per glyph stroke with points; later steps keep strokes one-to-one)."""
    out, i = [], 0
    for ch, *_ in places:
        if ch == ' ':
            continue
        out += [i] * sum(1 for st in glyphs[ch]['s'] if st['p'])
        i += 1
    return out


def press_test(strokes, char_of, chars, k, extra, offset, hover, max_depth=3.5):
    """E5 시험: k번째 글자(1부터)의 획 점을 extra mm 더 깊게 (z 내리고 누름 값도 올림). 진입·이탈점(공중)은 그대로라
    붓이 그 획에서만 더 깊이 들어감. 실제 깊이(0점 기준, --hover-mm 반영)가 max_depth를 넘으면 SystemExit."""
    if len(char_of) != len(strokes):
        raise SystemExit(f'획 {len(strokes)}개와 글자 대응 {len(char_of)}개가 다름 — --press-test를 쓸 수 없음')
    if not 1 <= k <= len(chars):
        raise SystemExit(f'--press-test는 1~{len(chars)} (띄어쓰기 뺀 글자 순번)')
    if not 0.0 < extra <= 3.5:
        raise SystemExit('--press-extra는 0~3.5 mm')
    sel = [i for i, c in enumerate(char_of) if c == k - 1]
    deepest = max(p[3] for i in sel for p in strokes[i]) - offset - hover + extra
    if deepest > max_depth + 1e-9:
        raise SystemExit(f'--press-test: 가장 깊은 점 0점 아래 {deepest:.2f} mm > 상한 {max_depth:g} mm — --press-extra를 줄이거나 '
                         + ('--press-max로 올리세요 (최대 4.5)' if max_depth < 4.5 else '상한 4.5 mm는 못 넘음'))
    out = [[(x, y, z - extra, pr + extra, *rest) for x, y, z, pr, *rest in st] if i in sel else st
           for i, st in enumerate(strokes)]
    print(f"과도한 누름 시험 (--press-test {k}): '{chars[k - 1]}' 획 {', '.join(str(i + 1) for i in sel)}을 {extra:g} mm 더 깊게 "
          f'(가장 깊은 점 0점 아래 {deepest:.2f} mm, 한계 넘음) → 감시가 멈춰야 정상. 다른 글자는 그대로')
    return out


def pen_ok(state, hover_mm):
    """E2: write only while holding the pen; a hover test (--hover-mm 5 이상, 종이에 안 닿음) may run without it."""
    return state == 'held' or hover_mm >= 5.0


def pen_plan_note(a, cfg):
    """--plan: the pen state from the record (the width is read only when the robot connects) + whether a real run
    would be refused (E2)."""
    import pen_state as PST
    rng = tuple((cfg.get('gripper') or {}).get('pen_gap_mm', (6.5, 13.0)))
    state, src = PST.decide(None, rng, PST.load())
    return (f"붓펜 상태: {state} ({PST.LABEL[state]}, {src})"
            + ('' if pen_ok(state, a.hover_mm) else
               '\n※ 실제로 하면 거부됨 (E2 펜 없음): 먼저 pen_station.py pick, 쥐고 있으면 pen_station.py state held. '
               '실행할 때는 그리퍼 폭을 먼저 읽어 판단'))


def open_robot(a, cfg, name='hanseokbot_write'):
    """Robot in the tilted pose + pen check (12/15 예외 처리): 쓰기 전에 붓펜을 쥐었는지 (E2), 쓰는 동안 빠지지
    않는지 (E6, 그리퍼 폭 감시를 켬). Not held → SystemExit (허공 시험 --hover-mm 5 이상은 붓펜 없이도 됨)."""
    from dsr_robot import Robot
    import pen_state as PST
    r = Robot({**cfg['robot'], 'orientation': a.ori}, name, tcps=cfg.get('tcps'))
    gcfg = cfg.get('gripper') or {}
    pen_range = tuple(gcfg.get('pen_gap_mm', (6.5, 13.0)))
    gap = r.watch_pen(float(gcfg.get('pad_mm', 0.0)), pen_range)
    state, src = PST.decide(gap, pen_range, PST.load())
    if not pen_ok(state, a.hover_mm):
        r.close()
        raise SystemExit(f"붓펜을 안 쥐고 있음 ({src}) — 쓰지 않음 (E2)\n"
                         f"    먼저 집으세요: python3 ros2_ws/tools/pen_station.py pick"
                         + ('' if state == 'empty' else
                            "\n    쥐고 있으면: python3 ros2_ws/tools/pen_station.py state held"))
    print(f"붓펜 상태: {state} ({src})" + ('' if gap is not None else ' — 그리퍼 폭을 못 읽어 쓰는 중 빠짐(E6)은 감시 안 함'))
    return r


def step_depths(text, dlim, allow_deep=None):
    """'0,0.5,1' → paper depths, shallow → deep, all >= 0. Deeper than dlim needs allow_deep (at most 5 mm) →
    otherwise SystemExit before the robot moves."""
    try:
        ds = [float(v) for v in text.split(',') if v.strip()]
    except ValueError:
        raise SystemExit(f'--steps는 쉼표로 나눈 숫자: {text}')
    if not ds:
        raise SystemExit('--steps가 비어 있음')
    if ds != sorted(ds) or len(set(ds)) != len(ds):
        raise SystemExit('--steps는 얕은 → 깊은 순서로, 같은 값 없이')
    if ds[0] < 0:
        raise SystemExit('--steps는 0 이상 (공중 기준 높이는 --steps-base)')
    lim = dlim
    if allow_deep is not None:
        if not dlim <= allow_deep <= 5.0:
            raise SystemExit(f'--allow-deep은 {dlim:g} ~ 5 mm')
        lim = allow_deep
    if ds[-1] > lim + 1e-9:
        raise SystemExit(f'--steps 최대 {ds[-1]:g} mm > 깊이 한계 {lim:g} mm'
                         + ('' if allow_deep is not None else f' (pen_zero.max_depth_mm). 더 깊게 재려면 --allow-deep {ds[-1]:g}'))
    return ds


def step_points(ws, start, pitch, n):
    """n dots from `start` (paper u, v) going down the paper by `pitch` mm each → [(u, v)]. A dot closer than 2 mm to
    the writing area edge → SystemExit (the margin must stay clean)."""
    u0, v0, u1, v1 = W.writing_area(ws)
    u, v = start if start else (u1 - 10.0, v1 - 10.0)
    pts = [(u, v - pitch * i) for i in range(n)]
    for pu, pv in pts:
        if not (u0 + 2 <= pu <= u1 - 2 and v0 + 2 <= pv <= v1 - 2):
            raise SystemExit(f'점 ({pu:g}, {pv:g})이 쓰기 영역 ({u0:g}~{u1:g}, {v0:g}~{v1:g})의 2 mm 안쪽 밖 — '
                             f'--steps-at·--steps-pitch 확인')
    return pts


def force_steps(a, cfg, ws, dlim):
    """E5 1단계: 깊이마다 새 점을 찍으며 멈춰서 Fz 읽기 (12/15). 쓰기 영역 위에서 아래로 --steps-pitch씩.
    점마다: 기준 높이보다 1 mm 위로 이동 → 기준 높이로 내려와 읽기(base) → 그 깊이로 내려가 읽기(press) → 1 mm 위로
    올라갔다 기준 높이로 다시 내려와 읽기(after). 세 값 모두 내려오며 읽음: get_tool_force는 관절 토크 추정이라
    마지막으로 움직인 방향에 따라 ~1 N 어긋남 (12/15 첫 시험에서 같은 높이 올라와 읽은 값이 0.9~1.9 N 낮았음).
    누른 힘 = press − base, 되돌아옴 오차 = after − base (같은 자리·같은 방향이라 이게 잡음의 크기)."""
    import datetime
    import math
    import force_log as FL
    import pen_state as PST
    paper = step_depths(a.steps, dlim, a.allow_deep)
    if not -5.0 <= a.steps_base <= -1.0:
        raise SystemExit('--steps-base는 -5 ~ -1 mm')
    start = None
    if a.steps_at:
        try:
            start = tuple(float(t) for t in a.steps_at.split(','))
            assert len(start) == 2
        except (ValueError, AssertionError):
            raise SystemExit(f'--steps-at은 U,V (종이 mm): {a.steps_at}')
    if a.steps_pitch < 3.0:
        raise SystemExit('--steps-pitch는 3 mm 이상 (먹 점이 겹침)')
    pts = step_points(ws, start, a.steps_pitch, len(paper))
    base_xy = [W.paper_to_base(ws, u, v) for u, v in pts]
    flat = {**ws, 'pen_zero': {**ws['pen_zero'], 'max_press_mm': None}} if a.allow_deep is not None else ws
    zof = lambda xy, d: W.pen_z(flat, xy[0], xy[1], d) + a.hover_mm
    bd, td = a.steps_base, a.steps_base - 1.0            # 기준 높이, 이동 높이
    print(f'힘 계단 시험: 점 {len(pts)}개, 종이 ({pts[0][0]:g}, {pts[0][1]:g}) → ({pts[-1][0]:g}, {pts[-1][1]:g}) mm '
          f'(위에서 아래로 {a.steps_pitch:g} mm 간격), 멈춘 뒤 {a.steps_settle:g} s 기다려 {a.steps_n}번 읽음'
          + (f', 전체 +{a.hover_mm:g} mm' if a.hover_mm else ''))
    print(f'  점마다: 깊이 {td:g} mm 높이로 이동 → {bd:g} mm로 내려와 기준(base) → 그 깊이(press) → {td:g} 올라갔다 '
          f'{bd:g}로 내려와 다시(after). |ΔFz| > {a.steps_stop:g} N이면 더 깊은 점은 안 찍음')
    if a.allow_deep is not None:
        print(f'  ※ --allow-deep {a.allow_deep:g}: 깊이 한계 {dlim:g} mm를 넘는 점 있음 — 붓끝이 벌어질 수 있음')
    for (u, v), xy, d in zip(pts, base_xy, paper):
        print(f'  점 ({u:g}, {v:g}) = 베이스 ({xy[0]:.1f}, {xy[1]:.1f}): 깊이 {d:+.2f} mm → 손끝 z {zof(xy, d):.2f}'
              + ('  [한계 넘음]' if d > dlim + 1e-9 else ''))
    if a.plan:
        print(pen_plan_note(a, cfg))
        return
    r = open_robot(a, cfg, 'hanseokbot_force_steps')
    safe = cfg['robot']['safe_height']
    rows = []
    slow = min(a.approach_speed, 5.0)

    def read(way, d, k, ref):
        time.sleep(a.steps_settle)
        pos = r.current()
        fs = []
        for _ in range(a.steps_n):
            f = r.force_or_nan()
            if all(math.isfinite(c) for c in f[:3]):
                fs.append(f[:3])
            time.sleep(0.02)
        if not fs:
            print(f'  {k:>2} {way:>5} {d - a.hover_mm:+7.2f}  힘 읽기 실패')
            return None
        m = [sum(c) / len(fs) for c in zip(*fs)]
        sd = math.sqrt(sum((f[2] - m[2]) ** 2 for f in fs) / len(fs))
        dfz = m[2] - (m[2] if ref is None else ref)
        depth = W.surface_z(ws, pos[0], pos[1]) + W.pen_length(ws) - pos[2] - ws['pen_zero']['offset_mm']
        rows.append({'way': way, 'dot': k, 'depth_cmd': d - a.hover_mm, 'depth_mm': depth, 'z': pos[2],
                     'n': len(fs), 'fx': m[0], 'fy': m[1], 'fz': m[2], 'fz_sd': sd, 'dfz': dfz})
        print(f'  {k:>2} {way:>5} {d - a.hover_mm:+7.2f} {m[2]:+9.2f} {sd:5.2f} {dfz:+7.2f} N')
        return m[2]

    try:
        r.home()
        x, y = base_xy[0]
        r.travel(x, y, zof(base_xy[0], td) + safe)
        r.line(x, y, zof(base_xy[0], td), vel=a.approach_speed, acc=a.approach_acc)
        print(f"  점 {'':5} {'깊이':>7} {'Fz 평균':>9} {'±':>5} {'ΔFz':>7}   (ΔFz = 그 점 base 기준)")
        for k, (xy, d) in enumerate(zip(base_xy, paper), 1):
            r.pen_check(f'점 {k} 전')
            r.line(xy[0], xy[1], zof(xy, td), vel=slow, acc=a.approach_acc)       # 이동 높이에서 그 점 위로
            r.line(xy[0], xy[1], zof(xy, bd), vel=slow, acc=a.approach_acc)       # 내려와 기준
            ref = read('base', bd, k, None)
            r.line(xy[0], xy[1], zof(xy, d), vel=slow, acc=a.approach_acc)        # 같은 방향으로 그 깊이
            fz = read('press', d, k, ref)
            r.line(xy[0], xy[1], zof(xy, td), vel=slow, acc=a.approach_acc)       # 위로 뺐다가
            r.line(xy[0], xy[1], zof(xy, bd), vel=slow, acc=a.approach_acc)       # 다시 내려와 되돌아옴 확인
            read('after', bd, k, ref)
            r.line(xy[0], xy[1], zof(xy, td), vel=slow, acc=a.approach_acc)
            if ref is not None and fz is not None and abs(fz - ref) > a.steps_stop:
                print(f'  안전값: 점 {k}에서 |ΔFz| {abs(fz - ref):.2f} N > {a.steps_stop:g} N → 더 깊은 점은 안 찍음')
                break
        r.line(*r.current()[:2], r.current()[2] + safe, vel=a.approach_speed, acc=a.approach_acc)
        print('완료')
    except PST.PenDropped as e:
        PST.save('empty', 'write_text_tilt --force-steps', str(e))
        print(f'\n오류: {e}\n    로봇을 멈추고 위로 뺀 뒤 홈으로 갑니다.')
        raise SystemExit(2)
    finally:
        r.end()
        if rows:
            now = datetime.datetime.now()
            path = ROOT / 'ros2_ws/logs' / f'force_steps_{now:%Y%m%d_%H%M%S}.csv'
            meta = {'time': now.isoformat(timespec='seconds'), 'first_dot_uv': f'{pts[0][0]:g},{pts[0][1]:g}',
                    'pitch_mm': a.steps_pitch, 'base_mm': bd, 'hover_mm': a.hover_mm, 'allow_deep': a.allow_deep,
                    'tilt': a.tilt, 'pen_length_mm': a.pen_len, 'settle_s': a.steps_settle, 'n': a.steps_n}
            FL.write_steps(path, meta, rows)
            print(f'힘 계단 기록: {path}')
            print(FL.steps_report(rows, dlim))


def report_force(a, log_path, flogs, depth_at, over=None):
    """Save the force log next to the speed log and print one line per stroke.
    flogs: [(stroke no., raw samples, base [fx, fy, fz], base sd, commanded max depth)]."""
    import force_log as FL
    path = log_path.with_name(log_path.stem + '_force.csv')
    per = [(k, FL.stroke_rows(k, fl, base, sd, depth_at, cmax)) for k, fl, base, sd, cmax in flogs]
    meta = {'time': log_path.stem, 'text': a.text, 'hover_mm': a.hover_mm, 'tilt': a.tilt,
            'pen_length_mm': a.pen_len, 'speed': a.speed, 'speed_log': log_path.name,
            'force_guard': f'+{a.force_limit:g}N/{a.force_hold:g}s' if a.force_guard else 'off',
            'press_test': f'{a.press_test}+{a.press_extra:g}mm' if a.press_test is not None else 'off',
            'e5_stop': str(over) if over is not None else 'none'}
    FL.write_csv(path, meta, [r_ for _, rs in per for r_ in rs])
    print(f'힘 기록: {path}  (분석: python3 ros2_ws/tools/force_log.py {path.relative_to(ROOT) if path.is_relative_to(ROOT) else path})')
    for k, rs in per:
        print(FL.stroke_line(k, rs))


def report_log(a, logs):
    """Save the speed log and print one line per stroke (the whole spline, air entry/exit included)."""
    import datetime
    import subprocess
    now = datetime.datetime.now()
    path = Path(a.log_file) if a.log_file else ROOT / 'ros2_ws/logs' / f"write_{now:%Y%m%d_%H%M%S}.csv"
    try:
        commit = subprocess.run(['git', '-C', str(ROOT), 'rev-parse', '--short', 'HEAD'],
                                capture_output=True, text=True).stdout.strip()
    except OSError:
        commit = ''
    meta = {'time': now.isoformat(timespec='seconds'), 'commit': commit, 'text': a.text, 'cell_mm': a.cell_mm,
            'speed': a.speed, 'acc': a.acc, 'const_vel': a.const_vel, 'resample_mm': a.resample,
            'lead_mm': a.lead_mm, 'lift_mm': a.lift_mm, 'depth': f'{a.depth_min}~{a.depth_max}',
            # 12/13: compare_log.py rebuilds the commanded path from these (drag_k was missing → row 3 not identifiable)
            'land_mm': a.land_mm, 'exit_lead_mm': a.exit_lead_mm, 'start_slope': a.start_slope, 'ring_slope': a.ring_slope, 'reverse_mm': a.reverse_mm, 'reverse_ratio': a.reverse_ratio, 'reverse_style': a.reverse_style, 'reverse_depth': a.reverse_depth, 'reverse_k': a.reverse_k, 'reverse_side_k': a.reverse_side_k, 'warmup': f'{a.warmup_n}x{a.warmup_mm}mm@{a.warmup_depth} top{a.warmup_top_mm}' if a.warmup else 'off', 'marks': f'L{a.marks_arm}mm@{a.marks_depth}' if a.marks else 'off', 'row': a.row, 'col': a.col, 'align': a.align, 'hover_mm': a.hover_mm, 'line_mm': a.line_mm, 'drag_k': a.drag_k, 'curve_k': a.curve_k, 'smooth_air': a.smooth_air, 'text_join': a.text_join, 'end_hold': a.end_hold, 'end_mode': a.end, 'needle_mm': a.needle_mm, 'grip': a.grip_mode, 'tilt': a.tilt, 'orientation': a.ori, 'pen_length_mm': a.pen_len,
            'approach_speed': a.approach_speed, 'approach_acc': a.approach_acc, 'true_width': a.true_width,
            'lut': a.lut or '', 'glyphs': a.glyphs or ''}
    write_log(path, meta, logs)
    if getattr(a, 'log_force', False):
        print('  (힘도 읽어 샘플 간격이 평소보다 김)')
    print(f'속도 기록: {path}  (목표 {a.speed:g} mm/s, 공중 진입·이탈 포함, ±20% 밖 = 가감속·속도 흔들림)')
    for k, s in enumerate(logs, 1):
        m = speed_summary(s, a.speed)
        if m is None:
            print(f'  획 {k}: 샘플 부족')
            continue
        print(f"  획 {k}: {m['dur_s']:.2f} s, {m['path_mm']:.1f} mm, 평균 {m['mean']:.1f}, "
              f"10~90% {m['p10']:.1f}~{m['p90']:.1f}, 최대 {m['max']:.1f} mm/s, ±20% 밖 {100 * m['off20']:.0f}% "
              f"(샘플 {m['n']}개, {m['dt_ms']:.0f} ms 간격)")
    return path


if __name__ == '__main__':
    main()
