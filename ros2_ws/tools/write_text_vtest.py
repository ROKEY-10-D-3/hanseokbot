"""세로획 시험용 (write_text.py 12/14 오전 복사본, 칸 배치·가운데 정렬 전. 채택된 D2는 write_text.py --end-hold로 옮김): 한 글자(기본 '사')를 칸마다 다른 세로획 옵션으로 써서 비교.

  python3 ros2_ws/tools/write_text_vtest.py --plan                 # 사 × 8칸 (옵션 8개), 로봇 안 움직임
  python3 ros2_ws/tools/write_text_vtest.py ㅜ --row 2 --warmup     # ㅜ × 8칸
  python3 ros2_ws/tools/write_text_vtest.py --variants 기준,A16,D1   # 고른 옵션만
  python3 ros2_ws/tools/write_text_vtest.py --raise-mm 0.5         # 전체를 0.5 mm 들어 올려서
  python3 ros2_ws/tools/write_text_vtest.py --set cut              # 끝 깊이 문턱 시험 (C0.4~C1.5)

옵션 적용 획 (--scope): down(기본) = 아래로 가는 획 전부(수직에서 ±60° 안, 길이 5 mm 이상: ㅣ 기둥, ㅅ 삐침·점),
v = 수직에 가까운 세로획만(±22°, 아래로 5 mm 이상). 가로획·곁획(ㅡ, ㅏ의 ─)은 그대로.
옵션:
  1 기준  지금 write_text.py와 같음
  2 A16   A 깊이 상한 1.6 mm (--cap-hi): 덜 눌러 붓이 덜 휘게
  3 A12   A 깊이 상한 1.2 mm (--cap-lo)
  4 B     B 깊이 고르게: 획 길이 5 mm(--smooth-mm) 이동평균
  5 D1    D1 현침: 끝 8 mm(--needle-mm)에 걸쳐 깊이를 직선으로 0까지 (계속 내려가며 천천히 들기)
  6 D2    D2 수로: 끝까지 몸통 깊이의 0.8(--dew-keep)을 유지하고 끝점 바로 위로 들기 (둥근 끝)
  7 D3    D3 거두기: D2처럼 끝까지 누른 뒤 1.5 mm(--back-mm) 위로 되돌아오며 얕게 → 들기
  8 B+D1  B와 D1 함께
--set cut (시험 2): 기준, D2, C0.4, C0.6, C0.8, C1.0, C1.2, C1.5
  C<깊이> 끝 깊이 문턱: 데이터에서 획 끝이 이 깊이보다 얕게 끝나면(ㅅ 삐침, ㅏ 기둥 꼬리) 깊이가 문턱 아래로
          떨어지는 곳에서 자르고 끝점 바로 위로 들기(D2식). 끝이 깊게 끝나는 획(ㅅ 점)은 그대로
적용 순서: 글자 데이터 → 재분할 → 세로획 옵션 → 시작 깊이 경사(기본 그대로) → 실행. 속도 기록 CSV 머리에 칸별 옵션,
옆에 <기록>_cmd.csv(획별 명령 점)를 남겨 로봇 없이 비교할 수 있게 함. 원인 분석: 세로 기둥은 폰트에서 몸통 내내 굵어
(굵기 85~100/110) 깊이 약 1.9 mm로 길게 눌리고, 끝 5 mm에서 한 번에 들림 (12/14, 대화 기록).

--- 아래는 write_text.py 원래 설명 ---
Write a short text with the brush pen, from the top-left of the writing area (test script).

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


def plan_text(ws, glyphs, text, cell, pmin, pmax, w_full=110.0, min_step=0.3, row=1, col=1, line=None, press=None):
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
                pr = press(wd) if press else press_of(wd, pmin, pmax, w_full)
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


# ---------- 세로획 시험 옵션 (write_text_vtest.py에만 있음) ----------
VARIANTS = ['기준', 'A16', 'A12', 'B', 'D1', 'D2', 'D3', 'B+D1']


def _cum(st):
    c = [0.0]
    for a, b in zip(st, st[1:]):
        c.append(c[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))
    return c


def paper_down(ws):
    """Unit vector (base xy) pointing down the paper, and the one pointing right."""
    o = np.array(W.paper_to_base(ws, 0.0, 0.0))
    right = np.array(W.paper_to_base(ws, 1.0, 0.0)) - o
    up = np.array(W.paper_to_base(ws, 0.0, 1.0)) - o
    return -up / np.linalg.norm(up), right / np.linalg.norm(right)


def is_vertical(st, ws, min_len=5.0, ratio=2.5):
    """A downward stroke on paper: goes down at least min_len mm and sideways less than 1/ratio of that."""
    if len(st) < 2:
        return False
    down, right = paper_down(ws)
    d = np.array([st[-1][0] - st[0][0], st[-1][1] - st[0][1]])
    dv, dh = float(d @ down), float(d @ right)
    return dv >= min_len and abs(dh) * ratio < dv


def is_downward(st, ws, max_deg=60.0, min_len=5.0):
    """A stroke that runs DOWN the paper within max_deg of straight down (start → end chord) and is at least
    min_len mm long along its path: ㅣ·ㅜ 기둥 (≈ 6°), ㅅ 삐침 (≈ −28°) and ㅅ 점 (≈ +49°); not ㅏ·ㅓ 곁획 or
    ㅡ (≈ ±90°), not upward strokes (12/14: 사의 ㅅ도 흔들림 → --scope down 기본)."""
    if len(st) < 2 or _cum(st)[-1] < min_len:
        return False
    down, right = paper_down(ws)
    d = np.array([st[-1][0] - st[0][0], st[-1][1] - st[0][1]])
    dv, dh = float(d @ down), float(d @ right)
    return dv > 0 and math.degrees(math.atan2(abs(dh), dv)) <= max_deg


def set_press(p, press):
    """Same point with a new press; z follows (z = plane − press + pen length at the same x, y)."""
    return (p[0], p[1], p[2] + (p[3] - press), press) + tuple(p[4:])


def cap_depth(st, offset, cap):
    """A: depth (press − offset) never deeper than cap."""
    return [set_press(p, min(p[3], offset + cap)) for p in st]


def smooth_depth(st, offset, win):
    """B: moving average of depth over win mm of stroke length (end points included, window clipped)."""
    if win <= 0 or len(st) < 3:
        return list(st)
    c = _cum(st)
    out = []
    for p, ci in zip(st, c):
        ds = [q[3] for q, cj in zip(st, c) if abs(cj - ci) <= win / 2]
        out.append(set_press(p, sum(ds) / len(ds)))
    return out


def _press_at(st, c, s):
    """Press interpolated at length s along the stroke."""
    for i in range(1, len(st)):
        if c[i] >= s:
            f = 0.0 if c[i] == c[i - 1] else (s - c[i - 1]) / (c[i] - c[i - 1])
            return st[i - 1][3] + f * (st[i][3] - st[i - 1][3])
    return st[-1][3]


def needle_end(st, offset, taper):
    """D1 현침: over the last `taper` mm (at most half the stroke, so short ㅅ 점 strokes get a shorter taper) the
    depth falls in a straight line from its value there to 0 at the end (the brush keeps going while lifting
    slowly; the data's own tail is about 4–5 mm)."""
    c = _cum(st)
    L = c[-1]
    taper = min(taper, 0.5 * L)
    if taper <= 0:
        return list(st)
    d0 = _press_at(st, c, L - taper) - offset
    return [set_press(p, offset + max(0.0, d0 * (L - ci) / taper)) if ci >= L - taper else p for p, ci in zip(st, c)]


def hold_end(st, offset, keep):
    """D2 수로 body: after the deepest point of the last 40 % of the stroke, depth stays ≥ keep × that depth
    to the end (no thin tail)."""
    c = _cum(st)
    L = c[-1]
    tail = [i for i, ci in enumerate(c) if ci >= 0.6 * L]
    if not tail:
        return list(st)
    i_max = max(tail, key=lambda i: st[i][3])
    floor = offset + keep * max(0.0, st[i_max][3] - offset)
    return [set_press(p, max(p[3], floor)) if i >= i_max else p for i, p in enumerate(st)]


def hook_back(st, ws, offset, back, side=0.4, ratio=0.4, keep=0.8, min_seg=MIN_SEG_MM):
    """D3 거두기: hold_end, then one more point `back` mm back up the stroke (slightly to the side so the spline
    does not fold on itself at a cusp, as in reverse_entry) at ratio × the end depth → the brush turns back
    and gathers its tip inside the stroke before lifting."""
    st = hold_end(st, offset, keep)
    if back < min_seg or len(st) < 2:
        return st
    c = _cum(st)
    j = len(st) - 2
    while j > 0 and c[-1] - c[j] < 1.0:
        j -= 1
    ux, uy = st[-1][0] - st[j][0], st[-1][1] - st[j][1]
    n = math.hypot(ux, uy)
    if n < 1e-9:
        return st
    ux, uy = ux / n, uy / n
    bx, by = st[-1][0] - back * (ux - side * uy), st[-1][1] - back * (uy + side * ux)
    press = offset + ratio * max(0.0, st[-1][3] - offset)
    flat = {**ws, 'pen_zero': None}
    return st + [(bx, by, W.pen_z(flat, bx, by, press), press)]


def apply_variant(st, name, ws, offset, o):
    """→ (stroke, exit_lead override or None). o: parsed options (cap_hi, cap_lo, smooth_mm, needle_mm, dew_keep,
    back_mm)."""
    if name == '기준':
        return list(st), None
    if name == 'A16':
        return cap_depth(st, offset, o.cap_hi), None
    if name == 'A12':
        return cap_depth(st, offset, o.cap_lo), None
    if name == 'B':
        return smooth_depth(st, offset, o.smooth_mm), None
    if name == 'D1':
        return needle_end(st, offset, o.needle_mm), None
    if name == 'D2':
        return hold_end(st, offset, o.dew_keep), 0.0                   # lift straight up over the end point
    if name == 'D3':
        return hook_back(st, ws, offset, o.back_mm, keep=o.dew_keep), None
    if name == 'B+D1':
        return needle_end(smooth_depth(st, offset, o.smooth_mm), offset, o.needle_mm), None
    thr = cut_threshold(name)
    if thr is not None:
        return cut_end(st, offset, thr)
    raise ValueError(f'모르는 옵션 {name} (가능: {", ".join(VARIANTS)}, C<깊이> 예: C0.8)')


# 끝 깊이로 끝 처리 나누기 (12/14 시험 2, 사용자 제안): 획 끝이 데이터에서 얕게 끝나면(ㅅ 삐침, ㅏ 기둥 꼬리)
# 깊이가 문턱 아래로 떨어지는 곳에서 자르고 끝점 바로 위로 들기(D2식 끝처리, 깊이는 데이터 그대로).
# 끝이 깊게 끝나는 획(ㅅ 점, 가로획 끝)은 기존 방법 그대로.
CUT_SET = ['기준', 'D2', 'C0.4', 'C0.6', 'C0.8', 'C1.0', 'C1.2', 'C1.5']


def cut_threshold(name):
    """'C0.8' → 0.8 (끝 깊이 문턱 mm), 아니면 None."""
    if name.startswith('C'):
        try:
            v = float(name[1:])
        except ValueError:
            return None
        return v if 0 < v <= 2.2 else None
    return None


def cut_end(st, offset, thr, min_seg=MIN_SEG_MM):
    """Stroke whose data END is shallower than thr mm: cut it where its depth last falls below thr (interpolated
    crossing) and lift straight up there (exit lead 0, as D2) — the thin tail that was drawn while lifting and
    moving (hooked tails in the 12/14 '사' test) is not drawn; the depth up to the cut is the data's own (no
    blob like D2's hold). End depth ≥ thr → unchanged, normal exit. → (stroke, exit override)."""
    d = [p[3] - offset for p in st]
    if len(st) < 2 or d[-1] >= thr:
        return list(st), None
    j = max((i for i in range(len(st) - 1) if d[i] >= thr), default=None)
    if j is None:                                       # never as deep as thr: leave it
        return list(st), None
    a, b = st[j], st[j + 1]
    f = (d[j] - thr) / (d[j] - d[j + 1]) if d[j] != d[j + 1] else 0.0
    c = tuple(pa + f * (pb - pa) for pa, pb in zip(a, b))
    head = list(st[:j + 1])
    while len(head) > 1 and math.hypot(c[0] - head[-1][0], c[1] - head[-1][1]) < min_seg:
        head.pop()                                      # movesx constant speed needs segments ≥ 1.05 mm
    if math.hypot(c[0] - head[-1][0], c[1] - head[-1][1]) < 1e-6:
        return head, 0.0
    return head + [c], 0.0


def depth_profile(st, offset, every=1):
    """'length:depth' along a stroke, for --plan."""
    c = _cum(st)
    return ' '.join(f'{ci:.0f}:{p[3] - offset:.2f}' for k, (p, ci) in enumerate(zip(st, c)) if k % every == 0 or k == len(st) - 1)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('char', nargs='?', default='사', help='칸마다 쓸 글자 한 개 (기본 사: ㅅ 두 획과 ㅏ 기둥에 적용, ㅏ 곁획은 그대로. 예: ㅣ, ㅜ, 다)')
    ap.add_argument('--scope', choices=['down', 'v'], default='down',
                    help='옵션을 적용할 획: down = 아래로 가는 획 전부(수직에서 ±60° 안, 5 mm 이상: ㅣ 기둥·ㅅ 삐침·ㅅ 점, 기본) / '
                         'v = 수직에 가까운 세로획만(±22°)')
    ap.add_argument('--set', choices=['ends', 'cut'], default='ends',
                    help='옵션 묶음: ends = 기준·A16·A12·B·D1·D2·D3·B+D1 (기본, 12/14 시험 1) / '
                         f'cut = {",".join(CUT_SET)} (끝 깊이 문턱으로 자르고 바로 위로 들기, 12/14 시험 2)')
    ap.add_argument('--variants', default=','.join(VARIANTS),
                    help=f'칸 순서대로 쓸 옵션, 쉼표로 (기본 8개 전부: {",".join(VARIANTS)})')
    ap.add_argument('--cap-hi', type=float, default=1.6, help='A16: 세로획 깊이 상한 [mm, 0점 기준] (기본 1.6)')
    ap.add_argument('--cap-lo', type=float, default=1.2, help='A12: 세로획 깊이 상한 [mm] (기본 1.2)')
    ap.add_argument('--smooth-mm', type=float, default=5.0, help='B: 깊이 이동평균 길이 [mm] (기본 5)')
    ap.add_argument('--needle-mm', type=float, default=8.0, help='D1: 끝에서 깊이를 0까지 줄이는 길이 [mm] (기본 8)')
    ap.add_argument('--dew-keep', type=float, default=0.8, help='D2·D3: 끝까지 유지할 깊이 = 끝 쪽 최대 깊이 × 이 값 (기본 0.8)')
    ap.add_argument('--back-mm', type=float, default=1.5, help='D3: 끝에서 되돌아오는 거리 [mm] (기본 1.5, 1.05 이상)')
    ap.add_argument('--vertical', action='store_true',
                    help='예전 수직 잡기로 씀. 기본은 기울여 깊게 잡기 (robot.yaml tilt_grip, pen_station.py pick과 같아야 함)')
    ap.add_argument('--tilt', type=float, default=None, help='그리퍼 기울기 [deg] (기본 robot.yaml tilt_grip.tilt_deg)')
    ap.add_argument('--grip-z', type=float, default=None, help='기울여 잡은 손끝 z [mm] (기본 robot.yaml tilt_grip.grip_z_mm)')
    ap.add_argument('--raise-mm', type=float, default=0.0,
                    help='모든 획을 이만큼 들어 올려 씀 [mm, 0~1.5] (기본 0): 0점을 위로 옮긴 것과 같음. '
                         '깊이 0~raise인 가는 부분은 먹이 안 묻을 수 있음')
    ap.add_argument('--cell-mm', type=float, help='글자 칸 크기 [mm] (기본 robot.yaml writing.cell_mm = 25)')
    ap.add_argument('--row', type=int, default=1, help='시작 줄 (1부터)')
    ap.add_argument('--col', type=int, default=1, help='시작 칸 (1부터)')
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
                    help='역입 (시험, 기본 0 = 끔): 획 시작점에서 진행 방향으로 MM 앞(살짝 위쪽)에 먼저 가볍게 닿아 '
                         '시작점으로 거슬러 간 뒤 획을 씀. 닿는 자국이 획 안에 묻힘. 시험 1.5. 획이 2×MM보다 짧으면 그대로')
    ap.add_argument('--reverse-ratio', type=float, default=0.5, help='역입 첫 점 깊이 = 시작 깊이 × 이 값 (기본 0.5)')
    ap.add_argument('--drag-k', type=float, default=0.0, metavar='K',
                    help='끌림 보상: 붓끝이 뒤로 처지는 거리 = K × 깊이[mm]만큼 경로를 진행 방향으로 앞당김 (0 = 끔, 시험 0.6·1.2)')
    ap.add_argument('--no-const-vel', dest='const_vel', action='store_false', help='등속 옵션 끄기')
    ap.add_argument('--resample', type=float, default=1.5, metavar='MM',
                    help='획 점을 길이 기준 MM 이상 간격으로 다시 찍기 (꺾이는 점 유지, 구간은 1.05 mm 이상). '
                         '기본 1.5. 0 = 끔: 1 mm 미만 구간이 생겨 로봇이 등속을 거부하고 약 9 mm/s로 느려짐 (12/13)')
    ap.add_argument('--no-log', dest='log', action='store_false',
                    help='속도 기록 끄기 (기본: 획마다 손끝 위치를 기록해 ros2_ws/logs/에 CSV, 획별 속도 요약 출력)')
    ap.add_argument('--log-file', help='속도 기록 CSV 경로 (기본 ros2_ws/logs/write_<시각>.csv)')
    ap.add_argument('--glyphs', help='글자 데이터 파일 (기본 glyph_data 채택안)')
    ap.add_argument('--plan', action='store_true', help='로봇을 움직이지 않고 배치·획만 출력')
    a = ap.parse_args()
    if len(a.char) != 1 or a.char == ' ':
        raise SystemExit(f"글자는 한 개만 (받은 값 '{a.char}')")
    if a.set == 'cut' and a.variants == ','.join(VARIANTS):
        a.variants = ','.join(CUT_SET)
    a.variant_list = [v.strip() for v in a.variants.split(',') if v.strip()]
    bad = [v for v in a.variant_list if v not in VARIANTS and cut_threshold(v) is None]
    if bad or not a.variant_list:
        raise SystemExit(f'모르는 옵션 {bad} (가능: {", ".join(VARIANTS)}, C<깊이 mm> 예: C0.8)')
    if a.back_mm < MIN_SEG_MM:
        raise SystemExit(f'--back-mm는 {MIN_SEG_MM} mm 이상 (짧으면 로봇이 등속을 거부)')
    if not 0 <= a.raise_mm <= 1.5:
        raise SystemExit('--raise-mm는 0~1.5 mm (들어 올리기만, 더 누르는 쪽은 안 받음)')
    a.text = a.char * len(a.variant_list)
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
    try:                                          # 붓펜 잡는 방식 (기본 기울여 잡기, 2026-12-15)
        ws, grip, a.pen_len, msgs = W.setup_grip(ws, cfg, a.vertical, a.tilt, a.grip_z)
    except ValueError as e:
        raise SystemExit(str(e))
    a.ori, a.grip_mode = grip['ori'], grip['mode']
    for m_ in msgs:
        print(m_)
    pz = ws['pen_zero']
    if a.raise_mm:
        # 0점(먹이 처음 묻는 높이)을 raise_mm 위로 옮긴 것처럼: 모든 누름·진입 높이·길들이기 선이 같이 올라감.
        # 한계 깊이는 새 0점 기준이라 실제로는 raise_mm만큼 덜 깊음 (더 깊어지는 일은 없음). 저장 파일은 그대로.
        pz = {**pz, 'offset_mm': pz['offset_mm'] - a.raise_mm}
        ws = {**ws, 'pen_zero': pz}
        print(f"전체를 {a.raise_mm:+g} mm 들어 올림: 0점 {pz['offset_mm'] + a.raise_mm:+.2f} → {pz['offset_mm']:+.2f} mm "
              f"(평면 기준, 저장값은 그대로)")
    dlim = pz.get('max_depth_mm', cfg['zero']['max_depth_mm'])
    dmax = dlim if a.depth_max is None else a.depth_max
    if not 0 <= a.depth_min <= dmax <= dlim + 1e-9:
        raise SystemExit(f'깊이 {a.depth_min}~{dmax} mm가 올바르지 않음 (0점 기준, 한계 {dlim} mm)')
    pmin, pmax = pz['offset_mm'] + a.depth_min, pz['offset_mm'] + dmax          # plane-relative press for plan_text
    glyphs = load_glyphs(a.glyphs)
    lut_path = a.lut or wcfg.get('lut')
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
    strokes = plan_text(ws, glyphs, a.text, a.cell_mm, pmin, pmax,
                        row=a.row, col=a.col, line=a.line_mm, press=press)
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
    # 세로획 시험 옵션: 칸 k의 세로획에 a.variant_list[k]를 적용
    n_per = len(glyphs[a.char]['s'])
    if len(strokes) != n_per * len(a.variant_list):
        raise SystemExit(f"획 수가 맞지 않음 ({len(strokes)} ≠ {n_per} × {len(a.variant_list)})")
    a.stroke_variant, exit_override, vflag = [], [], []
    for k, st in enumerate(strokes):
        name = a.variant_list[k // n_per]
        vert = is_downward(st, ws) if a.scope == 'down' else is_vertical(st, ws)
        new, ex = apply_variant(st, name, ws, pz['offset_mm'], a) if vert else (list(st), None)
        strokes[k] = new
        a.stroke_variant.append(name if vert else '-')
        exit_override.append(ex)
        vflag.append(vert)
    if not any(vflag):
        print(f"경고: '{a.char}'에 적용할 획(아래로 가는 5 mm 이상)이 없어 옵션이 적용되지 않음")
    print(f"적용 범위: {'아래로 가는 획 전부(±60°)' if a.scope == 'down' else '세로획만(±22°)'}, 한 글자에 "
          f"{sum(vflag[:n_per])}/{n_per}획")
    print('세로획 시험: ' + ', '.join(f'{i + 1}칸 {v}' for i, v in enumerate(a.variant_list)) +
          f" (A16 상한 {a.cap_hi:g}, A12 상한 {a.cap_lo:g}, B {a.smooth_mm:g} mm, D1 {a.needle_mm:g} mm, "
          f"D2·D3 유지 {a.dew_keep:g}, D3 되돌림 {a.back_mm:g} mm)")
    if a.start_slope > 0:
        if a.land_mm is None:
            a.land_mm = 0.5
        strokes = [start_slope(s, pz['offset_mm'], a.start_slope) for s in strokes]
        print(f'시작 깊이 경사 {a.start_slope:g} mm/mm: 시작점에서 첫 먹 깊이, 최대 깊이까지 '
              f'{dmax / a.start_slope:.1f} mm (진입 = 첫 먹 높이 위 {a.land_mm:g} mm, {a.lead_mm:g} mm 앞)')
    if a.drag_k > 0:
        strokes = [drag_comp(s, a.drag_k, pz['offset_mm']) for s in strokes]
        g2 = gaps(strokes)
        print(f'끌림 보상 {a.drag_k:g} × 깊이 (처음 2 mm는 서서히): 점 간격 최소/중앙/최대 {g2[0]:.2f}/{g2[1]:.2f}/{g2[2]:.2f} mm')
    if a.reverse_mm > 0:
        before = [len(s) for s in strokes]
        strokes = [reverse_entry(s, ws, pz['offset_mm'], a.reverse_mm, ratio=a.reverse_ratio) for s in strokes]
        n_rev = sum(len(s) > b for s, b in zip(strokes, before))
        print(f'역입 {a.reverse_mm:g} mm (첫 점 깊이 × {a.reverse_ratio:g}): {n_rev}/{len(strokes)}획 '
              f'(짧은 획은 그대로)')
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
    for ch, (r_, c_, u, v) in zip(a.text, layout(ws, len(a.text), a.cell_mm, a.row, a.col, a.line_mm)):
        print(f"  '{ch}' {r_}줄 {c_}칸: 종이 좌상단에서 오른쪽 {u:.0f} mm, 아래 {ws['workspace']['size_mm'][1] - v:.0f} mm"
              + (f"  [검사 {glyph_status(ch, glyphs[ch])}]" if ch != ' ' else ''))
    ink_z = None
    if a.land_mm is not None:
        flat_ws = {**ws, 'pen_zero': None}
        ink_z = lambda x, y: W.pen_z(flat_ws, x, y, pz['offset_mm'])      # tip at first-ink height
        print(f'닿기: 진입·이탈점 = 첫 먹 높이 위 {a.land_mm:g} mm, {a.lead_mm:g} mm 앞뒤 '
              f'(시작점 전에 먹이 묻는 거리 = lead × {a.land_mm:g}/({a.land_mm:g}+시작 깊이), 깊이 1 mm면 '
              f'{a.lead_mm * a.land_mm / (a.land_mm + 1.0):.2f} mm)')
    for k, st in enumerate(strokes, 1):
        v = a.stroke_variant[k - 1]
        print(f'  획 {k} [{v if v != "-" else "가로·기타, 그대로"}]: 점 {len(st)}개, 시작 ({st[0][0]:.1f}, {st[0][1]:.1f}), '
              f'누름 {min(p[3] for p in st):.2f}~{max(p[3] for p in st):.2f}'
              + (f'{"  끝 바로 위로 들기" if exit_override[k - 1] == 0.0 else ""}\n      길이:깊이 {depth_profile(st, pz["offset_mm"])}'
                 if v != '-' else ''))
    warm = None
    if a.warmup:
        if not 0 <= a.warmup_depth <= dlim:
            raise SystemExit(f'길들이기 깊이 {a.warmup_depth} mm가 0~{dlim} 밖')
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
    bad = ink_outside(ws, {'글자': strokes, '길들이기 선': warm, '기준 표식': marks}, pz['offset_mm'], lut_rows)
    if bad:
        lines = '\n'.join(f'  {n_} {k_}번째 획: 종이 ({u_:.1f}, {v_:.1f}) mm, 여백으로 {o_:.2f} mm'
                           for n_, k_, u_, v_, o_ in bad[:6])
        raise SystemExit(f"여백 침범 {len(bad)}점 — 로봇을 움직이지 않음 (여백 {ws['workspace']['margin_mm']:g} mm에는 "
                         f"붓펜이 닿으면 안 됨):\n{lines}")
    print(f"여백 검사: 먹 닿는 점 모두 쓰기 영역 안 (여백 {ws['workspace']['margin_mm']:g} mm)")
    if a.plan:
        return
    from dsr_robot import Robot
    r = Robot({**cfg['robot'], 'orientation': a.ori}, 'hanseokbot_write', tcps=cfg.get('tcps'))
    safe = cfg['robot']['safe_height']
    logs = []
    try:
        r.home()
        for warm_st in (warm or []) + (marks or []):                 # warm-up lines, then reference marks
            entry, pts, exit_ = stroke_path(warm_st, a.lead_mm, a.lift_mm if a.land_mm is None else a.land_mm, ink_z=ink_z)
            r.travel(entry[0], entry[1], entry[2] + safe)
            r.line(*entry, vel=a.approach_speed, acc=a.approach_acc)
            r.spline(pts + [exit_], vel=a.speed, acc=a.acc, const_vel=a.const_vel)   # same motion as a stroke, no log
            r.line(exit_[0], exit_[1], exit_[2] + safe, vel=a.approach_speed, acc=a.approach_acc)
        for k, st in enumerate(strokes):
            ex = exit_override[k] if exit_override[k] is not None else a.exit_lead_mm
            entry, pts, exit_ = stroke_path(st, a.lead_mm, a.lift_mm if a.land_mm is None else a.land_mm, ink_z=ink_z,
                                            exit_lead=ex)
            r.travel(entry[0], entry[1], entry[2] + safe)          # movejx in the air
            r.line(*entry, vel=a.approach_speed, acc=a.approach_acc)   # movel down to the entry point (still in the air)
            log = [] if a.log else None
            r.spline(pts + [exit_], vel=a.speed, acc=a.acc, const_vel=a.const_vel, log=log)   # touch, write, leave: no stop
            if log is not None:
                logs.append(log)
            r.line(exit_[0], exit_[1], exit_[2] + safe, vel=a.approach_speed, acc=a.approach_acc)
        print('완료')
    finally:
        r.end()
        if logs:
            report_log(a, logs, strokes, pz['offset_mm'])


def report_log(a, logs, strokes=None, offset=0.0):
    """Save the speed log and print one line per stroke (the whole spline, air entry/exit included)."""
    import datetime
    import subprocess
    now = datetime.datetime.now()
    path = Path(a.log_file) if a.log_file else ROOT / 'ros2_ws/logs' / f"vtest_{now:%Y%m%d_%H%M%S}.csv"
    try:
        commit = subprocess.run(['git', '-C', str(ROOT), 'rev-parse', '--short', 'HEAD'],
                                capture_output=True, text=True).stdout.strip()
    except OSError:
        commit = ''
    meta = {'time': now.isoformat(timespec='seconds'), 'commit': commit, 'text': a.text, 'cell_mm': a.cell_mm,
            'speed': a.speed, 'acc': a.acc, 'const_vel': a.const_vel, 'resample_mm': a.resample,
            'lead_mm': a.lead_mm, 'lift_mm': a.lift_mm, 'depth': f'{a.depth_min}~{a.depth_max}',
            # 12/13: compare_log.py rebuilds the commanded path from these (drag_k was missing → row 3 not identifiable)
            'land_mm': a.land_mm, 'exit_lead_mm': a.exit_lead_mm, 'start_slope': a.start_slope, 'reverse_mm': a.reverse_mm, 'reverse_ratio': a.reverse_ratio, 'warmup': f'{a.warmup_n}x{a.warmup_mm}mm@{a.warmup_depth} top{a.warmup_top_mm}' if a.warmup else 'off', 'marks': f'L{a.marks_arm}mm@{a.marks_depth}' if a.marks else 'off', 'row': a.row, 'col': a.col, 'line_mm': a.line_mm, 'drag_k': a.drag_k,
            'approach_speed': a.approach_speed, 'approach_acc': a.approach_acc, 'true_width': a.true_width,
            'lut': a.lut or '', 'glyphs': a.glyphs or '',
            'vtest_variants': ','.join(a.variant_list), 'vtest_scope': a.scope, 'vtest_raise_mm': a.raise_mm, 'grip': a.grip_mode, 'orientation': a.ori, 'pen_length_mm': a.pen_len, 'vtest_stroke_variant': ','.join(a.stroke_variant),
            'vtest_params': f'cap_hi={a.cap_hi} cap_lo={a.cap_lo} smooth_mm={a.smooth_mm} needle_mm={a.needle_mm} '
                            f'dew_keep={a.dew_keep} back_mm={a.back_mm}'}
    write_log(path, meta, logs)
    if strokes:                                     # commanded points (compare_log cannot rebuild the variants)
        cmd = path.with_name(path.stem + '_cmd.csv')
        with open(cmd, 'w', encoding='utf-8') as f:
            f.write('stroke,variant,x,y,z,press,depth\n')
            for k, st in enumerate(strokes, 1):
                for p in st:
                    f.write(f'{k},{a.stroke_variant[k - 1]},{p[0]:.3f},{p[1]:.3f},{p[2]:.3f},{p[3]:.3f},{p[3] - offset:.3f}\n')
        print(f'명령 점: {cmd}')
    print(f'속도 기록: {path}  (목표 {a.speed:g} mm/s, 공중 진입·이탈 포함, ±20% 밖 = 가감속·속도 흔들림)')
    for k, s in enumerate(logs, 1):
        m = speed_summary(s, a.speed)
        if m is None:
            print(f'  획 {k}: 샘플 부족')
            continue
        print(f"  획 {k}: {m['dur_s']:.2f} s, {m['path_mm']:.1f} mm, 평균 {m['mean']:.1f}, "
              f"10~90% {m['p10']:.1f}~{m['p90']:.1f}, 최대 {m['max']:.1f} mm/s, ±20% 밖 {100 * m['off20']:.0f}% "
              f"(샘플 {m['n']}개, {m['dt_ms']:.0f} ms 간격)")


if __name__ == '__main__':
    main()
