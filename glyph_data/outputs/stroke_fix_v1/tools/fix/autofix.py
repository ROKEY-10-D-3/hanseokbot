"""Beam search over simple edits (split at cusp with trim, merge, reverse, swap, drop tiny)
to remove team-checker errors while keeping IoU. Points are only cut/reordered, never invented."""
import json, math, sys
import numpy as np
from common import F, S, O, HG, check, iou, _cls

def plen(p):
    a = np.array(p)[:, :2]; return float(np.linalg.norm(np.diff(a, axis=0), axis=1).sum()) if len(a) > 1 else 0.0

def cusps(p):
    a = np.array(p)[:, :2]; out = []
    for k in range(1, len(a) - 1):
        # direction over ~25 fu on each side
        i = k - 1
        while i > 0 and np.linalg.norm(a[k] - a[i]) < 25: i -= 1
        j = k + 1
        while j < len(a) - 1 and np.linalg.norm(a[j] - a[k]) < 25: j += 1
        u, v = a[k] - a[i], a[j] - a[k]
        if np.linalg.norm(u) < 1 or np.linalg.norm(v) < 1: continue
        c = float(np.dot(u, v) / np.linalg.norm(u) / np.linalg.norm(v))
        if c < math.cos(math.radians(100)): out.append(k)
    # keep local representatives
    res = []
    for k in out:
        if not res or k - res[-1] > 2: res.append(k)
    return res

def near_trim(src, ref, from_start):
    """drop points of src (from its start or end) that lie on ref (within tol)."""
    r = np.array(ref)[:, :2]; w = float(np.median(np.array(src)[:, 2])); tol = max(w / 2, 10)
    s = list(src)
    while len(s) > 2:
        q = np.array(s[0 if from_start else -1][:2])
        if np.min(np.linalg.norm(r - q, axis=1)) <= tol:
            s = s[1:] if from_start else s[:-1]
        else: break
    return s

def moves(st):
    n = len(st)
    for i, p in enumerate(st):
        for k in cusps(p):
            A, B = p[:k + 1], p[k:]
            for a2, b2 in ((A, B), (A, near_trim(B, A, True)), (near_trim(A, B, False), B)):
                for rb in (False, True):
                    bb = b2[::-1] if rb else b2
                    if len(a2) >= 2 and len(bb) >= 2:
                        yield f"split{i}@{k}{'r' if rb else ''}", st[:i] + [a2, bb] + st[i + 1:]
                        yield f"split{i}@{k}{'r' if rb else ''}<", st[:i] + [bb, a2] + st[i + 1:]
            # drop the piece after/before cusp entirely (retraced stub)
            if len(p[:k + 1]) >= 2: yield f"cut{i}@{k}a", st[:i] + [p[:k + 1]] + st[i + 1:]
            if len(p[k:]) >= 2: yield f"cut{i}@{k}b", st[:i] + [p[k:]] + st[i + 1:]
        yield f"rev{i}", st[:i] + [p[::-1]] + st[i + 1:]
        if plen(p) < 45 and n > 1:
            yield f"drop{i}", st[:i] + st[i + 1:]
    for i in range(n - 1):
        a, b = st[i], st[i + 1]
        gap = math.dist(a[-1][:2], b[0][:2]); w = float(np.median(np.array(a + b)[:, 2]))
        if gap <= max(45, w):
            yield f"merge{i}", st[:i] + [a + (b[1:] if gap < 3 else b)] + st[i + 2:]
        yield f"swap{i}", st[:i] + [b, a] + st[i + 2:]
    # trunk: a 파임 stroke P runs through the start of a 삐침 stroke Q -> 삐침 = P[:k]+Q, 파임 = P[k:]
    C = [_cls(p)[0] for p in st]
    for i in range(n):
        for j in range(n):
            if i == j: continue
            P, Q = st[i], st[j]
            a = np.array(P)[:, :2]; q0 = np.array(Q[0][:2])
            dd = np.linalg.norm(a - q0, axis=1); k = int(np.argmin(dd))
            if dd[k] <= 30 and 1 <= k <= len(P) - 3:
                for first, second in (((P[:k + 1] + Q[1:]), P[k:]), (P[:k + 1] + Q[1:], P[k:])[::-1]):
                    rest = [s for t, s in enumerate(st) if t not in (i, j)]
                    pos = min(i, j)
                    yield f"trunk{i}/{j}", rest[:pos] + [first, second] + rest[pos:]
    for i in range(n):  # move stroke i anywhere
        for j in range(n):
            if j in (i, i + 1): continue
            t = st[:i] + st[i + 1:]; jj = j if j < i else j - 1
            yield f"move{i}->{j}", t[:jj] + [st[i]] + t[jj:]

def key(ch, st, base):
    s, e, r = check(ch, st)
    return (len(e), len(r)), (s, e, r)

def search(ch, start, beam=8, depth=4, min_iou=None):
    base_iou = iou(ch, start)
    k0, info0 = key(ch, start, base_iou)
    frontier = [(k0, -base_iou, [], start, info0)]
    best = frontier[0]
    seen = set()
    for _ in range(depth):
        cand = []
        for (_k, _ni, hist, st, _inf) in frontier:
            for name, nst in moves(st):
                sig = tuple(tuple(map(tuple, p)) for p in nst)
                h = hash(sig)
                if h in seen: continue
                seen.add(h)
                k, inf = key(ch, nst, None)
                cand.append((k, hist + [name], nst, inf))
        if not cand: break
        cand.sort(key=lambda c: c[0])
        top = []
        for k, hist, nst, inf in cand[:beam * 4]:
            v = iou(ch, nst)
            if min_iou is not None and v < min_iou: continue
            top.append((k, -v, hist, nst, inf))
        top.sort(key=lambda c: (c[0], c[1]))
        frontier = top[:beam]
        if frontier and (frontier[0][0], frontier[0][1]) < (best[0], best[1]):
            best = frontier[0]
        if best[0][0] == 0 and best[0][1] == 0: break
    return best, base_iou

if __name__ == "__main__":
    chars = sys.argv[1]
    out = {}
    for ch in chars:
        results = []
        for nm, d in (("F", F), ("S", S), ("O", O)):
            st = [[list(q[:3]) for q in s["p"]] for s in d[ch]["s"]]
            ref = iou(ch, [[list(q[:3]) for q in s["p"]] for s in F[ch]["s"]])
            (k, ni, hist, nst, inf), b = search(ch, st, min_iou=ref - 0.012)
            results.append((k, ni, nm, hist, nst, inf))
        results.sort(key=lambda r: (r[0], r[1]))
        k, ni, nm, hist, nst, inf = results[0]
        out[ch] = {"from": nm, "ops": hist, "status": inf[0], "err": inf[1], "rev": inf[2], "iou": -ni, "s": nst}
        print(ch, inf[0], f"{-ni:.4f}", nm, hist, inf[1], inf[2], flush=True)
    json.dump(out, open(f"auto_{sys.argv[2] if len(sys.argv) > 2 else 'x'}.json", "w", encoding="utf-8"), ensure_ascii=False)
