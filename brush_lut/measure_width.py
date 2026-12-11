"""Scan/photo of a line sheet → width per line, joined to the plan CSV by row-major order.

Take the picture straight from above with a ruler in view, or scan at a known DPI.
usage:
  python3 measure_width.py SCAN.png data/2026-12-12/lines_h.csv --sheet 1 --dpi 600
  python3 measure_width.py PHOTO.jpg data/2026-12-12/lines_h.csv --sheet 1 --px-per-mm 11.8
writes <scan>_widths.csv and <scan>_check.png (detected lines numbered — check the numbering!)
"""
from __future__ import annotations

import argparse
import csv
from pathlib import Path

import numpy as np
from PIL import Image

from lutlib import line_widths, row_major


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('image')
    ap.add_argument('plan_csv', help='draw_lines.py가 남긴 lines_h.csv / lines_v.csv')
    ap.add_argument('--sheet', type=int, default=1)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument('--dpi', type=float)
    g.add_argument('--px-per-mm', type=float)
    ap.add_argument('--threshold', type=int, default=0, help='0이면 Otsu 자동, 아니면 0~255 (어두운 쪽이 먹)')
    a = ap.parse_args()

    ppm = a.px_per_mm or a.dpi / 25.4
    img = np.asarray(Image.open(a.image).convert('L'))
    th = a.threshold or otsu(img)
    mask = img <= th  # Otsu returns the last level of the dark class
    plan = [r for r in csv.DictReader(open(a.plan_csv)) if int(r['sheet']) == a.sheet]
    spacing_px = 13 * ppm  # config lines.spacing default; rows are separated by about this much
    found = row_major(line_widths(mask, ppm), row_tol_px=spacing_px / 2)
    if a.plan_csv.endswith(('lines_v.csv', 'lines_v_plan.csv')):
        # vertical sheets: lines are columns, so order left-to-right first
        found = sorted(found, key=lambda m: (round(m['cx_px'] / (spacing_px / 2)), m['cy_px']))
    if len(found) != len(plan):
        print(f'경고: 찾은 선 {len(found)}개 ≠ 계획 {len(plan)}개 — check 그림을 보고 threshold/잘라내기 확인')
    if not found:
        raise SystemExit('선을 찾지 못함: --threshold 를 직접 지정하거나 이미지를 확인')
    out = Path(a.image).with_name(Path(a.image).stem + '_widths.csv')
    rows = []
    for p, m in zip(plan, found):
        rows.append({'sheet': p['sheet'], 'index': p['index'], 'dir': p['dir'], 'depth': p['depth'],
                     'repeat': p['repeat'], 'width_mm': round(m['width_mm'], 3),
                     'width_std_mm': round(m['width_std_mm'], 3), 'length_mm': round(m['length_mm'], 1)})
    with out.open('w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print('기록', out, f'(threshold {th})')
    check(img, found, Path(a.image).with_name(Path(a.image).stem + '_check.png'))


def otsu(img):
    hist = np.bincount(img.ravel(), minlength=256).astype(float)
    p = hist / hist.sum()
    w = np.cumsum(p)
    mu = np.cumsum(p * np.arange(256))
    with np.errstate(divide='ignore', invalid='ignore'):
        s = (mu[-1] * w - mu) ** 2 / (w * (1 - w))
    return int(np.nanargmax(s))


def check(img, found, path):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(10, 7))
    ax.imshow(img, cmap='gray')
    for k, m in enumerate(found, 1):
        ax.text(m['cx_px'], m['cy_px'], f"{k}:{m['width_mm']:.2f}", color='red', fontsize=7)
    ax.axis('off')
    fig.savefig(path, dpi=120, bbox_inches='tight')
    print('확인용 그림', path)


if __name__ == '__main__':
    main()
