"""쓰는 중 힘 기록 (예외 처리 E5 과도한 누름 1단계, 2026-12-15).

E5는 "붓펜을 너무 세게 누르면 멈춤"인데, 문턱을 정하려면 먼저 두 가지를 재야 함:
  1. 공중 잡음: 붓이 종이에 안 닿을 때 get_tool_force Fz가 얼마나 흔들리는지 (움직임·가감속 포함)
  2. 깊이별 힘: 얕게(0~0.5 mm) ~ 최대 깊이(2.2 mm)로 누를 때 Fz가 공중 기준에서 얼마나 바뀌는지
  둘이 확실히 떨어져 있어야 문턱을 둘 수 있음 (붓펜은 부드러워 힘이 작을 수 있음 → 못 가르면 E5는 위치 제한만).

기록: write_text_tilt.py --log-force → ros2_ws/logs/write_tilt_<시각>_force.csv
  열: stroke, t_s, x, y, z (손끝 위치), depth_mm (그 위치의 깊이 = 0점 아래 mm, 음수 = 종이 위 공중),
      cmd_max_depth (그 획에서 명령한 가장 깊은 값, --hover-mm 뺀 값), base_fz·base_sd (획 시작 전 공중에 멈춰
      8번 읽은 평균·표준편차), fx fy fz (베이스 좌표 N), dfz = fz − base_fz
  깊이는 손끝 z로 계산 (0점·붓펜 길이가 틀리면 같이 틀림: tilt는 아직 길이 계산값 37.2 mm)

분석:
  python3 ros2_ws/tools/force_log.py ros2_ws/logs/write_tilt_<시각>_force.csv
  python3 ros2_ws/tools/force_log.py <허공 기록> <종이 기록> --plot     # 여러 파일 합쳐 보기 + 그래프 PNG
  python3 ros2_ws/tools/force_log.py ros2_ws/logs/force_steps_<시각>.csv   # 힘 계단 시험 (먼저 할 것)

힘 계단 시험 (write_text_tilt.py --force-steps): 글씨 없이 쓰기 영역 위에서 아래로, 깊이마다 새 점을 찍으며 멈춰서 읽음.
  점마다 공중 기준(base) → 누름(press) → 다시 공중(after)을 모두 내려오며 읽음: get_tool_force는 관절 토크 추정이라
  움직인 방향에 따라 ~1 N 어긋남 (12/15 첫 시험). 정상 깊이(≤2.2 mm)와 그보다 깊은 점(--allow-deep)의 힘을 비교해
  과도한 누름 문턱을 정함 → 잡히면 2단계(쓰는 중 감시)
"""
from __future__ import annotations

import argparse
import csv
import math
from pathlib import Path

COLS = ('stroke', 't_s', 'x', 'y', 'z', 'depth_mm', 'cmd_max_depth', 'base_fz', 'base_sd', 'fx', 'fy', 'fz', 'dfz')
AIR_BELOW = -0.3          # depth_mm < 이 값 = 공중 (0점이 ±0.3 mm쯤 틀려도 공중으로 확실한 것만)
BINS = ((-0.3, 0.0), (0.0, 0.5), (0.5, 1.0), (1.0, 1.5), (1.5, 2.0), (2.0, 2.5), (2.5, 9.9))


def stroke_rows(k, flog, base, base_sd, depth_fn, cmd_max):
    """One stroke's samples → CSV rows (dicts). flog: [(t, x, y, z, fx, fy, fz)]; depth_fn(x, y, z) → depth mm."""
    rows = []
    if not flog:
        return rows
    t0 = flog[0][0]
    for t, x, y, z, fx, fy, fz in flog:
        rows.append({'stroke': k, 't_s': t - t0, 'x': x, 'y': y, 'z': z, 'depth_mm': depth_fn(x, y, z),
                     'cmd_max_depth': cmd_max, 'base_fz': base[2], 'base_sd': base_sd,
                     'fx': fx, 'fy': fy, 'fz': fz, 'dfz': fz - base[2]})
    return rows


