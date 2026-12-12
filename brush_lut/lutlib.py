"""Pure helpers for the brush-pen depth↔width experiment (no ROS; unit-tested in tests/).

Line positions are in paper coordinates (u right, v up from corner A) — converted to the robot base frame with
ros2_ws/tools/workspace_lib.py (work-area calibration). Depth is positive downward (more pressing).
"""
from __future__ import annotations

import numpy as np


# ---------- line layout ----------
def layout(depths, repeats, direction, length, spacing, gap, paper_w, paper_h, margin):
    """Place depths x repeats lines on sheets, row-major (the order the scanner script reads them).

    Returns a list of sheets; each sheet is a list of dicts with paper-relative start/end [mm].
    direction 'h' draws +x lines, 'v' draws -y lines (top to bottom, like a vertical stroke);
    'hr' / 'vr' are the same lines drawn backwards (right to left / bottom to top), to see whether the width
    depends on the drawing direction (the brush tip trails behind the motion). Same positions → same scan order.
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
