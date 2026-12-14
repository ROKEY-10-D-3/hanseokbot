"""Robot-friendly clean-up of glyphData strokes (2026-12-13, outputs/smooth_v1).

Keeps stroke count and overall direction; trims and smooths each stroke.
  S0 pillar → bar split (split_pillar_bar): a vowel pillar (ㅏㅓㅣ…) that carries on leftward into the 받침 ㄱ's top
     bar (각 악 식 …: ㅣ↓ then ← along the ㄱ bar, the ㄱ's ↓ left as its own stroke) is cut at the corner; the bar
     is reversed (→) and joined to the stroke that starts at the corner, so 받침 ㄱ is one →↓ stroke written last.
  S1 head/tail retrace: a stroke that starts inside its head blob, runs out to the tip and comes back over itself
     (가로획 머리 가시 ←→, Tegaki) → start at the tip instead (drop the part before the cusp). Same at the tail.
  S2 width: interior near-zero widths are filled from neighbours, then the width slope is limited
     (|dw/ds| <= slope, mean of lower/upper envelopes), so the pressing depth never jumps.
  S1b interior retrace: at a cusp (> 150° turn) whose return leg runs back over the path (retrace <= max(1.5 w,
     60 fu), as postprocess.cut_once finds it): if the tip is inked (w >= 0.3 × median) keep the outgoing leg up
     to the tip and drop only the return leg, so the stroke turns at the tip (ㄹ bar end) instead of drawing that
     piece twice; a pen-less tip (zero-width corner spur, e.g. ㄱ corner of 가) is dropped with both legs. The robot draws
     zero-width points at its minimum depth, so these spurs are inked on paper.
  S3 centreline (optional, xy_sigma > 0): light smoothing between corners (corners >= corner_deg are kept as they are).
  S4 simplify: Douglas-Peucker on (x, y, w) so the point spacing stays like the input (checker rules look at
     points, and denser points alone changed X3 on ㅋ glyphs).
Coordinates: 1000/em, y down; points [x, y, w].
"""
import numpy as np

from .checker import resample as _rs10, local_dirs, turn, retrace_len


def arclen(a):
    return np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(a[:, :2], axis=0), axis=1))])


def _dedup(a, eps=0.5):
    keep = [0]
    for i in range(1, len(a)):
        if np.hypot(*(a[i, :2] - a[keep[-1], :2])) > eps:
            keep.append(i)
    if keep[-1] != len(a) - 1 and len(a) > 1:
        keep[-1] = len(a) - 1
    return a[keep]


def _dirs(a):
    v = np.diff(a[:, :2], axis=0)
    return v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-9)


def trim_head(a, max_len=150.0, min_turn=150.0, keep_frac=0.6):
    """Cut an out-and-back head: within the first max_len fu find the tip (a point where the path turns back,
    > min_turn) whose return leg runs back over the outgoing one; drop everything before the tip."""
    if len(a) < 4:
        return a, False
    s = arclen(a)
    if s[-1] < 1:
        return a, False
    for i in range(1, len(a) - 1):
        if s[i] > max_len:
            break
        u, v = a[i, :2] - a[i - 1, :2], a[i + 1, :2] - a[i, :2]
        nu, nv = np.linalg.norm(u), np.linalg.norm(v)
        if nu < 1e-6 or nv < 1e-6:
            continue
        t = np.degrees(np.arccos(np.clip(u @ v / (nu * nv), -1, 1)))
        if t < min_turn:
            # tip may be spread over two short segments
            if i + 2 < len(a):
                v2 = a[i + 2, :2] - a[i, :2]; n2 = np.linalg.norm(v2)
                if n2 > 1e-6 and np.degrees(np.arccos(np.clip(u @ v2 / (nu * n2), -1, 1))) >= min_turn:
                    pass
                else:
                    continue
            else:
                continue
        # out leg = a[:i+1]; must be mostly retraced by what follows (within half the width)
        w = max(float(np.median(a[:, 2])), 20.0)
        out = a[:i + 1, :2]
        after = a[i + 1:, :2]
        dmin = np.array([np.min(np.linalg.norm(after - p, axis=1)) for p in out])
        if np.mean(dmin < w / 2) < 0.7:
            continue
        if s[-1] - s[i] < keep_frac * s[-1]:
            continue
        return a[i:].copy(), True
    return a, False


