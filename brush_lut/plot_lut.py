"""Width CSVs → depth↔width LUT (lut.json) and a plot (lut.png).

usage: python3 plot_lut.py data/2026-12-12/*_widths.csv --out data/2026-12-12
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from lutlib import depth_for_width, make_lut


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('csvs', nargs='+')
    ap.add_argument('--out', required=True)
    ap.add_argument('--repeats', help='이 반복(긋는 순서)만 쓰기, 예: 2,3 (첫 바퀴는 붓이 덜 풀려 가늘게 나옴, 12/13)')
    ap.add_argument('--min-coverage', type=float, default=0.9, help='선 길이 중 먹이 덮인 비율이 이보다 낮으면 제외')
    a = ap.parse_args()
    rows = []
    for f in a.csvs:
        for r in csv.DictReader(open(f)):
            if a.repeats and r.get('repeat') not in a.repeats.split(','):
                continue
            if float(r.get('coverage') or 1) < a.min_coverage:      # broken (dotted) line: width is not defined
                print(f"  제외: {r['dir']} 깊이 {r['depth']} {r.get('col', '')}열 (먹 덮인 비율 {float(r['coverage']):.0%})")
                continue
            rows.append({'dir': r['dir'], 'depth': float(r['depth']), 'width_mm': float(r['width_mm'])})
    lut = make_lut(rows)
    out = Path(a.out)
    (out / 'lut.json').write_text(json.dumps(
        {d: [{'depth_mm': p[0], 'width_mm': p[1], 'std_mm': p[2], 'n': p[3]} for p in v] for d, v in lut.items()},
        indent=1))
    for d, v in lut.items():
        print(f"[{d}] 굵기 {v[0][1]:.2f}~{max(p[1] for p in v):.2f} mm, 최대 반복 편차 {max(p[2] for p in v):.2f} mm")
        for target in (0.5, 1.0, 1.5, 2.0):
            print(f'   굵기 {target} mm → 깊이 {depth_for_width(v, target):.2f} mm')

    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(6, 4))
    for d, v in lut.items():
        ax.errorbar([p[0] for p in v], [p[1] for p in v], yerr=[p[2] for p in v], marker='o', capsize=3,
                    label={'h': 'horizontal →', 'hr': 'horizontal ←', 'v': 'vertical ↓', 'vr': 'vertical ↑'}.get(d, d))
    ax.set_xlabel('depth [mm]')
    ax.set_ylabel('line width [mm]')
    ax.grid(alpha=.3)
    ax.legend()
    fig.savefig(out / 'lut.png', dpi=150, bbox_inches='tight')
    print('기록', out / 'lut.json', out / 'lut.png')


if __name__ == '__main__':
    main()
