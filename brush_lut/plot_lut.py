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
    a = ap.parse_args()
    rows = []
    for f in a.csvs:
        for r in csv.DictReader(open(f)):
            rows.append({'dir': r['dir'], 'depth': float(r['depth']), 'width_mm': float(r['width_mm'])})
    lut = make_lut(rows)
    out = Path(a.out)
    (out / 'lut.json').write_text(json.dumps(
        {d: [{'depth_mm': p[0], 'width_mm': p[1], 'std_mm': p[2], 'n': p[3]} for p in v] for d, v in lut.items()},
        indent=1))
    for d, v in lut.items():
        print(f"[{d}] 굵기 {v[0][1]:.2f}~{max(p[1] for p in v):.2f} mm, 최대 반복 편차 {max(p[2] for p in v):.2f} mm")
        for target in (1.0, 2.0, 3.0, 4.0, 5.0):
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
