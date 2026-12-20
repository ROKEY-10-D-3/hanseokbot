"""Fit black-on-white artwork to the calibrated sheet. Offline unless --draw is specified."""
import argparse
import hashlib
import json
import os
import sys
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

import fidelity
from compare_ink import hmi, render_canvas
from vectorize import RobotModel, Stroke, stats


def fit(points, paper, margin, allowance):
    """Return an upright or clockwise transform, keeping uniform scale and all ink."""
    span = np.ptp(points, axis=0)
    available = np.asarray(paper) - 2 * (margin + allowance)
    if np.any(available <= 0) or not span.any():
        raise ValueError("그릴 수 있는 영역이 없습니다")
    options = [np.min(available / np.maximum(s, 1e-9)) for s in (span, span[::-1])]
    turn = options[1] > options[0]
    center = (points.min(0) + points.max(0)) / 2
    scale = max(options)

    def transform(p):
        q = (p - center) * scale
        if turn:
            q = q[:, ::-1] * [-1, 1]
        return q + np.asarray(paper) / 2

    return transform, scale, turn


def clearances(points, paper):
    """Nearest ink edge to each paper edge, in left/top/right/bottom order."""
    xy, radii = points[:, :2], points[:, 2:] / 2
    return np.r_[(xy - radii).min(0), paper - (xy + radii).max(0)]


def plan(image, writer, features=()):
    import time_model
    ws = writer.ws['workspace']
    paper = np.array(ws['size_mm'], float)
    margin = float(ws['margin_mm'])
    if not writer.lut_rows:
        raise ValueError("붓펜 측정표가 필요합니다")
    low, high = writer.WT.lut_press(writer.lut_rows, writer.offset, min(writer.LINE_DEPTH, writer.dmax),
                                    writer.dmax, mm_per_unit=1.).range
    widths = max(low, hmi._draw_opts()[0]), min(high, hmi.MAX_W_MM)
    if widths[0] > widths[1]:
        raise ValueError("최소 폭과 붓펜 측정표를 확인하세요")
    mask = fidelity.mask_from_art(image, size=min(2400, max(2100, max(image.shape[:2]))))
    x, y, w, h = cv2.boundingRect(mask)
    # Keep room for the brush radius and the approach/exit extensions in stroke_path.
    lead = max(writer.LEAD, writer.WT.MIN_SEG_MM)
    _, mm, _ = fit(np.array([[x, y], [x+w, y+h]]), paper, margin, lead + widths[0]/2)
    for _ in range(3):
        strokes = fidelity.nearest(fidelity.trace(mask, mm, widths))
        fidelity.compensate_start(mask, strokes, mm)
        if features:
            ratio = max(mask.shape) / max(image.shape[:2])
            strokes.extend((p * ratio, np.clip(v * ratio, widths[0]/mm, widths[1]/mm), kind)
                           for p, v, kind in features)
            strokes = fidelity.nearest(strokes)
        points = np.vstack([p for p, _, _ in strokes])
        radius = max(v.max() for _, v, _ in strokes) * mm / 2
        transform, scale, turn = fit(points, paper, margin, lead + radius + .02)
        if abs(scale/mm - 1) < .001:
            break
        mm = scale
    paths = [Stroke(transform(p), np.clip(v * scale, *widths), tag) for p, v, tag in strokes]
    # Fit a second time with actual approach, exit and interpolated ink extents.
    # The first conservative fit is retained if a changed sampling grid overshoots.
    valid = None
    for _ in range(4):
        lines = [np.round(np.column_stack([st.pts, st.width]), 2).tolist() for st in paths]
        job = dict(version=1, paper=dict(w=paper[0], h=paper[1], margin=margin),
                   portrait=dict(strokes=lines), name=dict(text='', dir='vertical', cells=[]),
                   total=len(lines), stats=stats(paths, RobotModel(mm_per_px=1, draw_mm_s=writer.PORTRAIT_SPEED)))
        requested = clearances(np.vstack(lines), paper)
        if min(requested) < margin:
            break
        groups = writer.portrait_preview(job)
        if len(groups) != len(lines):
            raise ValueError('예상도 획 수 불일치')
        planned = np.vstack([line for group in groups for line in group])
        gaps = clearances(planned, paper)
        moves = [move for _, group in writer.plan_portrait(job).chars for move in group]
        ends = np.array([writer.W.base_to_paper(writer.ws, *pt[:2])
                         for move in moves for pt in (move[0], move[2])])
        ends[:, 1] = paper[1] - ends[:, 1]
        air = clearances(np.column_stack([ends, np.zeros(len(ends))]), paper)
        bounds = np.minimum(np.minimum(gaps, requested), air)
        if min(bounds) >= margin:
            valid = job, groups, gaps, moves, bounds
        span = paper - bounds[:2] - bounds[2:]
        factor = min((paper - 2 * (margin + .1)) / span)
        if abs(factor - 1) < .0002:
            break
        center = (paper + bounds[:2] - bounds[2:]) / 2
        for st in paths:
            st.pts = (st.pts - center) * factor + paper / 2
    if valid is None:
        raise ValueError("여백을 벗어나는 경로가 있습니다")
    job, groups, gaps, moves, bounds = valid
    job['stats']['est_time_s'] = round(time_model.portrait_seconds(moves, writer), 1)
    report = dict(pen=writer.W.pen_type(writer.ws), minimum_clearance_mm=round(float(min(bounds)), 3),
                  clockwise_deg=90 if turn else 0, paper_mm=paper.tolist(), margin_mm=margin,
                  ink_mm=np.round(paper - gaps[:2] - gaps[2:], 2).tolist(),
                  margins_ltrb_mm=np.round(gaps, 2).tolist(), widths_mm=widths,
                  line_depth_mm=writer.LINE_DEPTH, stats=job['stats'])
    return job, groups, report