def trim_tail(a, **kw):
    b, ch = trim_head(a[::-1].copy(), **kw)
    return (b[::-1].copy(), ch) if ch else (a, False)


def cut_back(a):
    """One interior retrace cut (see S1b). -> (points, changed)"""
    if len(a) < 4:
        return a, False
    w = float(np.median(a[:, 2]))
    q = _rs10(a, 10.0)
    d = local_dirs(q)
    s_orig = arclen(a)
    for k, (x, y) in enumerate(zip(d, d[2:])):
        if abs(turn(x, y)) <= 150:
            continue
        kk = k + 2
        r = retrace_len(q, kk, w)
        if r < 15 or r > max(1.5 * w, 60):
            continue
        s_cusp = kk * (s_orig[-1] / max(len(q) - 1, 1))
        if np.interp(s_cusp, s_orig, a[:, 2]) >= 0.3 * w:
            keep = (s_orig <= s_cusp + 1e-6) | (s_orig > s_cusp + r)          # inked tip: turn there
        else:
            keep = (s_orig <= s_cusp - r) | (s_orig > s_cusp + r)             # pen-less spur: drop both legs
        keep[0] = keep[-1] = True
        if keep.sum() < len(a):
            return a[keep], True
    return a, False


def split_pillar_bar(S, pre_len=250.0, bar_len=120.0, near=80.0):
    """S0 on a glyph's strokes (list of arrays). -> (strokes, number of splits)."""
    S = [np.asarray(a, float) for a in S]; n = 0
    for i in range(len(S)):
        a = S[i]
        if len(a) < 3:
            continue
        s = arclen(a)
        for k in range(1, len(a) - 1):
            if s[k] < pre_len:
                continue
            pre = a[k, :2] - a[np.searchsorted(s, s[k] - pre_len), :2]
            if pre[1] < 200 or abs(pre[0]) > 0.35 * pre[1]:      # long, nearly vertical run down to k
                continue
            post = a[-1, :2] - a[k, :2]
            if not (post[0] < -bar_len and abs(post[1]) < 0.5 * abs(post[0])):   # then a leftward bar to the end
                continue
            while k + 2 < len(a) and a[k + 1, 1] - a[k, 1] > 0.5 * abs(a[k + 1, 0] - a[k, 0]):
                k += 1                                                   # walk down to the actual corner
            js = [j for j in range(i + 1, len(S)) if np.linalg.norm(S[j][0, :2] - a[k, :2]) < near
                  and S[j][-1, 1] - S[j][0, 1] > 100]                            # the ㄱ's ↓ starts at the corner
            if not js:
                continue
            j = js[0]
            bar = a[k:][::-1]
            S[j] = np.vstack([bar, S[j][1:] if np.linalg.norm(S[j][0, :2] - bar[-1, :2]) < 1 else S[j]])
            S[i] = a[:k + 1]; n += 1
            break
    return S, n


def resample(a, step=10.0):
    s = arclen(a)
    if s[-1] < step:
        return a.copy()
    t = np.linspace(0, s[-1], int(np.ceil(s[-1] / step)) + 1)
    return np.stack([np.interp(t, s, a[:, k]) for k in range(3)], 1)


def corners(a, deg):
    d = _dirs(a)
    out = []
    for i in range(1, len(a) - 1):
        win = 3
        j0, j1 = max(0, i - win), min(len(d) - 1, i + win - 1)
        u = a[i, :2] - a[max(0, i - win), :2]; v = a[min(len(a) - 1, i + win), :2] - a[i, :2]
        nu, nv = np.linalg.norm(u), np.linalg.norm(v)
        if nu and nv and np.degrees(np.arccos(np.clip(u @ v / (nu * nv), -1, 1))) >= deg:
            out.append(i)
    # keep only local maxima clusters: one index per run
    res = []
    for i in out:
        if res and i - res[-1] <= 3:
            continue
        res.append(i)
    return res


def _gauss(x, sigma_pts):
    if sigma_pts <= 0 or len(x) < 3:
        return x.copy()
    r = int(3 * sigma_pts)
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma_pts) ** 2); k /= k.sum()
    pad = np.concatenate([np.full(r, x[0]), x, np.full(r, x[-1])])
    return np.convolve(pad, k, 'valid')


