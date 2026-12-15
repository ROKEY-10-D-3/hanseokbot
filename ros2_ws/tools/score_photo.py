"""Score a photo of written characters against the 조선궁서체 font (offline evaluation, no robot needed).

The robot writes without a camera; this tool only grades photos afterwards so settings can be compared with numbers
instead of by eye (12/13: "느린 쪽이 더 고움", "smooth_v6 조금 깔끔" were photo judgements).

  # photo with the --marks L corners visible: give their pixel positions TL TR BR BL (full-resolution pixels)
  python3 ros2_ws/tools/score_photo.py PHOTO.jpg --log ros2_ws/logs/write_A.csv --log ros2_ws/logs/write_B.csv \\
      --marks 812,640 3620,655 3600,2410 830,2395
  # any known points instead (paper mm, v up from the paper's bottom edge); 3+ points → --affine
  python3 ros2_ws/tools/score_photo.py PHOTO.jpg --log LOG --pt 530,712=0,148 --pt 1735,815=70,133 ... --affine
  # old photos without marks: the warm-up line centres (robot-drawn, one row) → --similar (no perspective)
  python3 ros2_ws/tools/score_photo.py 12083.jpg --log A --log B --pt 1908,825=80,133 --pt 2355,820=105,133 \
      --pt 2807,814.5=130,133 --similar

Steps: photo → paper mm (homography from the points, or affine) → ink mask (darker than the local paper) → for each
character of each logged row: render the font in its cell (same mapping as write_text.plan_text), find the shift
within ±--search mm that overlaps best (reported separately as position error), then at that shift:
  IoU        ink ∩ font / ink ∪ font
  over       ink outside the font, / font area (tails, blobs)
  miss       font not inked, / font area (thin ends, gaps)
  width      along the glyph centreline: 2 × distance-transform maximum within 1 mm, ink ÷ font (median, per stroke)
Writes score.csv (per character), strokes.csv (per stroke width) and overlay.png (red = font outline) to --out.
Mark corners: (k, H − k), (W − k, H − k), (W − k, k), (k, k) in paper mm, k = margin + MARK_INSET_MM (0.75, 12/15~;
photos with marks drawn before 12/15 were at k = margin).
Paper corners are only as good as the paper's placement (it can sit 1–2 mm off the robot frame); marks are drawn by
the robot, so they rectify to the robot's paper frame.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import compare_log as C  # noqa: E402
import workspace_lib as W  # noqa: E402
import write_text_tilt as T  # noqa: E402

ROOT = HERE.parents[1]
FONT = ROOT / 'glyph_data/data/chosun_gs/chosun.ttf'


def parse_pt(s):
    """'px,py=u,v' → ((px, py), (u, v))"""
    a, _, b = s.partition('=')
    return tuple(map(float, a.split(','))), tuple(map(float, b.split(',')))


def paper_transform(pairs, size_mm, ppm, affine=False, similar=False):
    """3×3 matrix photo px → canvas px (paper mm × ppm, row 0 = paper top)."""
    ph = size_mm[1]
    src = np.float32([p for p, _ in pairs])
    dst = np.float32([(u * ppm, (ph - v) * ppm) for _, (u, v) in pairs])
    if similar:                                               # rotation + one scale + shift: 2+ points, even collinear
        if len(pairs) < 2:
            raise SystemExit('기준점이 2개 이상 필요')
        m, _ = cv2.estimateAffinePartial2D(src, dst, method=cv2.LMEDS)
        return np.vstack([m, [0, 0, 1]])
    if affine or len(pairs) < 4:
        if len(pairs) < 3:
            raise SystemExit('기준점이 3개 이상 필요')
        m, _ = cv2.estimateAffine2D(src, dst, method=cv2.LMEDS)
        return np.vstack([m, [0, 0, 1]])
    m, _ = cv2.findHomography(src, dst, 0)
    return m


def ink_mask(gray, ppm):
    """Ink = darker than the local paper by more than an Otsu threshold on that difference."""
    k = int(ppm * 6) | 1                                      # paper background: median over ~6 mm (strokes ≤ 2.5 mm)
    small = cv2.resize(gray, None, fx=0.25, fy=0.25, interpolation=cv2.INTER_AREA)
    bg = cv2.resize(cv2.medianBlur(small, max(3, (k // 4) | 1)), gray.shape[::-1], interpolation=cv2.INTER_LINEAR)
    diff = cv2.subtract(bg, gray)
    th, _ = cv2.threshold(diff[gray > 0], 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    th = max(th, 20)
    return (diff > th) & (gray > 0), th


def font_mask(ch, shape, u0, vtop, cell, ph, ppm):
    """Font glyph filled in canvas px, placed exactly like write_text.plan_text (u = u0 + x·s, v = vtop − (y − EM_TOP)·s)."""
    s = cell / T.EM
    im = Image.new('L', (shape[1], shape[0]), 0)
    font = ImageFont.truetype(str(FONT), max(1, int(round(T.EM * s * ppm))))
    ImageDraw.Draw(im).text((u0 * ppm, (ph - vtop + (0 - T.EM_TOP) * s) * ppm), ch, fill=255, font=font, anchor='ls')
    return np.array(im) > 127


def best_shift(ink, fm, box, r):
    """Shift (dy, dx) px of the font within ±r px that maximises IoU with the ink inside the box. → (dy, dx, iou)"""
    y0, y1, x0, x1 = box
    tpl = fm[y0:y1, x0:x1].astype(np.float32)
    img = ink[y0 - r:y1 + r, x0 - r:x1 + r].astype(np.float32)
    if tpl.sum() == 0 or img.shape[0] < tpl.shape[0] or img.shape[1] < tpl.shape[1]:
        return 0, 0, 0.0
    inter = cv2.matchTemplate(img, tpl, cv2.TM_CCORR)
    win = cv2.boxFilter(img, -1, (tpl.shape[1], tpl.shape[0]), normalize=False, anchor=(0, 0),
                        borderType=cv2.BORDER_CONSTANT)[:inter.shape[0], :inter.shape[1]]
    iou = inter / np.maximum(tpl.sum() + win - inter, 1)
    j = np.unravel_index(np.argmax(iou), iou.shape)
    return int(j[0] - r), int(j[1] - r), float(iou[j])


def shift(a, dy, dx):
    out = np.zeros_like(a)
    h, w = a.shape
    out[max(dy, 0):h + min(dy, 0), max(dx, 0):w + min(dx, 0)] = a[max(-dy, 0):h + min(-dy, 0), max(-dx, 0):w + min(-dx, 0)]
    return out


def widths_along(dt, pts, rad):
    """2 × max distance transform within rad px of each point → width px per point."""
    h, w = dt.shape
    out = []
    for x, y in pts:
        xi, yi = int(round(x)), int(round(y))
        y0, y1, x0, x1 = max(yi - rad, 0), min(yi + rad + 1, h), max(xi - rad, 0), min(xi + rad + 1, w)
        out.append(2.0 * float(dt[y0:y1, x0:x1].max()) if y1 > y0 and x1 > x0 else 0.0)
    return out


def score_row(meta, ws, glyphs_default, ink, ppm, search_mm, overlay):
    w = ws['workspace']
    pw, ph = w['size_mm']
    text = meta['text']
    cell = float(meta['cell_mm'])
    line = float(meta['line_mm']) if meta.get('line_mm') not in (None, '', 'None') else 1.15 * cell
    row, col = int(meta.get('row') or 1), int(meta.get('col') or 1)
    glyphs = T.load_glyphs(meta.get('glyphs') or None) if meta.get('glyphs') else glyphs_default
    s = cell / T.EM
    r = int(round(search_mm * ppm))
    dt_ink = cv2.distanceTransform(ink.astype(np.uint8), cv2.DIST_L2, 5)
    rows, strokes = [], []
    for ch, (rr, cc, u0, vtop) in zip(text, T.layout(ws, len(text), cell, row, col, line)):
        if ch == ' ':
            continue
        fm = font_mask(ch, ink.shape, u0, vtop, cell, ph, ppm)
        pad = int(round(1.0 * ppm))
        box = (int((ph - vtop) * ppm) - pad, int((ph - vtop + cell) * ppm) + pad, int(u0 * ppm) - pad, int((u0 + cell) * ppm) + pad)
        dy, dx, iou = best_shift(ink, fm, box, r)
        fs = shift(fm, dy, dx)
        y0, y1, x0, x1 = box[0] + min(dy, 0), box[1] + max(dy, 0), box[2] + min(dx, 0), box[3] + max(dx, 0)
        k_ink, k_f = ink[y0:y1, x0:x1], fs[y0:y1, x0:x1]
        fa = max(int(k_f.sum()), 1)
        over = float((k_ink & ~k_f).sum()) / fa
        miss = float((k_f & ~k_ink).sum()) / fa
        dt_f = cv2.distanceTransform(fs.astype(np.uint8), cv2.DIST_L2, 5)
        ratios = []
        for k, st in enumerate(glyphs[ch]['s'], 1):
            pts = [((u0 + x * s) * ppm + dx, (ph - vtop + (y - T.EM_TOP) * s) * ppm + dy) for x, y, _ in st['p']]
            wf = np.array(widths_along(dt_f, pts, int(round(ppm))))
            wi = np.array(widths_along(dt_ink, pts, int(round(ppm))))
            ok = wf > 0.3 * ppm
            if ok.any():
                rat = float(np.median(wi[ok] / wf[ok]))
                ratios.append(rat)
                strokes.append({'text': text, 'row': rr, 'char': ch, 'stroke': k, 'font_w_mm': round(float(np.median(wf[ok])) / ppm, 2),
                                'ink_w_mm': round(float(np.median(wi[ok])) / ppm, 2), 'ratio': round(rat, 2)})
        rows.append({'text': text, 'glyphs': Path(meta.get('glyphs') or 'adopted').parent.name or 'adopted', 'row': rr, 'col': cc, 'char': ch,
                     'dx_mm': round(dx / ppm, 2), 'dy_mm': round(-dy / ppm, 2), 'iou': round(iou, 3),
                     'over': round(over, 3), 'miss': round(miss, 3),
                     'width_ratio': round(float(np.median(ratios)), 2) if ratios else ''})
        if overlay is not None:
            cs, _ = cv2.findContours(fs.astype(np.uint8), cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
            cv2.drawContours(overlay, cs, -1, (0, 0, 255), 1)
            cv2.rectangle(overlay, (box[2] + pad, box[0] + pad), (box[3] - pad, box[1] - pad), (200, 160, 0), 1)
    return rows, strokes


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('photo')
    ap.add_argument('--log', action='append', required=True, help='그 줄을 쓴 write_text 로그 (줄마다 하나)')
    ap.add_argument('--marks', nargs=4, metavar='PX,PY', help='기준 표식 ㄱ자 꼭짓점 픽셀: 왼위 오른위 오른아래 왼아래')
    ap.add_argument('--pt', action='append', default=[], metavar='PX,PY=U,V', help='임의 기준점 (종이 mm, v는 종이 아래 끝에서 위로)')
    ap.add_argument('--affine', action='store_true', help='호모그래피 대신 아핀 (점이 한쪽에 몰렸을 때)')
    ap.add_argument('--similar', action='store_true',
                    help='닮음 변환(회전·축척·이동): 점이 한 줄에 있을 때(예: 길들이기 선 가운데들). 원근은 못 고침')
    ap.add_argument('--ppm', type=float, default=10.0, help='펼친 종이 해상도 [px/mm] (기본 10)')
    ap.add_argument('--search', type=float, default=3.0, help='글자 위치 찾기 범위 ±mm (기본 3)')
    ap.add_argument('--out', help='결과 폴더 (기본 ros2_ws/logs/score_<사진 이름>)')
    a = ap.parse_args()
    ws = W.load(HERE.parent / 'config/workspace.json')
    w = ws['workspace']
    pw, ph, m = *w['size_mm'], w['margin_mm']
    pairs = [parse_pt(p) for p in a.pt]
    if a.marks:
        mk = m + W.MARK_INSET_MM            # 12/15~: 표식 꼭짓점이 여백선 안쪽 (write_text mark_strokes와 같음)
        for px, uv in zip(a.marks, [(mk, ph - mk), (pw - mk, ph - mk), (pw - mk, mk), (mk, mk)]):
            pairs.append((tuple(map(float, px.split(','))), uv))
    if not pairs:
        raise SystemExit('기준점이 없음: --marks 또는 --pt')
    gray = np.array(ImageOps.exif_transpose(Image.open(a.photo)).convert('L'))
    M = paper_transform(pairs, (pw, ph), a.ppm, a.affine, a.similar)
    canvas = cv2.warpPerspective(gray, M, (int(pw * a.ppm), int(ph * a.ppm)), flags=cv2.INTER_AREA, borderValue=0)
    ink, th = ink_mask(canvas, a.ppm)
    src = np.float32([p for p, _ in pairs]).reshape(-1, 1, 2)
    got = cv2.perspectiveTransform(src, M).reshape(-1, 2) / a.ppm
    res = [np.hypot(g[0] - u, (ph - g[1]) - v) for g, (_, (u, v)) in zip(got, pairs)]
    out = Path(a.out) if a.out else HERE.parent / 'logs' / f'score_{Path(a.photo).stem}'
    out.mkdir(parents=True, exist_ok=True)
    overlay = cv2.cvtColor(canvas, cv2.COLOR_GRAY2BGR)
    glyphs_default = T.load_glyphs()
    allrows, allst = [], []
    print(f'{Path(a.photo).name}: 기준점 {len(pairs)}개 ({"닮음" if a.similar else "아핀" if a.affine or len(pairs) < 4 else "호모그래피"}), '
          f'기준점 잔차 최대 {max(res):.2f} mm, 먹 판정 문턱 {th:.0f}')
    for lp in a.log:
        meta, _ = C.read_log(lp)
        rows, st = score_row(meta, ws, glyphs_default, ink, a.ppm, a.search, overlay)
        allrows += rows
        allst += st
        g = lambda k: [r[k] for r in rows if r[k] != '']
        print(f"\n{Path(lp).name} '{meta['text']}' {rows[0]['row'] if rows else '?'}줄, 글자 데이터 {rows[0]['glyphs'] if rows else ''}")
        print(' 글자 | 위치 어긋남 dx,dy mm | IoU | 넘친 먹 | 빠진 먹 | 굵기 비(먹/폰트)')
        for r in rows:
            print(f"  {r['char']}  | {r['dx_mm']:+.1f}, {r['dy_mm']:+.1f} | {r['iou']:.3f} | {r['over']:.2f} | {r['miss']:.2f} | {r['width_ratio']}")
        if rows:
            print(f"  평균 | — | {np.mean(g('iou')):.3f} | {np.mean(g('over')):.2f} | {np.mean(g('miss')):.2f} | "
                  f"{np.median(g('width_ratio')):.2f} (중앙)")
    for name, data in (('score.csv', allrows), ('strokes.csv', allst)):
        if data:
            with open(out / name, 'w', newline='', encoding='utf-8') as f:
                wr = csv.DictWriter(f, fieldnames=list(data[0]))
                wr.writeheader()
                wr.writerows(data)
    cv2.imwrite(str(out / 'overlay.png'), overlay)
    (out / 'RUN.json').write_text(json.dumps({'photo': str(a.photo), 'logs': a.log, 'points': a.pt, 'marks': a.marks,
                                              'affine': a.affine, 'similar': a.similar, 'ppm': a.ppm, 'search_mm': a.search,
                                              'residual_max_mm': round(float(max(res)), 3), 'ink_threshold': float(th)},
                                             ensure_ascii=False, indent=1))
    print(f'\n결과: {out}/score.csv, strokes.csv, overlay.png (빨강 = 폰트 윤곽, 위치 맞춘 뒤)')


if __name__ == '__main__':
    main()
