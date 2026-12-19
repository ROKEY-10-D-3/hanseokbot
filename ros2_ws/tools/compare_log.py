"""Compare a write_text.py speed log (real TCP samples) with the commanded stroke paths (no robot needed).

  python3 ros2_ws/tools/compare_log.py ros2_ws/logs/write_<time>.csv           # logs are local (git-ignored)
  python3 ros2_ws/tools/compare_log.py ros2_ws/logs/write_<time>.csv --row 3 --drag-k 1.0   # log before 12/13 evening
  python3 ros2_ws/tools/compare_log.py LOG --strokes 2,4                                             # depth profiles

The commanded path is rebuilt with write_text.py's own planning (plan_text → resample → drag_comp) from the
settings in the log header and the current workspace.json / robot.yaml. Logs before 12/13 evening have no
row / col / drag_k in the header: pass them (--row, --col, --drag-k). If workspace.json was re-measured after the
run, the numbers are meaningless (a warning is printed).

Depth = mm below the first-ink height (pen_zero), from the TCP z: the pen is vertical, so tip depth =
first-ink tip z − TCP-derived tip z. It is the fingertip, not the brush tip: brush bending is not in it.
get_current_posx: actual or target pose is 확인 필요 (DSR manual).

Per run it prints: actual − commanded depth while on paper (all / mid-stroke, 2 mm from both ends excluded),
deepest actual depth, vertical speed at the first-ink crossing, xy distance from the commanded polyline, and how
far the tip was on paper before the start point / past the end point (획 끝 들기 --exit-lead-mm 판정).
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from pathlib import Path

import numpy as np
import yaml

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import workspace_lib as W  # noqa: E402
import write_text_tilt as T  # noqa: E402

ROOT = HERE.parents[1]


def read_log(path):
    """→ (meta dict of str, {stroke: [(t, x, y, z), ...]})"""
    meta, rows = {}, []
    with open(path, encoding='utf-8') as f:
        for line in f:
            if line.startswith('# '):
                k, _, v = line[2:].partition(': ')
                meta[k.strip()] = v.strip()
            else:
                rows.append(line)
    strokes = {}
    for r in csv.DictReader(rows):
        strokes.setdefault(int(r['stroke']), []).append(
            (float(r['t_s']), float(r['x']), float(r['y']), float(r['z'])))
    return meta, strokes


def _num(meta, key, default=None, cast=float):
    v = meta.get(key, '')
    return default if v in ('', 'None') else cast(v)


def commanded(meta, ws, cfg, row=None, col=None, drag_k=None):
    """Rebuild write_text.py's stroke list [(x, y, z, press), ...] for the logged run."""
    pz = ws['pen_zero']
    off = pz['offset_mm']
    dlim = pz.get('max_depth_mm', cfg['zero']['max_depth_mm'])
    dmin_s, _, dmax_s = meta.get('depth', '0~None').partition('~')
    dmin = float(dmin_s or 0)
    dmax = dlim if dmax_s in ('', 'None') else float(dmax_s)
    cell = _num(meta, 'cell_mm')
    line = _num(meta, 'line_mm', cell * float((cfg.get('writing') or {}).get('line_ratio', 1.15)))
    lut = meta.get('lut') or (cfg.get('writing') or {}).get('lut')
    press = None
    if lut and lut != 'none':
        lp = Path(lut) if Path(lut).is_absolute() else ROOT / lut
        press = T.lut_press(json.loads(lp.read_text())['h'], off, dmin, dmax,
                            cell / T.EM if meta.get('true_width') == 'True' else None)
    row = row or _num(meta, 'row', 1, int)
    col = col or _num(meta, 'col', 1, int)
    k = _num(meta, 'drag_k', 0.0) if drag_k is None else drag_k
    glyphs = T.load_glyphs(meta.get('glyphs') or None)
    st = T.plan_text(ws, glyphs, meta['text'], cell, off + dmin, off + dmax, row=row, col=col, line=line, press=press)
    rs = _num(meta, 'resample_mm', 0.0)
    if rs > 0:
        st = [T.resample(s, rs) for s in st]
    hold = _num(meta, 'end_hold', 0.0)                   # 세로획 끝처리 (12/14~; older logs have none → off)
    if hold > 0:
        st = [T.hold_end(s, off, hold) if T.vertical_stroke(s, ws) else s for s in st]
    ck = _num(meta, 'curve_k', 0.0)                    # 곡선 누름 줄이기 (12/15~; 예전 로그엔 없음 → 끔)
    if ck > 0:
        st = [T.curve_ease(s, off, ck, ring='ring_slope' in meta) for s in st]   # 예전 로그는 ㅇ 양 끝이 안 줄었음
    slope = _num(meta, 'start_slope', 0.0)
    if slope > 0:
        st = [T.start_slope(s, off, T.slope_for(s, slope, _num(meta, 'ring_slope', 0.0))) for s in st]
    if k > 0:
        st = [T.drag_comp(s, k, off) for s in st]
    rev = _num(meta, 'reverse_mm', 0.0)
    if rev > 0:
        st = [T.reverse_entry(s, ws, off, rev, ratio=_num(meta, 'reverse_ratio', 0.5)) for s in st]
    return st, off, k, row