def resolve_image(path):
    """Prefer an exact path. Never guess between multiple files for a drawing."""
    path = path.expanduser()
    if path.is_file():
        return path
    if not path.suffix and path.parent.is_dir() and not path.exists():
        extensions = {'.png', '.jpg', '.jpeg', '.webp', '.bmp', '.tif', '.tiff'}
        matches = sorted(p for p in path.parent.iterdir()
                         if p.stem == path.name and p.suffix.lower() in extensions and p.is_file())
        if len(matches) == 1:
            return matches[0]
        if matches:
            raise ValueError('같은 이름의 이미지가 여러 개입니다. 확장자까지 입력하세요. ' +
                             ', '.join(p.name for p in matches))
    raise ValueError(f'이미지 파일을 찾을 수 없습니다. 경로를 확인하세요. {path}')


def save_preview(source, upright):
    """Keep a readable copy beside the input without overwriting earlier drawings."""
    data = upright.read_bytes()
    number = 1
    while True:
        suffix = '' if number == 1 else f'_{number}'
        target = source.with_name(f'{source.stem}_예상{suffix}.png')
        try:
            with target.open('xb') as output:
                output.write(data)
            return target
        except FileExistsError:
            number += 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('image', type=Path)
    parser.add_argument('--photo', action='store_true', help='인물 사진에서 여러 얼굴을 함께 선화로 변환')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--draw', action='store_true', help='변환 후 현재 쥔 붓펜으로 즉시 그리기 (로봇 움직임)')
    mode.add_argument('--compare-pen', action='store_true', help='다른 붓펜도 예상도만 비교')
    parser.add_argument('--out', type=Path, default=Path(__file__).parent / 'captures' /
                        datetime.now().strftime('paper_%Y%m%d_%H%M%S'))
    args = parser.parse_args()
    try:
        source = resolve_image(args.image)
        data = source.read_bytes()
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(f'입력 파일: {source}')
    img = hmi._decode(cv2, np, data)
    if img is None:
        parser.error('이미지 파일을 읽을 수 없습니다')
    features = []
    if args.photo:
        import group_photo
        img, art, features, count = group_photo.convert(img)
    writer = hmi._robot_writer()
    job, groups, report = plan(img, writer, features)
    report['sha256'] = hashlib.sha256(data).hexdigest()
    w, h = report['paper_mm']
    page = 255 - render_canvas(groups, (round(h*12), round(w*12)), 12)
    upright = np.rot90(page) if report['clockwise_deg'] else page
    args.out.mkdir(mode=0o700, parents=True, exist_ok=False)
    if args.photo:
        report['faces'] = count
        if not cv2.imwrite(str(args.out / 'lineart.png'), art):
            raise OSError('lineart')
    for name, canvas in [('paper', page), ('upright', upright)]:
        if not cv2.imwrite(str(args.out / (name + '.png')), canvas):
            raise OSError(name)
    if args.compare_pen:
        import robot_io
        cfg, ws = robot_io.load_setup()
        other = 'thin' if report['pen'] == 'thick' else 'thick'
        profile = ws.get('pens', {}).get(other, {})
        if not profile.get('pen_zero') or not profile.get('tilt'):
            raise ValueError("비교할 붓펜의 0점·길이 기록이 없습니다")
        writer.W.use_pen(ws, other)  # only this in-memory copy
        alt = robot_io.Writer(cfg, ws, glyphs=writer.glyphs, opts=writer.opts)
        alt.advance_pad = False
        _, other_groups, report['comparison'] = plan(img, alt, features)
        other_page = 255 - render_canvas(other_groups, page.shape, 12)
        if not cv2.imwrite(str(args.out / (other + '_preview.png')), other_page):
            raise OSError(other)
    (args.out / 'job.json').write_text(json.dumps(job))
    (args.out / 'report.json').write_text(json.dumps(report, indent=2))
    try:
        preview = save_preview(source, args.out / 'upright.png')
        print(f'예상 이미지: {preview}')
    except OSError as exc:
        print(f'원본 폴더에 복사하지 못했습니다 ({exc}). 예상 이미지는 {args.out / "upright.png"}에 있습니다.', file=sys.stderr)
    print(args.out.resolve())
    print(report, flush=True)
    if args.draw:
        script = hmi.ROOT / 'ros2_ws' / 'tools' / 'draw_portrait.py'
        os.execv(sys.executable, [sys.executable, str(script), str((args.out / 'job.json').resolve())])


if __name__ == '__main__':
    main()
