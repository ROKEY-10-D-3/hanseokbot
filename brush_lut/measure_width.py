"""Scan/photo of a line sheet → width per line, joined to the plan CSV by row-major order.

Take the picture straight from above with a ruler in view, or scan at a known DPI.
usage:
  python3 measure_width.py PHOTO.jpg data/2026-12-13/lines_h.csv            # one-sheet sweep: scale from the 8 mm row pitch
  python3 measure_width.py SCAN.png data/2026-12-12/lines_h.csv --sheet 1 --dpi 600
  python3 measure_width.py PHOTO.jpg data/2026-12-12/lines_h.csv --sheet 1 --px-per-mm 11.8
writes <scan>_widths.csv and <scan>_check.png (detected lines numbered — check the numbering!)
"""
from __future__ import annotations

import argparse
import csv
from pathlib import Path

import numpy as np
import yaml
from PIL import Image, ImageOps

from lutlib import grid_widths, line_widths, row_major


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('image')
    ap.add_argument('plan_csv', help='draw_lines.py가 남긴 lines_h.csv / lines_v.csv')
    ap.add_argument('--sheet', type=int, default=1)
    g = ap.add_mutually_exclusive_group()
    g.add_argument('--dpi', type=float)
    g.add_argument('--px-per-mm', type=float)
    ap.add_argument('--threshold', type=int, default=0, help='0이면 Otsu 자동, 아니면 0~255 (어두운 쪽이 먹)')
    ap.add_argument('--config', default=str(Path(__file__).resolve().parent / 'config.yaml'),
                    help='선 간격(lines.spacing)을 읽을 설정 — 그을 때와 같은 파일')
    ap.add_argument('--no-flatten', dest='flatten', action='store_false',
                    help='그림자·조명 얼룩 평탄화 끄기 (기본: 큰 블러 배경으로 나눔, 12/13 그림자 사진)')
    ap.add_argument('--rotate', default='auto', choices=['auto', '0', '90', '180', '270'],
                    help='사진을 반시계로 돌려 종이 위쪽(깊이 0 줄)이 위로 오게 할 각도. auto: 선을 가로로 눕히고 위 줄이 가는 쪽')
    a = ap.parse_args()

    img = np.asarray(ImageOps.exif_transpose(Image.open(a.image)).convert('L'))   # phone photos carry a rotation tag
    if a.flatten:
        img = flatten(img)
    th = a.threshold or otsu(img)
    plan = sorted((r for r in csv.DictReader(open(a.plan_csv)) if int(r['sheet']) == a.sheet),
                  key=lambda r: int(r['index']))                    # row-major = scan order
    spacing = yaml.safe_load(Path(a.config).read_text(encoding='utf-8'))['lines']['spacing']
    if plan and 'order' in plan[0]:        # one-sheet sweep (2026-12-13): grid cells, scale from the row pitch
        return sweep(a, img, th, plan, spacing)
    if not (a.px_per_mm or a.dpi):
        raise SystemExit('여러 장 배치는 --dpi 또는 --px-per-mm 필요')
    ppm = a.px_per_mm or a.dpi / 25.4
    mask = img <= th  # Otsu returns the last level of the dark class
    spacing_px = spacing * ppm  # rows are separated by about this much (2026-12-13: was a fixed 13 mm)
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


def sweep(a, img, th, plan, spacing):
    n_rows, n_cols = max(int(r['row']) for r in plan), max(int(r['col']) for r in plan)
    cands = []
    for k in ([int(a.rotate) // 90] if a.rotate != 'auto' else [0, 1, 2, 3]):
        im = np.rot90(img, k)
        try:
            found = grid_widths(im <= th, n_rows, n_cols, spacing)
        except ValueError:
            continue
        w = np.array([m['width_mm'] for m in found]).reshape(n_rows, n_cols).mean(1)
        trend = np.corrcoef(np.arange(n_rows), w)[0, 1]                       # deeper rows below → wider
        cands.append((trend, k, im, found))
    if not cands:
        raise SystemExit('선을 찾지 못함: --threshold / --rotate 를 직접 지정')
    trend, k, im, found = max(cands, key=lambda c: c[0])
    print(f'회전 {k * 90}° (반시계), 깊이↔굵기 상관 {trend:+.2f}' + ('  ← auto: 위 줄이 가는 방향으로 고름' if a.rotate == 'auto' else ''))
    by = {(m['row'], m['col']): m for m in found}
    rows = []
    for p in sorted(plan, key=lambda r: int(r['index'])):
        m = by[(int(p['row']), int(p['col']))]
        rows.append({'sheet': p['sheet'], 'index': p['index'], 'order': p['order'], 'row': p['row'], 'col': p['col'],
                     'dir': p['dir'], 'depth': p['depth'], 'repeat': p['repeat'], 'v_p10': p.get('v_p10', ''),
                     'width_mm': round(m['width_mm'], 3), 'width_std_mm': round(m['width_std_mm'], 3),
                     'coverage': round(m['coverage'], 3), 'n_pieces': m['n_pieces'],
                     'px_per_mm': round(m['px_per_mm'], 2), 'length_mm': round(m['length_mm'], 1)})
    out = Path(a.image).with_name(Path(a.image).stem + '_widths.csv')
    with out.open('w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print('기록', out, f'(threshold {th})')
    check(im, [m | {'width_mm': m['width_mm']} for m in found], Path(a.image).with_name(Path(a.image).stem + '_check.png'))


def flatten(img, sigma_frac=0.02):
    """Divide by a heavily blurred background (closing removes the ink first) → even paper brightness under shadows."""
    from scipy import ndimage as ndi
    f = img.astype(float)
    k = max(15, int(sigma_frac * max(img.shape)))
    bg = ndi.grey_closing(f[::4, ::4], size=(k // 4 + 1, k // 4 + 1))           # ink (dark, thin) filled by paper
    bg = ndi.gaussian_filter(bg, k / 8)
    bg = ndi.zoom(bg, (img.shape[0] / bg.shape[0], img.shape[1] / bg.shape[1]), order=1)[:img.shape[0], :img.shape[1]]
    return np.clip(f / np.maximum(bg, 1) * 230, 0, 255).astype(np.uint8)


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