def _nearest(p, s):
    """Nearest point of polyline s to xy p → (distance, segment index, fraction)."""
    best = (math.inf, 0, 0.0)
    for m, (a, b) in enumerate(zip(s, s[1:])):
        ax, ay = b[0] - a[0], b[1] - a[1]
        n2 = ax * ax + ay * ay
        t = 0.0 if n2 == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * ax + (p[1] - a[1]) * ay) / n2))
        d = math.hypot(p[0] - a[0] - t * ax, p[1] - a[1] - t * ay)
        if d < best[0]:
            best = (d, m, t)
    return best


def analyse(strokes, logs, ws, off, end_mm=2.0):
    """Per stroke and in total: actual − commanded depth on paper, xy deviation, touchdown vertical speed."""
    flat = {**ws, 'pen_zero': None}
    ink = lambda x, y: W.pen_z(flat, x, y, off)                # TCP z when the tip is at first-ink height
    res = {'ex': [], 'mid': [], 'dev': [], 'depth': [], 'vz': [], 'per': [], 'head': [], 'tail': []}
    for i, s in enumerate(strokes):
        lg = logs.get(i + 1, [])
        cum = [0.0]
        for a, b in zip(s, s[1:]):
            cum.append(cum[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))
        ex, dev, dep, vz = [], [], [], None
        head = tail = 0.0                                       # contact before the start / past the end [mm]
        for j, (t, x, y, z) in enumerate(lg):
            d = ink(x, y) - z
            if d <= 0:
                continue
            if vz is None and j > 0:
                j0 = max(0, j - 3)
                vz = (lg[j0][3] - z) / (t - lg[j0][0]) if t > lg[j0][0] else float('nan')
            if len(s) < 2:
                continue
            dd, m, f = _nearest((x, y), s)
            cd = s[m][3] + f * (s[m + 1][3] - s[m][3]) - off
            pos = cum[m] + f * (cum[m + 1] - cum[m])
            ex.append(d - cd)
            if d > 0.05 and m == 0 and f == 0.0:                  # nearest = start point → before the start
                head = max(head, dd)
            if d > 0.05 and m == len(s) - 2 and f == 1.0:          # nearest = end point → past the end
                tail = max(tail, dd)
            dev.append(dd)
            dep.append(d)
            if end_mm < pos < cum[-1] - end_mm:
                res['mid'].append(d - cd)
        res['ex'] += ex
        res['dev'] += dev
        res['depth'] += dep
        if len(s) >= 2 and lg:
            res['head'].append(head)
            res['tail'].append(tail)
        if vz is not None:
            res['vz'].append(vz)
        res['per'].append({'cmd0': s[0][3] - off, 'cmd1': s[-1][3] - off, 'n': len(ex),
                           'ex_med': float(np.median(ex)) if ex else float('nan'),
                           'ex_max': max(ex) if ex else float('nan'),
                           'dep_max': max(dep) if dep else float('nan'),
                           'dev_max': max(dev) if dev else float('nan'), 'vz': vz})
    return res


