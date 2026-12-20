"""Opt-in paths for finished line drawings and single-person portraits.

All geometry here is in image pixels. mm is the physical size of one pixel.
"""
import cv2
import numpy as np
from scipy.ndimage import gaussian_filter1d

from vectorize import join_paths, skeletonize, trace_skeleton


def mask_from_art(image, size=1440):
    """Keep the whole canvas. Threshold the ink itself, including solid black areas."""
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    k = size / max(gray.shape)
    if min(gray.shape) * k < 3:
        raise ValueError("empty canvas")
    g = cv2.resize(gray, None, fx=k, fy=k, interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_LINEAR)
    threshold, _ = cv2.threshold(g, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
    mask = (g <= np.clip(threshold, 125, 210)).astype(np.uint8)
    if mask.sum() < 10 or mask.mean() > .45:
        raise ValueError("expected dark lines on light paper")
    return mask


def _path(points, widths, mm):
    """Smooth pixel staircases, sample widths as well as turns."""
    loop = np.array_equal(points[0], points[-1])
    mode = 'wrap' if loop else 'nearest'
    p = gaussian_filter1d(points.astype(float), .075 / mm, axis=0, mode=mode)
    if loop:
        p[-1] = p[0]
    else:
        p[[0, -1]] = points[[0, -1]]
    v = gaussian_filter1d(widths, .15 / mm, mode=mode)
    idx = np.r_[np.arange(0, len(p)-1, max(1, round(.22 / mm))), len(p)-1]
    return p[idx], v[idx], 'line'


def trace(mask, mm, widths):
    """Inset contours fill wide ink. The remaining narrow bands use a single centerline."""
    lo, hi = np.asarray(widths) / mm
    n, labels, stats, _ = cv2.connectedComponentsWithStats(mask)
    keep = stats[:, 4] >= max(3, .035 / mm**2)
    keep[0] = False
    if keep.sum() > 850:
        raise ValueError("too many fragments")
    rest = np.pad(keep[labels].astype(np.uint8), 2)
    out = []
    # Peel only wide regions. Trace the boundary of an eroded region so the
    # outside of the brush, rather than its center, lands on the ink edge.
    for _ in range(64):
        dist = cv2.distanceTransform(rest, cv2.DIST_L2, 5)
        if dist.max() <= hi * .62:
            break
        core = (dist > hi / 2).astype(np.uint8)
        count, lab = cv2.connectedComponents(core)
        wide = np.zeros(count, bool)
        wide[lab[dist > hi * .62]] = True
        rings = cv2.findContours(wide[lab].astype(np.uint8), cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)[0]
        changed = False
        painted = np.zeros_like(rest)
        for ring in rings:
            if cv2.arcLength(ring, True) * mm < 4.3:
                continue
            p = np.vstack((ring[:, 0], ring[0, 0]))
            out.append(_path(p - 2, np.full(len(p), hi), mm))
            cv2.polylines(painted, [ring], True, 1, max(1, int(.76 * hi)))
            changed = True
        if not changed:
            break
        # Overlap successive inner passes, but do not leave an extra ring on the outside.
        border = cv2.dilate(painted, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2*round(.15*hi)+1,)*2))
        rest[(painted != 0) | ((border != 0) & (dist <= hi/2))] = 0
    dist = cv2.distanceTransform(rest, cv2.DIST_L2, 5)
    skel = skeletonize(rest)
    if np.count_nonzero(skel) > 90000:
        raise ValueError("too dense for one sheet")
    paths = trace_skeleton(skel)
    if len(paths) > 6000:
        raise ValueError("too many intersections")
    # Join only at shared junctions. Never bridge white gaps between strokes.
    n, lab, stats, _ = cv2.connectedComponentsWithStats(rest)
    drawn = np.zeros(n, bool)
    for p in join_paths(paths, gap_px=0, max_turn_deg=70):
        if np.linalg.norm(np.diff(p, axis=0), axis=1).sum() * mm < 1.05:
            continue
        x, y = p.astype(int).T
        drawn[lab[y[0], x[0]]] = True
        v = np.clip(2 * dist[y, x] - .8, lo, hi)
        out.append(_path(p - 2, v, mm))
    # Isolated specks/round pupils collapse to a point when thinned.
    for i in np.flatnonzero(~drawn & (stats[:, 4] * mm**2 >= .08)):
        if not i:
            continue
        x, y, w, h, _ = stats[i]
        region = np.s_[y:y+h, x:x+w]
        d = dist[region] * (lab[region] == i)
        j, k = np.unravel_index(d.argmax(), d.shape)
        if max(w, h) * mm > 3 and d[j, k] < .3 * lo:
            continue
        center = [x + k - 2, y + j - 2]
        out.append((np.array([center, center], float), np.full(2, np.clip(2*d[j,k] - .8, lo, hi)), 'line'))
    if not out or len(out) > 850:
        raise ValueError("empty or too complex")
    return out


