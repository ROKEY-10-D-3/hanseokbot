"""Post-process Tegaki glyphData outside Tegaki (no change to order/direction).

  P1 drop near-zero-width points (w < 0.2 × stroke median): spur/nib placeholders the pen cannot draw
  P2 cut short out-and-back excursions (retrace ≤ max(1.5 w, 60 fu)) at cusps (> 150° turn)
Longer retraces are kept (structural problems, left for the checker to flag).

"""
import numpy as np

from .checker import resample, local_dirs, turn, retrace_len


def arclen(a):
    return np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(a[:, :2], axis=0), axis=1))])


def cut_once(a):
    if len(a) < 4:
        return a, False
    w = float(np.median(a[:, 2]))
    q = resample(a, 10.0)
    d = local_dirs(q)
    big = [turn(x, y) for x, y in zip(d, d[2:])]
    s_orig = arclen(a)
    for k, t in enumerate(big):
        if abs(t) <= 150:
            continue
        kk = k + 2
        r = retrace_len(q, kk, w)
        if r < 15 or r > max(1.5 * w, 60):
            continue
        s_cusp = kk * (s_orig[-1] / max(len(q) - 1, 1))
        lo, hi = s_cusp - r, s_cusp + r
        keep = (s_orig <= lo) | (s_orig > hi)
        keep[0] = keep[-1] = True
        if keep.sum() < len(a):
            return a[keep], True
    return a, False


def process(g, drop=True, cut=True):
    out = []
    for s in g['s']:
        a = np.asarray(s['p'], float)
        if drop and len(a) > 1:
            m = np.median(a[:, 2]); k = a[:, 2] >= 0.2 * m
            if k.sum() >= 1:
                a = a[k]
        for _ in range(20 if cut else 0):
            a, changed = cut_once(a)
            if not changed:
                break
        out.append({**{k: v for k, v in s.items() if k != 'p'}, 'p': [[round(float(v), 2) for v in p] for p in a]})
    return {**g, 's': out}
