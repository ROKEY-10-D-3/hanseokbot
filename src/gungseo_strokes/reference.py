"""Build a rule-fixed tegaki-stroke-order reference from a Tegaki glyphData output.

Rules (docs/EVALUATION.md §0): horizontals left→right, verticals top→bottom,
initial → vowel → final, top-first inside a consonant, ㅇ counter-clockwise from the top.

Fixes applied per glyph, in order:
  F1 drop near-zero-width points (spur/nib placeholders)
  F2 split a stroke where a straight downward run turns back into a leftward horizontal (ㅁ written as
     ㄱ + reversed bottom bar, stem running into a final bar) and reverse the horizontal piece
  F3 reverse a whole open stroke whose start→end direction is outside −30°..170° (drawn upward / right→left)
  F4 stable reorder by jamo region (initial, vowel, final), then by start height inside the initial and the
     final consonant (bucket 0.12 H; not for ㅌ)

build(glyphs) -> (reference glyphs, per-glyph log, glyphData with widths)
"""
import numpy as np

from .checker import resample, ang, check_glyph
from .hangul import decompose, VERT, HORI


def f1(p):
    a = np.asarray(p, float)
    if len(a) < 2:
        return a
    w = np.median(a[:, 2]); keep = a[:, 2] >= 0.2 * w
    return a[keep] if keep.sum() >= 1 else a[:1]


def f2(a):
    """Return list of pieces; split at stem→leftward-horizontal turn, horizontal reversed."""
    if len(a) < 4:
        return [a]
    q = resample(a, 10.0)
    for k in range(10, len(q) - 10):
        dx, dy = q[k + 10] - q[k]
        if abs(dx) > 2.5 * abs(dy) and dx < 0:
            down = any((q[j + 6] - q[j])[1] > 2.5 * abs((q[j + 6] - q[j])[0]) for j in range(max(0, k - 16), k - 5))
            if down:
                # split at the original vertex nearest q[k]
                cut = int(np.argmin(np.linalg.norm(a[:, :2] - q[k], axis=1)))
                if 1 <= cut <= len(a) - 2:
                    head, tail = a[:cut + 1], a[cut:]
                    return [head] + [t for t in f2(tail[::-1].copy())]
    return [a]


def f3(a):
    if len(a) < 2:
        return a
    L = np.linalg.norm(np.diff(a[:, :2], axis=0), axis=1).sum()
    if np.linalg.norm(a[-1, :2] - a[0, :2]) < 0.25 * max(L, 1):
        return a  # closed loop
    v = a[-1, :2] - a[0, :2]
    return a if -30 <= ang(v) <= 170 else a[::-1].copy()


def reorder(c, S):
    ini, vow, fin = decompose(c)
    pts = np.concatenate([s[:, :2] for s in S]); x0, y0 = pts.min(0); x1, y1 = pts.max(0)
    W, H = max(x1 - x0, 1), max(y1 - y0, 1)
    cen = [((s[:, 0].mean() - x0) / W, (s[:, 1].mean() - y0) / H) for s in S]
    sy = [(s[0, 1] - y0) / H for s in S]
    L = [np.linalg.norm(np.diff(s[:, :2], axis=0), axis=1).sum() if len(s) > 1 else 0 for s in S]
    n = len(S); reg = [1] * n  # 0 initial, 1 vowel, 2 final
    if fin:
        for i in range(n):
            if cen[i][1] > 0.62: reg[i] = 2
    top = [i for i in range(n) if reg[i] != 2]
    if vow in VERT:
        cand = [i for i in top if len(S[i]) > 1 and cen[i][0] > 0.45 and L[i] > 0.35 * H
                and abs(S[i][-1, 1] - S[i][0, 1]) > 2 * abs(S[i][-1, 0] - S[i][0, 0])]
        if cand:
            mx = cen[min(cand, key=lambda i: cen[i][0])][0]
            for i in top:
                if cen[i][0] < mx - 0.12 and not (vow in 'ㅓㅔㅕㅖ' and cen[i][0] > mx - 0.3):
                    reg[i] = 0
    elif vow in HORI:
        cand = [i for i in top if len(S[i]) > 1 and L[i] > 0.4 * W
                and abs(S[i][-1, 0] - S[i][0, 0]) > 2 * abs(S[i][-1, 1] - S[i][0, 1])]
        if cand:
            my = cen[max(cand, key=lambda i: L[i])][1]
            for i in top:
                if cen[i][1] < my - 0.15: reg[i] = 0
    else:
        for i in top:
            if cen[i][0] < 0.55 and cen[i][1] < 0.35: reg[i] = 0

    def key(i):
        r = reg[i]
        jm = ini if r == 0 else (fin if r == 2 else '')
        sub = round(sy[i] / 0.12) if r in (0, 2) and jm not in ('ㅌ', '') else 0
        return (r, sub, i)
    return [S[i] for i in sorted(range(n), key=key)]


def build(glyphs):
    out, log, full = {}, {}, {}
    for c, g in glyphs.items():
        S0 = [f1(s['p']) for s in g['s']]
        S1 = [piece for a in S0 for piece in f2(a)]
        S2 = [f3(a) for a in S1]
        # F4 only when the checker reports a jamo-order problem (R3/R4) for this glyph
        tmp = {'s': [{'p': a.tolist()} for a in S2]}
        _, errs, _, _ = check_glyph(c, tmp, len(S2), None)
        S3 = reorder(c, S2) if any(e.startswith(('R3', 'R4')) for e in errs) else S2
        out[c] = [[[round(float(x), 1), round(float(y), 1)] for x, y, *_ in s] for s in S3]
        full[c] = {'w': g['w'], 's': [{'p': [[round(float(v), 2) for v in pt] for pt in s]} for s in S3]}
        log[c] = {'split': len(S1) - len(S0), 'reversed': sum(not np.array_equal(a, b) for a, b in zip(S1, S2)),
                  'reordered': any(not np.array_equal(a, b) for a, b in zip(S2, S3))}
    return out, log, full
