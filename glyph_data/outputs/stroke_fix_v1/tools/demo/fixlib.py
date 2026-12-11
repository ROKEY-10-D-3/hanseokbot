"""Helpers to hand-fix glyph strokes and score them with the team checker."""
import json
import math
import sys

import numpy as np

sys.path.insert(0, "/home/claude/demo")
from eval_demo import iou, score  # noqa: E402


def clean_nubs(p, max_back=1.6):
    """Remove short back-and-forth wiggles: drop a point where the path reverses
    (turn > 120 deg) and the reversing leg is shorter than max_back * width."""
    p = [list(q) for q in p]
    changed = True
    while changed and len(p) > 2:
        changed = False
        for k in range(1, len(p) - 1):
            a = np.subtract(p[k][:2], p[k - 1][:2])
            b = np.subtract(p[k + 1][:2], p[k][:2])
            na, nb = np.linalg.norm(a), np.linalg.norm(b)
            if na < 1e-6 or nb < 1e-6:
                del p[k]
                changed = True
                break
            cos = float(a @ b / (na * nb))
            w = max(p[k][2], 20)
            if cos < math.cos(math.radians(120)) and min(na, nb) < max_back * w:
                # drop the shorter leg's end point
                idx = k if (na <= nb or k + 1 == len(p) - 1) else k + 1
                gone = p[idx]
                keep = p[idx - 1]
                # keep the ink: widen the neighbour so its disk still covers the removed one
                need = 2 * (math.dist(keep[:2], gone[:2]) + gone[2] / 2)
                cap = 1.5 * max(q[2] for q in p)
                keep[2] = max(keep[2], min(need, cap))
                del p[idx]
                changed = True
                break
    return p


def stroke(points):
    return {"p": [[round(v, 2) for v in q[:3]] for q in points], "d": 0, "a": 0}


def retime(g):
    t = 0.0
    for s in g["s"]:
        L = sum(math.dist(s["p"][i][:2], s["p"][i + 1][:2]) for i in range(len(s["p"]) - 1))
        s["d"], s["a"] = round(t, 3), round(L / 3000, 3)
        t += s["a"] + 0.15
    g["t"] = round(t - 0.15, 3)
    return g


def report(ch, g):
    st, e, r = score(ch, g)
    return f"{ch} {st} n={len(g['s'])} IoU={iou(ch, g):.4f} E={e} R={r}"