def compensate_start(mask, strokes, mm):
    """Recover a tapered start only where the original ink extends beyond the skeleton."""
    for p, v, _ in strokes:
        if np.linalg.norm(p[-1] - p[0]) < 1/mm:
            continue
        tangent = p[0] - p[min(3, len(p)-1)]
        tangent /= max(np.linalg.norm(tangent), 1e-6)
        start = p[0].copy()
        for d in range(1, round(min(.48 / mm, .55 * v[0])) + 1):
            q = start + d * tangent
            x, y = np.rint(q).astype(int)
            if not (0 <= x < mask.shape[1] and 0 <= y < mask.shape[0] and mask[y, x]):
                break
            p[0] = q


def lineart(image, side, widths):
    mask = mask_from_art(image)
    mm = side / max(mask.shape)
    strokes = nearest(trace(mask, mm, widths))
    compensate_start(mask, strokes, mm)
    return mask, strokes, mm


def nearest(strokes):
    """Order without adding connecting strokes across white space."""
    ends = np.array([[p[0], p[-1]] for p, _, _ in strokes], dtype=float)
    cur = np.zeros(2)
    ordered = []
    for _ in strokes:
        i, reverse = divmod(int(np.argmin(np.sum((ends - cur)**2, axis=2))), 2)
        p, v, tag = strokes[i]
        if reverse:
            p, v = p[::-1], v[::-1]
        ordered.append((p, v, tag))
        cur = p[-1]
        ends[i] = np.inf
    return ordered


def _follow(gray, points, radius):
    """Subpixel dark-line alignment normal to a measured landmark chain."""
    t = np.r_[0., np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1))]
    a = np.linspace(0, t[-1], 48)
    q = np.column_stack([np.interp(a, t, col) for col in points.T])
    q = gaussian_filter1d(q, 1.6, axis=0, mode='nearest')
    normal = np.gradient(q, axis=0)[:, ::-1] * [-1, 1]
    normal /= np.maximum(1e-6, np.linalg.norm(normal, axis=1, keepdims=True))
    d = np.linspace(-1, 1, 17)
    sample = q[:, None] + normal[:, None] * radius * d[None, :, None]
    tone = cv2.remap(gray, sample.astype(np.float32), None, cv2.INTER_LINEAR,
                     borderMode=cv2.BORDER_REPLICATE)
    offset = d[np.argmin(tone + 22 * d**2, axis=1)]
    return q + normal * (radius * gaussian_filter1d(offset, 3))[:, None]