def write_csv(path, meta, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fmt = {'stroke': '{:d}', 't_s': '{:.4f}'}
    with open(path, 'w', encoding='utf-8') as f:
        for k, v in meta.items():
            f.write(f'# {k}: {v}\n')
        f.write(','.join(COLS) + '\n')
        for r in rows:
            f.write(','.join(fmt.get(c, '{:.3f}').format(r[c]) for c in COLS) + '\n')
    return path


def read_csv(path):
    lines = [ln for ln in Path(path).read_text(encoding='utf-8').splitlines() if ln and not ln.startswith('#')]
    out = []
    for r in csv.DictReader(lines):
        d = {c: float(r[c]) for c in COLS}
        d['stroke'] = int(d['stroke'])
        out.append(d)
    return out


def _pct(vals, q):
    """Percentile q (0~100) with linear interpolation; empty → nan."""
    v = sorted(vals)
    if not v:
        return math.nan
    i = (len(v) - 1) * q / 100.0
    lo = int(math.floor(i))
    hi = min(lo + 1, len(v) - 1)
    return v[lo] + (v[hi] - v[lo]) * (i - lo)


def stats(vals):
    v = [x for x in vals if math.isfinite(x)]
    if not v:
        return None
    m = sum(v) / len(v)
    return {'n': len(v), 'mean': m, 'sd': math.sqrt(sum((x - m) ** 2 for x in v) / len(v)),
            'p5': _pct(v, 5), 'p95': _pct(v, 95), 'abs_p99': _pct([abs(x) for x in v], 99),
            'abs_max': max(abs(x) for x in v)}


def summarize(rows, air_below=AIR_BELOW):
    """→ {'air': stats of dfz in the air, 'base_sd': median baseline sd, 'bins': [(lo, hi, stats)],
          'deep': stats of the deepest bin with samples, 'sign': +1/-1 (direction Fz moves when pressing) or 0,
          'sep': deep |mean| / air abs_p99 (how far pressing stands out from the noise; >3 = clearly separable)}"""
    ok = [r for r in rows if math.isfinite(r['dfz'])]
    air = stats([r['dfz'] for r in ok if r['depth_mm'] < air_below])
    sds = sorted(r['base_sd'] for r in ok if math.isfinite(r['base_sd']))
    bins = []
    for lo, hi in BINS:
        s = stats([r['dfz'] for r in ok if lo <= r['depth_mm'] < hi])
        if s:
            bins.append((lo, hi, s))
    deep = next((s for lo, hi, s in reversed(bins) if lo >= 0.0), None)
    sign = 0
    if deep and abs(deep['mean']) > 1e-9:
        sign = 1 if deep['mean'] > 0 else -1
    sep = None
    if deep and air and air['abs_p99'] > 1e-9:
        sep = abs(deep['mean']) / air['abs_p99']
    return {'air': air, 'base_sd': _pct(sds, 50) if sds else math.nan, 'bins': bins, 'deep': deep,
            'sign': sign, 'sep': sep, 'n': len(ok), 'n_nan': len(rows) - len(ok)}


def stroke_line(k, rows, air_below=AIR_BELOW):
    """One printed line per stroke (write_text_tilt.py after writing)."""
    if not rows:
        return f'  획 {k}: 힘 샘플 없음'
    r0 = rows[0]
    air = [r['dfz'] for r in rows if r['depth_mm'] < air_below and math.isfinite(r['dfz'])]
    on = [r for r in rows if r['depth_mm'] >= 0.0 and math.isfinite(r['dfz'])]
    txt = (f"  획 {k}: 공중 기준 Fz {r0['base_fz']:+.2f} N (±{r0['base_sd']:.2f}), 명령 최대 깊이 {r0['cmd_max_depth']:.2f} mm, "
           f"샘플 {len(rows)}개")
    if air:
        txt += f", 공중 이동 중 ΔFz 최대 {max(abs(v) for v in air):.2f} N"
    if on:
        d = max(on, key=lambda r: r['depth_mm'])
        txt += (f", 닿은 동안 ΔFz {min(r['dfz'] for r in on):+.2f}~{max(r['dfz'] for r in on):+.2f} N "
                f"(가장 깊은 {d['depth_mm']:.2f} mm에서 {d['dfz']:+.2f} N)")
    else:
        txt += ', 종이 닿은 샘플 없음 (허공)'
    return txt


def report(s):
    """Analysis text from summarize()."""
    out = [f"샘플 {s['n']}개" + (f" (힘 읽기 실패 {s['n_nan']}개 제외)" if s['n_nan'] else '')]
    a = s['air']
    if a:
        out.append(f"공중 잡음 (깊이 < {AIR_BELOW:g} mm, 이동·가감속 포함): ΔFz 평균 {a['mean']:+.2f}, 표준편차 {a['sd']:.2f}, "
                   f"|ΔFz| 99% {a['abs_p99']:.2f}, 최대 {a['abs_max']:.2f} N (샘플 {a['n']}개)")
    else:
        out.append('공중 샘플 없음 (진입·이탈이 공중인지, --hover-mm 확인)')
    out.append(f"멈춰 읽은 공중 기준의 흔들림 (획별 표준편차 중앙값): {s['base_sd']:.2f} N")
    out.append('깊이별 ΔFz (깊이 = 손끝 z로 계산, 0점 기준 mm):')
    for lo, hi, b in s['bins']:
        rng = f'{lo:+.1f}~{hi:+.1f}' if hi < 9 else f'{lo:+.1f}~'
        out.append(f"  {rng:>10} mm: 평균 {b['mean']:+.2f} N, 5~95% {b['p5']:+.2f}~{b['p95']:+.2f}, 샘플 {b['n']}개")
    if s['deep'] is None:
        out.append('판단: 종이에 닿은 샘플이 없음 → 종이에 쓰는 기록이 필요 (--hover-mm 없이 또는 0.5~0.8)')
    elif s['sep'] is None:
        out.append('판단: 공중 샘플이 없어 잡음과 비교 못 함 → 허공 기록(--hover-mm 30 --log-force)을 같이 넣어 분석')
    else:
        way = {1: '+ (위로)', -1: '− (아래로)', 0: '?'}[s['sign']]
        out.append(f"누를수록 Fz가 {way} 쪽으로 바뀜. 가장 깊은 구간 평균 |ΔFz| {abs(s['deep']['mean']):.2f} N ÷ 공중 잡음 99% "
                   f"{s['air']['abs_p99']:.2f} N = {s['sep']:.1f}배")
        if s['sep'] >= 3:
            out.append('  → 확실히 구분됨: 문턱을 공중 잡음 99%의 2배 이상, 최대 깊이 힘보다 위에 둘 수 있음 (2단계로)')
        elif s['sep'] >= 1.5:
            out.append('  → 겨우 구분됨: 문턱은 최대 깊이 힘의 1.5~2배 이상에만 (오작동 주의, 여러 번 더 재기)')
        else:
            out.append('  → 잡음에 묻힘: 힘으로 과도한 누름을 못 잡음 → E5는 깊이 제한(max_press_mm)만으로')
    return '\n'.join(out)


STEP_COLS = ('way', 'dot', 'depth_cmd', 'depth_mm', 'z', 'n', 'fx', 'fy', 'fz', 'fz_sd', 'dfz')
INT_COLS = ('dot', 'n')


def write_steps(path, meta, rows):
    """write_text_tilt.py --force-steps: one row per reading. way = air (first dot, above the paper: noise),
    press (dot k at its depth), lift (back up in the air after dot k: does the force return to the baseline?)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        for k, v in meta.items():
            f.write(f'# {k}: {v}\n')
        f.write(','.join(STEP_COLS) + '\n')
        for r in rows:
            f.write(','.join(r[c] if c == 'way' else str(int(r[c])) if c in INT_COLS else f'{r[c]:.3f}'
                             for c in STEP_COLS) + '\n')
    return path


def read_steps(path):
    lines = [ln for ln in Path(path).read_text(encoding='utf-8').splitlines() if ln and not ln.startswith('#')]
    out = []
    for r in csv.DictReader(lines):
        d = {c: r[c] if c == 'way' else int(r[c]) if c in INT_COLS else float(r[c]) for c in STEP_COLS}
        out.append(d)
    return out


def steps_report(rows, dlim=2.2):
    """Step test (base / press / after per dot, all read coming down) → can Fz tell an over-deep press?
    noise = how far the same air reading moves at the same dot (|after − base|) or within one reading (±);
    signal = press − base at each depth."""
    by = {}
    for r in rows:
        by.setdefault(r['dot'], {})[r['way']] = r
    dots = [by[k] for k in sorted(by) if 'base' in by[k] and 'press' in by[k]]
    if not dots:
        return '판단 못 함: 기준(base)과 누름(press)을 둘 다 읽은 점이 없음'
    sds = [d[w]['fz_sd'] for d in dots for w in ('base', 'press', 'after') if w in d]
    ret = [abs(d['after']['dfz']) for d in dots if 'after' in d]
    rmed = _pct(ret, 50) if ret else math.nan
    noise = max(max(sds), rmed if ret else 0.0, 0.05)
    bases = [d['base']['fz'] for d in dots]
    out = [f"한 번 읽을 때 흔들림(±) 최대 {max(sds):.2f} N, 같은 점 기준 되돌아옴 |after − base| 중앙값 "
           + (f"{rmed:.2f} 최대 {max(ret):.2f} N" if ret else '없음') + f" → 잡음 {noise:.2f} N",
           f"점마다 기준 Fz {min(bases):+.2f} ~ {max(bases):+.2f} N (자세·시간에 따라 움직임 → 점마다 기준을 따로 씀)",
           '깊이별 누른 힘 ΔFz = press − base:']
    for d in dots:
        p = d['press']
        bar = '#' * min(40, int(round(abs(p['dfz']) / max(noise, 1e-9))))
        out.append(f"  {p['depth_cmd']:+5.2f} mm {p['dfz']:+6.2f} N  {bar}"
                   + ('  ← 한계 넘음' if p['depth_cmd'] > dlim + 1e-9 else ''))
    deep = dots[-1]['press']
    sgn = 1 if deep['dfz'] >= 0 else -1
    first = next((d['press'] for d in dots if sgn * d['press']['dfz'] > 3 * noise), None)
    out.append('잡음 3배를 처음 넘는 깊이: ' + (f"{first['depth_cmd']:g} mm (ΔFz {first['dfz']:+.2f} N)" if first else '없음'))
    normal = [d['press'] for d in dots if d['press']['depth_cmd'] <= dlim + 1e-9]
    over = [d['press'] for d in dots if d['press']['depth_cmd'] > dlim + 1e-9]
    if normal and over:
        hi = max(sgn * p['dfz'] for p in normal)
        thr = hi + 3 * noise
        caught = [p for p in over if sgn * p['dfz'] > thr]
        out.append(f"정상 깊이(≤{dlim:g} mm) 최대 |ΔFz| {hi:.2f} N + 잡음 3배 = 문턱 후보 {thr:.2f} N "
                   f"(누르는 방향 {'+' if sgn > 0 else '−'})")
        out.append('  → 한계를 넘은 점 중 문턱을 넘는 것: '
                   + (', '.join(f"{p['depth_cmd']:g} mm ({p['dfz']:+.2f} N)" for p in caught) if caught else '없음'))
        out.append('판단: ' + (f"{caught[0]['depth_cmd']:g} mm부터 힘으로 과도한 누름을 잡을 수 있음 → 2단계(쓰는 중 감시)로. "
                             '같은 시험을 한 번 더 해 재현되는지 먼저' if caught else
                             '한계를 넘어도 문턱을 못 넘음 → 힘으로는 못 잡음, E5는 깊이 제한(max_press_mm)만으로'))
    else:
        r_ = abs(deep['dfz']) / noise
        out.append(f"가장 깊은 {deep['depth_cmd']:g} mm: 잡음의 {r_:.1f}배 — "
                   + ('깊이에 따라 Fz가 바뀜' if r_ >= 3 else '잡음과 비슷함')
                   + f" (과도한 누름을 보려면 {dlim:g} mm보다 깊은 점이 필요: --allow-deep)")
    out.append('종이: 위에서 아래로 점 = 얕은 → 깊은 순서 (처음 먹이 묻은 점 = 실제 0점 근처)')
    return '\n'.join(out)


def plot(rows, path):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    ok = [r for r in rows if math.isfinite(r['dfz'])]
    fig, ax = plt.subplots(figsize=(7, 4.5))
    air = [r for r in ok if r['depth_mm'] < AIR_BELOW]
    on = [r for r in ok if r['depth_mm'] >= AIR_BELOW]
    ax.scatter([r['depth_mm'] for r in air], [r['dfz'] for r in air], s=6, c='#888888', label='air')
    ax.scatter([r['depth_mm'] for r in on], [r['dfz'] for r in on], s=6, c='#c0392b', label='paper / near zero')
    ax.axvline(0.0, color='k', lw=0.6)
    ax.axhline(0.0, color='k', lw=0.6)
    ax.set_xlim(max(-3.0, min((r['depth_mm'] for r in ok), default=-3.0)), None)
    ax.set_xlabel('depth below pen zero [mm] (from TCP z)')
    ax.set_ylabel('Fz - air baseline [N]')
    ax.legend()
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(path, dpi=120)
    plt.close(fig)
    return path


def main():
    ap = argparse.ArgumentParser(description='쓰는 중 힘 기록 분석 (E5 1단계): 공중 잡음 vs 깊이별 Fz')
    ap.add_argument('csv', nargs='+', help='write_text_tilt.py --log-force 가 만든 *_force.csv (여러 개면 합침)')
    ap.add_argument('--plot', action='store_true', help='깊이-ΔFz 그래프 PNG를 첫 파일 옆에 저장')
    a = ap.parse_args()
    if all(Path(p).name.startswith('force_steps_') for p in a.csv):
        for p in a.csv:
            print(f'== {p}')
            print(steps_report(read_steps(p)))   # dlim 기본 2.2 (pen_zero.max_depth_mm)
        return
    rows = []
    for p in a.csv:
        rows += read_csv(p)
    print(report(summarize(rows)))
    if a.plot:
        out = Path(a.csv[0]).with_suffix('.png')
        print(f'그래프: {plot(rows, out)}')


if __name__ == '__main__':
    main()