def smooth_xy(a, sigma=15.0, step=10.0, corner_deg=50.0):
    """Gaussian smoothing of x, y between corners (ends and corners fixed)."""
    if len(a) < 5:
        return a
    cs = [0] + corners(a, corner_deg) + [len(a) - 1]
    out = a.copy()
    for i0, i1 in zip(cs, cs[1:]):
        seg = a[i0:i1 + 1]
        if len(seg) < 5:
            continue
        for k in (0, 1):
            sm = _gauss(seg[:, k], sigma / step)
            # pin the ends
            n = len(seg); lam = np.minimum(np.arange(n), np.arange(n)[::-1]) / max(1, min(n // 2, int(2 * sigma / step)))
            lam = np.clip(lam, 0, 1)
            out[i0:i1 + 1, k] = seg[:, k] * (1 - lam) + sm * lam
    return out


def smooth_w(a, slope=0.8, step=10.0, zero_frac=0.2):
    """Fill interior near-zero widths, then limit |dw/ds| <= slope: the mean of the lower envelope (peaks cut to
    the slope) and the upper envelope (dips raised to the slope), so the shape loses as little as it gains."""
    w = a[:, 2].copy()
    med = float(np.median(w)) if len(w) else 0.0
    if med <= 0:
        return a
    bad = w < zero_frac * med
    bad[0] = bad[-1] = False             # ends may be thin (tip)
    if bad.any() and (~bad).sum() >= 2:
        idx = np.arange(len(w))
        w[bad] = np.interp(idx[bad], idx[~bad], w[~bad])
    s = arclen(a); lo, hi = w.copy(), w.copy()
    for i in range(1, len(w)):
        ds = slope * (s[i] - s[i - 1])
        lo[i] = min(lo[i], lo[i - 1] + ds); hi[i] = max(hi[i], hi[i - 1] - ds)
    for i in range(len(w) - 2, -1, -1):
        ds = slope * (s[i + 1] - s[i])
        lo[i] = min(lo[i], lo[i + 1] + ds); hi[i] = max(hi[i], hi[i + 1] - ds)
    b = a.copy(); b[:, 2] = (lo + hi) / 2
    return b


def simplify(a, tol=1.0, wtol=3.0):
    """Douglas-Peucker on x, y with the width as an extra axis scaled to tol/wtol."""
    if len(a) < 3:
        return a
    b = a.copy(); b[:, 2] *= tol / wtol
    keep = np.zeros(len(a), bool); keep[0] = keep[-1] = True
    stack = [(0, len(a) - 1)]
    while stack:
        i, j = stack.pop()
        if j <= i + 1:
            continue
        p, q = b[i], b[j]; v = q - p; n = np.linalg.norm(v)
        r = b[i + 1:j] - p
        dist = np.linalg.norm(r, axis=1) if n < 1e-9 else np.linalg.norm(r - np.outer(r @ v / n ** 2, v), axis=1)
        k = int(np.argmax(dist))
        if dist[k] > tol:
            keep[i + 1 + k] = True; stack += [(i, i + 1 + k), (i + 1 + k, j)]
    return a[keep]


def clean_stroke(p, step=10.0, slope=0.8, cut=True, xy_sigma=0.0):
    a = _dedup(np.asarray(p, float))
    if len(a) < 2:
        return a, {}
    info = {}
    a, h = trim_head(a); a, t = trim_tail(a)
    info['head'] = h; info['tail'] = t; info['cut'] = 0
    for _ in range(20 if cut else 0):
        a, ch = cut_back(a)
        if not ch:
            break
        info['cut'] += 1
    a = resample(a, step)
    if xy_sigma > 0:
        a = smooth_xy(a, sigma=xy_sigma, step=step)
    a = smooth_w(a, slope=slope, step=step)
    return simplify(a), info


def clean_glyph(g, **kw):
    out, n_head, n_tail, n_cut = [], 0, 0, 0
    cleaned = []
    for s in g['s']:
        a, info = clean_stroke(s['p'], **kw)
        n_head += bool(info.get('head')); n_tail += bool(info.get('tail')); n_cut += info.get('cut', 0)
        cleaned.append(a)
    pts, n_split = split_pillar_bar(cleaned)        # S0 on the cleaned strokes (head spurs gone)
    clean_glyph.splits = getattr(clean_glyph, 'splits', 0) + n_split
    for s, a in zip(g['s'], pts):
        out.append({**{k: v for k, v in s.items() if k != 'p'}, 'p': [[round(float(v), 1) for v in p] for p in a]})
    return {**g, 's': out}, n_head, n_tail, n_cut