def profile(s, lg, ws, off, every=6):
    """Commanded (length mm: depth) and actual (distance from start mm: depth: speed mm/s) for one stroke."""
    flat = {**ws, 'pen_zero': None}
    cum = [0.0]
    for a, b in zip(s, s[1:]):
        cum.append(cum[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))
    cmd = ' '.join(f'{c:.1f}:{p[3] - off:.2f}' for c, p in zip(cum, s))
    out, prev = [], None
    for t, x, y, z in lg[::every]:
        d = W.pen_z(flat, x, y, off) - z
        v = 0.0 if prev is None or t == prev[0] else math.dist((x, y, z), prev[1:]) / (t - prev[0])
        prev = (t, x, y, z)
        if d > -0.5:
            out.append(f'{math.hypot(x - s[0][0], y - s[0][1]):.1f}:{d:.2f}:{v:.0f}')
    return cmd, ' '.join(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('log')
    ap.add_argument('--row', type=int, help='시작 줄 (로그 머리에 없을 때)')
    ap.add_argument('--col', type=int, help='시작 칸 (로그 머리에 없을 때)')
    ap.add_argument('--drag-k', type=float, help='끌림 보상 K (로그 머리에 없을 때, 12/13 이전 로그)')
    ap.add_argument('--strokes', help='깊이 프로필을 볼 획 번호 (예: 2,4)')
    ap.add_argument('--per-stroke', action='store_true', help='획마다 한 줄')
    a = ap.parse_args()
    cfg = yaml.safe_load((HERE.parent / 'config/robot.yaml').read_text())
    ws = W.load(HERE.parent / 'config/workspace.json')
    meta, logs = read_log(a.log)
    if meta.get('pen_length_mm') not in (None, '', 'None'):     # tilted grip (12/14~): the log's own pen length
        ws = {**ws, 'pen': {**(ws.get('pen') or {}), 'length_mm': float(meta['pen_length_mm'])}}
        print(f"붓펜 길이 {float(meta['pen_length_mm']):.2f} mm (기록 머리, 잡기 {meta.get('grip') or 'tilt'})")
    measured = ws['pen_zero'].get('measured', '')
    if measured and meta.get('time', '') and measured.replace(' ', 'T') > meta['time']:
        print(f"경고: pen_zero를 로그({meta['time']}) 뒤에 다시 잼({measured}) — 명령 경로가 그때와 다를 수 있음")
    if 'drag_k' not in meta and a.drag_k is None:
        print('주의: 로그에 drag_k가 없음(12/13 이전 로그) — 끌림 보상을 켰던 실행이면 --drag-k를 주세요')
    strokes, off, k, row = commanded(meta, ws, cfg, a.row, a.col, a.drag_k)
    if len(strokes) != len(logs):
        raise SystemExit(f'획 수가 다름: 명령 {len(strokes)}, 로그 {len(logs)} — --row/--col/텍스트 확인')
    r = analyse(strokes, logs, ws, off)
    p = lambda v, q: float(np.percentile(v, q)) if v else float('nan')
    print(f"'{meta['text']}' {meta.get('speed')} mm/s, {row}줄, 끌림 보상 {k:g}, 획 {len(strokes)}, 접촉 샘플 {len(r['ex'])}")
    print(f"실제−명령 깊이 [mm, +가 더 깊음] 전체: 중앙 {p(r['ex'], 50):+.2f}, 95% {p(r['ex'], 95):+.2f}, 최대 {max(r['ex']):+.2f}")
    print(f"  획 가운데(양끝 2 mm 제외): 중앙 {p(r['mid'], 50):+.2f}, 5% {p(r['mid'], 5):+.2f}, 95% {p(r['mid'], 95):+.2f}")
    print(f"실제 최대 깊이 {max(r['depth']):.2f} mm (0점 기준)")
    print(f"첫 먹 높이를 지날 때 하강 속도 [mm/s]: 중앙 {np.median(r['vz']):.1f}, 범위 {min(r['vz']):.1f}~{max(r['vz']):.1f}")
    print(f"종이 위 xy 이탈 [mm]: 중앙 {p(r['dev'], 50):.2f}, 95% {p(r['dev'], 95):.2f}, 최대 {max(r['dev']):.2f}")
    print(f"획 밖에 닿은 길이 [mm, 첫 먹 아래 0.05 mm 이상]: 시작점 앞 중앙 {p(r['head'], 50):.2f}·90% {p(r['head'], 90):.2f}, "
          f"끝점 뒤 중앙 {p(r['tail'], 50):.2f}·90% {p(r['tail'], 90):.2f}")
    if a.per_stroke:
        print('획 | 명령 깊이 시작→끝 | 실제−명령 중앙/최대 | 실제 최대 깊이 | xy 이탈 최대 | 닿을 때 하강 속도')
        for i, q in enumerate(r['per'], 1):
            print(f"{i:2d} | {q['cmd0']:.2f}→{q['cmd1']:.2f} | {q['ex_med']:+.2f}/{q['ex_max']:+.2f} | "
                  f"{q['dep_max']:.2f} | {q['dev_max']:.2f} | {q['vz'] if q['vz'] is None else round(q['vz'], 1)}")
    for k_ in (int(x) for x in a.strokes.split(',')) if a.strokes else ():
        cmd, act = profile(strokes[k_ - 1], logs.get(k_, []), ws, off)
        print(f'획 {k_} 명령 (길이 mm:깊이): {cmd}')
        print(f'획 {k_} 실제 (시작점에서 mm:깊이:속도): {act}')


if __name__ == '__main__':
    main()
