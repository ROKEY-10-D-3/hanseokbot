"""Put back ink that the stroke rebuild dropped, without undoing its stroke order.

For every point of the original Tegaki strokes, check whether the rebuilt strokes
already paint it (its disk lies inside the rebuilt round-pen sweep, with a small
tolerance). Runs of uncovered points become "fill" pieces:
  * a piece that touches an end of a rebuilt stroke is appended/prepended to it
    (so the pen keeps going instead of lifting);
  * any other piece is inserted as its own short stroke right after the rebuilt
    stroke it is closest to.
Usage: recover_ink.py original_glyphData.json rebuilt_glyphData.json out.json
"""
import json
import math
import sys

import numpy as np

ORIG, REB, OUT = sys.argv[1:4]
MIN_AREA = float(sys.argv[4]) if len(sys.argv) > 4 else 0.0
orig = json.load(open(ORIG, encoding="utf-8"))
reb = json.load(open(REB, encoding="utf-8"))
TOL = 4.0  # fu


def densify(stroke, step=4.0):
    out = []
    for a, b in zip(stroke, stroke[1:]):
        n = max(1, int(math.dist(a[:2], b[:2]) / step))
        for t in range(n):
            u = t / n
            out.append([a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u, a[2] + (b[2] - a[2]) * u])
    out.append(list(stroke[-1][:3]))
    return np.array(out, float)


def recover(ch):
    rs = [[list(q[:3]) for q in s["p"]] for s in reb[ch]["s"]]
    dense = np.vstack([densify(s) for s in rs if len(s) >= 2] or [np.zeros((1, 3))])
    owner = np.concatenate([[i] * len(densify(s)) for i, s in enumerate(rs) if len(s) >= 2])

    def covered(q):
        d = np.hypot(dense[:, 0] - q[0], dense[:, 1] - q[1])
        return np.min(d + q[2] / 2 - dense[:, 2] / 2) <= TOL

    pieces = []
    for s in orig[ch]["s"]:
        pts = [list(q[:3]) for q in s["p"]]
        cov = [covered(q) for q in pts]
        i = 0
        while i < len(pts):
            if cov[i]:
                i += 1
                continue
            j = i
            while j < len(pts) and not cov[j]:
                j += 1
            run = pts[max(0, i - 1):min(len(pts), j + 1)]  # include covered neighbours for continuity
            area = sum(math.dist(a[:2], b[:2]) * 0.5 * (a[2] + b[2]) for a, b in zip(run, run[1:]))
            if len(run) >= 2 and area >= MIN_AREA:
                pieces.append(run)
            i = j
    if not pieces:
        return rs, 0

    inserts = {}
    for p in pieces:
        attached = False
        for k, s in enumerate(rs):
            for end_is_tail in (True, False):
                e = s[-1] if end_is_tail else s[0]
                for rev in (False, True):
                    q = p[::-1] if rev else p
                    if math.dist(e[:2], q[0][:2]) <= max(6.0, 0.5 * max(e[2], q[0][2])):
                        if end_is_tail:
                            rs[k] = s + q[1:]
                        else:
                            rs[k] = q[::-1][:-1] + s
                        attached = True
                        break
                if attached:
                    break
            if attached:
                break
        if attached:
            continue
        mid = np.mean(np.array(p)[:, :2], axis=0)
        d = np.hypot(dense[:, 0] - mid[0], dense[:, 1] - mid[1])
        k = int(owner[int(np.argmin(d))])
        # orient a standalone piece like the rebuild does: left->right / top->bottom
        dx, dy = p[-1][0] - p[0][0], p[-1][1] - p[0][1]
        if (abs(dx) > 2 * abs(dy) and dx < 0) or (abs(dx) <= 2 * abs(dy) and dy < 0):
            p = p[::-1]
        inserts.setdefault(k, []).append(p)
    out = []
    for k, s in enumerate(rs):
        out.append(s)
        out.extend(inserts.get(k, []))
    return out, len(pieces)


L = lambda p: sum(math.dist(p[i][:2], p[i + 1][:2]) for i in range(len(p) - 1))
total = 0
for ch in reb:
    if not (len(ch) == 1 and 0 <= ord(ch) - 0xAC00 < 11172):
        continue
    strokes, n = recover(ch)
    total += n
    t, new = 0.0, []
    for s in strokes:
        a = round(L(s) / 3000, 3)
        new.append({"p": [[round(v, 2) for v in q[:3]] for q in s], "d": round(t, 3), "a": a})
        t += a + 0.15
    reb[ch]["s"] = new
    reb[ch]["t"] = round(t - 0.15, 3)
json.dump(reb, open(OUT, "w", encoding="utf-8"), ensure_ascii=False)
print("recovered pieces:", total)