def refine(crop, strokes, lm, mm, widths, ink, *, include_lids=False):
    """Replace fragmented feature strokes with photo-aligned curves, keeping iris highlights."""
    eyes = ink.eyes(crop, lm, mm)
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    gray = cv2.GaussianBlur(gray, (0, 0), .12 / mm)
    erase = np.zeros(gray.shape, np.uint8)
    add = []
    lo, hi = widths

    def replace(points, pad):
        hull = cv2.convexHull(np.rint(points).astype(np.int32))
        cv2.fillConvexPoly(erase, hull, 1)
        cv2.polylines(erase, [hull], True, 1, round(2 * pad / mm))

    def line(points, width, radius=.4, span=(0, 48)):
        p = _follow(gray, points, radius / mm)[slice(*span)]
        if np.linalg.norm(p[-1] - p[0]) * mm < 1.1:
            return
        v = np.interp(np.linspace(0, 1, len(p)), [0, .45, 1], [lo, width, lo])
        add.append((p, np.clip(v, lo, hi) / mm, 'line'))

    for ids, brow in zip(ink.N.EYES, ([70, 63, 105, 66, 107, 55, 65, 52, 53, 46],
                                      [300, 293, 334, 296, 336, 285, 295, 282, 283, 276])):
        e = lm[ids]
        shut = ink.N.shut(e)
        iris = [item for item in eyes if np.linalg.norm(item[1] - e.mean(0)) < np.linalg.norm(e[0] - e[8]) / 2]
        if shut or iris or include_lids:
            replace(e, 1.35)
            line(e[:9], 1.05)
            if not shut:
                line(e[[0, 15, 14, 13, 12, 11, 10, 9, 8]], lo, .18, (0, 36))
                for mask, center, _, light in iris:
                    add.extend((p, w, 'line') for p, w in ink.fill(mask, center, light, mm))
        b = lm[brow]
        replace(b, .7)
        line((b[:5] + b[5:][::-1]) / 2, 1.32, .7)

    # Leave a white break under the nose. A continuous shadow often turns
    # into a heavy zigzag when widened to the measured minimum pen width.
    nose = lm[[48, 64, 98, 97, 2, 326, 327, 294, 278]]
    replace(nose, .9)
    for ids in ([64, 98, 99], [294, 327, 328]):
        line(lm[ids], .88, .72)

    upper = lm[[61, 185, 40, 39, 37, 0, 267, 269, 270, 409, 291]]
    lower = lm[[61, 146, 91, 181, 84, 17, 314, 405, 321, 375, 291]]
    top = lm[[78, 191, 80, 81, 82, 13, 312, 311, 310, 415, 308]]
    bottom = lm[[78, 95, 88, 178, 87, 14, 317, 402, 318, 324, 308]]
    replace(np.vstack([upper, lower]), .75)
    line(np.vstack([upper[0], top, upper[-1]]), .98)
    if np.linalg.norm(top[5] - bottom[5]) * mm > 1.8 * lo:
        line(bottom, lo, .22, (4, 44))
    if np.linalg.norm(lower[5] - bottom[5]) * mm > 1.4 * lo:
        line(lower, lo, .2, (9, 39))
    if np.linalg.norm(upper[5] - top[5]) * mm > 2.2 * lo:
        line(upper, lo, .18, (7, 41))

    # Split at the mask boundary so nearby glasses, cheek and hair strokes survive.
    kept = []
    for p, v, tag in strokes:
        v = np.broadcast_to(v, len(p))
        x, y = np.rint(p).astype(int).T
        inside = erase[y.clip(0, gray.shape[0]-1), x.clip(0, gray.shape[1]-1)]
        for part in np.split(np.arange(len(p)), np.flatnonzero(np.diff(inside)) + 1):
            if inside[part[0]] or len(part) < 2:
                continue
            minimum = 2.2 if inside.any() else 1.05
            if np.linalg.norm(np.diff(p[part], axis=0), axis=1).sum() * mm >= minimum:
                kept.append((p[part], v[part], tag))
    return kept + add


def detail(image, side, widths, ink):
    crop, _, strokes, _, mm = ink.convert(image, side, widths, scope='face', join_mm=.65)
    try:
        lm = ink.X.locate(crop)
        if lm is None:
            raise ValueError("no face")
        result = refine(crop, strokes, lm, mm, widths, ink)
    finally:
        ink.M.clear()
    return crop, result, mm
