"""Pure helpers for the brush-pen depth↔width experiment (no ROS; unit-tested in tests/).

Line positions are in paper coordinates (u right, v up from corner A) — converted to the robot base frame with
ros2_ws/tools/workspace_lib.py (work-area calibration). Depth is positive downward (more pressing).
"""
from __future__ import annotations

import numpy as np


# ---------- line layout ----------
def layout(depths, repeats, direction, length, spacing, gap, paper_w, paper_h, margin, sweep=False, cols_reverse=False):
    """Place depths x repeats lines on sheets, row-major (the order the scanner script reads them).

    Returns a list of sheets; each sheet is a list of dicts with paper-relative start/end [mm].
    direction 'h' draws +x lines, 'v' draws -y lines (top to bottom, like a vertical stroke);
    'hr' / 'vr' are the same lines drawn backwards (right to left / bottom to top), to see whether the width
    depends on the drawing direction (the brush tip trails behind the motion). Same positions → same scan order.

    sweep=True (one sheet, 2026-12-13): row = depth (top → bottom), column = repeat, and the DRAW order goes down one
    column (all depths) before the next, so ink loss / tip wear over time is not mistaken for a depth effect.
    'index' stays the row-major position (scan order); 'order' is the draw order; lines come back in draw order.
    cols_reverse: draw the last column first (repeat numbers follow the draw order: col 3 = repeat 1), to tell a
    position effect (column) from a time effect (repeat).
    """
    if direction not in ('h', 'v', 'hr', 'vr'):
        raise ValueError("direction must be 'h', 'v', 'hr' or 'vr'")
    rev = direction.endswith('r')
    along, across = (paper_w, paper_h) if direction[0] == 'h' else (paper_h, paper_w)
    usable_along, usable_across = along - 2 * margin, across - 2 * margin
    if usable_along < length:
        raise ValueError(f'line length {length} does not fit the paper ({usable_along:.0f} mm usable)')
    per_row = int((usable_along + gap) // (length + gap))
    rows = int(usable_across // spacing) + 1
    per_sheet = per_row * rows
    if sweep:
        if per_row < repeats or rows < len(depths):
            raise ValueError(f'sweep needs {len(depths)} rows × {repeats} per row on one sheet, '
                             f'only {rows} × {per_row} fit: shorten the lines or the spacing')
        lines = []
        for n_rep, r in enumerate(range(repeats - 1, -1, -1) if cols_reverse else range(repeats)):
            for i, d in enumerate(depths):
                a0, c = margin + r * (length + gap), margin + i * spacing
                if direction[0] == 'h':
                    start, end = (a0, paper_h - c), (a0 + length, paper_h - c)
                else:
                    start, end = (c, paper_h - a0), (c, paper_h - a0 - length)
                if rev:
                    start, end = end, start
                lines.append({'sheet': 1, 'index': i * per_row + r + 1, 'order': len(lines) + 1,
                              'row': i + 1, 'col': r + 1, 'depth': float(d), 'repeat': n_rep + 1, 'dir': direction,
                              'start': start, 'end': end})
        return [lines]
    jobs = [(d, r) for d in depths for r in range(repeats)]
    sheets = []
    for s in range(0, len(jobs), per_sheet):
        sheet = []
        for k, (d, r) in enumerate(jobs[s:s + per_sheet]):
            row, col = divmod(k, per_row)
            a0 = margin + col * (length + gap)
            c = margin + row * spacing
            if direction[0] == 'h':   # rows go from high y (top of the sheet) downward
                start, end = (a0, paper_h - c), (a0 + length, paper_h - c)
            else:                     # columns from low x; stroke runs from top (high y) to bottom
                start, end = (c, paper_h - a0), (c, paper_h - a0 - length)
            if rev:
                start, end = end, start
            sheet.append({'sheet': len(sheets) + 1, 'index': k + 1, 'row': row + 1, 'col': col + 1,
                          'depth': float(d), 'repeat': r + 1, 'dir': direction,
                          'start': start, 'end': end})
        sheets.append(sheet)
    return sheets


# ---------- width measurement ----------
def line_widths(mask, px_per_mm, trim=0.2, min_area_px=200):
    """Measure each ink line in a binary mask (True = ink).

    For each connected component: principal axis by PCA, width = 2 * median distance-transform value
    on the skeleton-like ridge in the middle (1 - 2*trim) of the line, so start/end blobs are excluded.
    Returns dicts sorted top-to-bottom then left-to-right (row-major, like layout()).
    """
    from scipy import ndimage as ndi

    lab, n = ndi.label(mask)
    dist = ndi.distance_transform_edt(mask)
    out = []
    for i in range(1, n + 1):
        ys, xs = np.nonzero(lab == i)
        if len(xs) < min_area_px:
            continue
        pts = np.c_[xs, ys].astype(float)
        ctr = pts.mean(0)
        _, _, vt = np.linalg.svd(pts - ctr, full_matrices=False)
        axis = vt[0]
        t = (pts - ctr) @ axis
        lo, hi = np.quantile(t, [trim, 1 - trim])
        mid = (t >= lo) & (t <= hi)
        # ridge: per position along the axis, the pixel farthest from the edge
        bins = np.round(t[mid]).astype(int)
        d = dist[ys[mid], xs[mid]]
        ridge = {}
        for b, v in zip(bins, d):
            if v > ridge.get(b, 0):
                ridge[b] = v
        r = np.array(list(ridge.values()))
        w = 2 * r - 1  # EDT counts the centre pixel; subtract to get edge-to-edge width
        out.append({'cx_px': float(ctr[0]), 'cy_px': float(ctr[1]),
                    'length_mm': float((t.max() - t.min()) / px_per_mm),
                    'width_mm': float(np.median(w) / px_per_mm),
                    'width_std_mm': float(np.std(w) / px_per_mm),
                    'angle_deg': float(np.degrees(np.arctan2(axis[1], axis[0])) % 180)})
    return out


def grid_widths(mask, n_rows, n_cols, spacing_mm, trim=0.2, min_area_px=20):
    """One-sheet sweep (rows = depths top→bottom, cols = repeats), lines horizontal in the image, paper top up.

    Ink is assigned to grid cells, so a faint line broken into dots is still one cell (coverage < 1).
    Scale comes from the row pitch (spacing_mm apart on paper), fitted per column with a quadratic, so a photo
    taken slightly off-axis is corrected locally; no ruler needed. The bottom row (deepest, always inked) anchors
    the row numbering. Returns row-major dicts: row, col, width_mm, width_std_mm, coverage, px_per_mm, cx_px, cy_px.
    """
    from scipy import ndimage as ndi

    lab, _ = ndi.label(mask)
    comps = []
    for i, sl in enumerate(ndi.find_objects(lab), 1):
        h, w = sl[0].stop - sl[0].start, sl[1].stop - sl[1].start
        if h * w < min_area_px:
            continue
        ys, xs = np.nonzero(lab[sl] == i)
        comps.append({'id': i, 'sl': sl, 'h': h, 'w': w,
                      'cx': xs.mean() + sl[1].start, 'cy': ys.mean() + sl[0].start})
    elong = sorted((c for c in comps if c['w'] >= 4 * c['h']), key=lambda c: -c['w'])
    if len(elong) < n_cols * 3:
        raise ValueError(f'only {len(elong)} line-like blobs found: check the threshold / rotation')
    L = float(np.median([c['w'] for c in elong[:n_rows * n_cols // 2]]))          # typical full line length
    long_ = [c for c in elong if 0.75 * L <= c['w'] <= 1.25 * L and c['h'] < 0.3 * L]
    long_.sort(key=lambda c: c['cx'])                          # columns: split where centres jump > 0.2 L,
    groups, cur = [], [long_[0]]                               # keep the n_cols biggest (stray blobs drop out)
    for c in long_[1:]:
        if c['cx'] - cur[-1]['cx'] > 0.2 * L:
            groups.append(cur)
            cur = []
        cur.append(c)
    groups.append(cur)
    groups = sorted(sorted(groups, key=len)[::-1][:n_cols], key=lambda g: g[0]['cx'])
    if len(groups) < n_cols:
        raise ValueError(f'found {len(groups)} columns, expected {n_cols}')
    cols = []
    for k in range(n_cols):
        g = groups[k]
        if len(g) < 3:
            raise ValueError(f'column {k + 1}: only {len(g)} full-length lines')
        cy = np.sort([c['cy'] for c in g])
        pitch = float(np.median(np.diff(cy)))
        rows = n_rows - np.round((cy[-1] - cy) / pitch).astype(int)           # bottom line = last row
        keep = rows >= 1
        if keep.sum() < 3:
            raise ValueError(f'column {k + 1}: rows not resolved')
        fit = np.polyfit(rows[keep], cy[keep], 2 if keep.sum() >= 5 else 1)
        x0 = float(np.median([c['sl'][1].start for c in g]))
        x1 = float(np.median([c['sl'][1].stop for c in g]))
        cols.append({'fit': fit, 'x0': x0, 'x1': x1, 'pitch': pitch})
    out = []
    for r in range(1, n_rows + 1):
        for k, C in enumerate(cols):
            yc = float(np.polyval(C['fit'], r))
            p = abs(float(np.polyval(np.polyder(C['fit']), r)))
            ppm = p / spacing_mm
            span = C['x1'] - C['x0']
            a, b = int(C['x0'] + trim * span), int(C['x1'] - trim * span)
            ids = [c['id'] for c in comps
                   if abs(c['cy'] - yc) < p / 2 and c['h'] < p and C['x0'] - 0.1 * span <= c['cx'] <= C['x1'] + 0.1 * span]
            y_lo, y_hi = max(int(yc - p / 2), 0), min(int(yc + p / 2) + 1, mask.shape[0])
            win = np.isin(lab[y_lo:y_hi, a:b], ids) if ids else np.zeros((y_hi - y_lo, b - a), bool)
            cnt = win.sum(axis=0)                     # ink pixels across the line at each x (sub-pixel once averaged)
            d = cnt
            samples = cnt[cnt > 0].astype(float)
            out.append({'row': r, 'col': k + 1, 'cx_px': (a + b) / 2, 'cy_px': yc, 'px_per_mm': ppm,
                        'coverage': float((d > 0).mean()), 'n_pieces': len(ids),
                        'width_mm': float(np.mean(samples) / ppm) if len(samples) else 0.0,
                        'width_std_mm': float(np.std(samples) / ppm) if len(samples) else 0.0,
                        'length_mm': span / ppm})
    return out


def row_major(items, row_tol_px):
    """Sort measured lines into rows (by y within row_tol_px), then by x."""
    items = sorted(items, key=lambda m: m['cy_px'])
    rows, cur = [], []
    for m in items:
        if cur and abs(m['cy_px'] - cur[-1]['cy_px']) > row_tol_px:
            rows.append(cur)
            cur = []
        cur.append(m)
    if cur:
        rows.append(cur)
    return [m for row in rows for m in sorted(row, key=lambda m: m['cx_px'])]


# ---------- LUT ----------
def make_lut(rows):
    """rows: [{'depth', 'dir', 'width_mm'}...] -> {dir: [(depth, mean, std, n)]} sorted by depth."""
    lut = {}
    for d in sorted({r['dir'] for r in rows}):
        sub = [r for r in rows if r['dir'] == d]
        lut[d] = []
        for depth in sorted({r['depth'] for r in sub}):
            w = np.array([r['width_mm'] for r in sub if r['depth'] == depth])
            lut[d].append((depth, float(w.mean()), float(w.std()), int(len(w))))
    return lut


def depth_for_width(lut_dir, width):
    """Inverse lookup by linear interpolation on the monotone part (clamped to the measured range)."""
    depths = np.array([p[0] for p in lut_dir])
    widths = np.maximum.accumulate(np.array([p[1] for p in lut_dir]))  # force monotone non-decreasing
    return float(np.interp(width, widths, depths))
