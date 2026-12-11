"""Refine traced strokes against the outline: extend tips, then per point try small
sideways shifts / width changes that raise IoU (Dinkelbach step: dI - IoU*dU)."""
import json, math, sys
import numpy as np
sys.path.insert(0, "/home/claude/rokey-10-d-3/hanseokbot/glyph_data/src")
from hangeul_audit.geometry import segment_contains  # noqa: E402
from tgt import Target, STEP

MAXD = 24.0
JIT = 4.0  # max sideways kink (fu) the refiner may create


class Opt:
    def __init__(self, ch, strokes):
        self.t = t = Target(ch); g = t.grid
        self.T = t.m
        self.H, self.W = t.m.shape
        self.S = [np.array(s, float) for s in strokes]
        self.O = [s.copy() for s in self.S]
        self.C = np.zeros(t.m.shape, np.int16)
        for s in self.S:
            for k in range(len(s) - 1):
                sl, m = self.seg(s[k], s[k + 1]); self.C[sl] += m

    def dt_at(self, x, y):
        i, j = self.t.ij(x, y)
        if 0 <= i < self.H and 0 <= j < self.W:
            return self.t.dt[i, j]
        return 0.0

    def win(self, pts):
        g = self.t.grid; P = np.array(pts); r = P[:, 2] / 2
        lo = (P[:, :2] - r[:, None]).min(0); hi = (P[:, :2] + r[:, None]).max(0)
        ix0 = max(0, int((lo[0] - g.x0) // STEP)); iy0 = max(0, int((lo[1] - g.y0) // STEP))
        ix1 = min(self.W, int(math.ceil((hi[0] - g.x0) / STEP)) + 1); iy1 = min(self.H, int(math.ceil((hi[1] - g.y0) / STEP)) + 1)
        return slice(iy0, iy1), slice(ix0, ix1)

    def segmask(self, sl, a, b):
        g = self.t.grid
        x = g.x0 + (np.arange(sl[1].start, sl[1].stop) + .5) * STEP
        y = g.y0 + (np.arange(sl[0].start, sl[0].stop) + .5) * STEP
        A = (a[0], a[1], a[2] / 2); B = (b[0], b[1], b[2] / 2)
        return segment_contains(x[None, :], y[:, None], A, B)

    def seg(self, a, b):
        sl = self.win([a, b]); return sl, self.segmask(sl, a, b)

    def iou(self):
        cov = self.C > 0
        return (cov & self.T).sum() / (cov | self.T).sum()

    def local(self, s, i, q):
        pts = [s[i]] + [q] + ([s[i - 1]] if i > 0 else []) + ([s[i + 1]] if i < len(s) - 1 else [])
        return self.win(pts)

    def masks(self, sl, s, i, q):
        m = np.zeros((sl[0].stop - sl[0].start, sl[1].stop - sl[1].start), np.int16)
        if i > 0: m += self.segmask(sl, s[i - 1], q)
        if i < len(s) - 1: m += self.segmask(sl, q, s[i + 1])
        return m

    def step_point(self, si, i, lam):
        s = self.S[si]; p = s[i].copy()
        a = s[max(0, i - 1)]; b = s[min(len(s) - 1, i + 1)]
        tx, ty = b[0] - a[0], b[1] - a[1]; L = math.hypot(tx, ty) or 1
        tx, ty = tx / L, ty / L; nx, ny = -ty, tx
        cands = []
        moves = [(nx * d, ny * d) for d in (-6, -3, 0, 3, 6)]
        if i in (0, len(s) - 1):
            moves += [(tx * d, ty * d) for d in (-6, 6)]
        for dx, dy in moves:
            for f in (0.9, 1.0, 1.08, 1.16):
                q = np.array([p[0] + dx, p[1] + dy, p[2] * f])
                if math.hypot(*(q[:2] - self.O[si][i][:2])) > MAXD or q[2] < 2:
                    continue
                cands.append(q)
        big = self.local(s, i, max(cands, key=lambda q: q[2]))
        sl = self.win([s[i]] + cands + ([s[i - 1]] if i > 0 else []) + ([s[i + 1]] if i < len(s) - 1 else []))
        old = self.masks(sl, s, i, p)
        base = self.C[sl] - old; T = self.T[sl]
        bI = ((base + old > 0) & T).sum(); bU = ((base + old > 0) | T).sum()
        best, bq = 1e-9, None
        def turns(arr, idx):
            out = []
            for k in (idx - 1, idx, idx + 1):
                if 1 <= k <= len(arr) - 2:
                    a1 = math.atan2(arr[k][1] - arr[k-1][1], arr[k][0] - arr[k-1][0])
                    a2 = math.atan2(arr[k+1][1] - arr[k][1], arr[k+1][0] - arr[k][0])
                    out.append(abs((math.degrees(a2 - a1) + 180) % 360 - 180))
                else:
                    out.append(0.0)
            return out
        lim = [max(35.0, v + 5) for v in turns(self.O[si], i)] if len(self.O[si]) == len(s) else [35.0] * 3
        def sd(arr, idx):
            out = []
            for k in (idx - 1, idx, idx + 1):
                if 1 <= k <= len(arr) - 2:
                    out.append(float(np.hypot(*(arr[k][:2] - (arr[k-1][:2] + arr[k+1][:2]) / 2))))
                else:
                    out.append(0.0)
            return out
        slim = [max(JIT, v + 0.5) for v in sd(self.O[si], i)] if len(self.O[si]) == len(s) else [JIT] * 3
        for q in cands:
            tmp = s.copy(); tmp[i] = q
            if any(a > b for a, b in zip(turns(tmp, i), lim)):
                continue
            if any(a > b for a, b in zip(sd(tmp, i), slim)):
                continue
            cov = (base + self.masks(sl, s, i, q)) > 0
            d = ((cov & T).sum() - bI) - lam * ((cov | T).sum() - bU)
            if d > best:
                best, bq, bnew = d, q, None
        if bq is not None:
            self.C[sl] = base + self.masks(sl, s, i, bq); s[i] = bq
            return True
        return False

    def extend_tips(self):
        for si, s in enumerate(self.S):
            for end in (0, 1):
                pts = list(s) if end else list(s[::-1])
                k = max(0, len(pts) - 3)
                d = np.array(pts[-1][:2]) - np.array(pts[k][:2]); L = np.linalg.norm(d)
                if L < 1: continue
                d /= L; add = []
                x, y = pts[-1][0], pts[-1][1]
                for _ in range(10):
                    x, y = x + d[0] * 6, y + d[1] * 6
                    r = self.dt_at(x, y)
                    if r < 6: break
                    add.append([x, y, 2 * r])
                if add:
                    pts = pts + add
                    s = np.array(pts if end else pts[::-1]); self.S[si] = s
            self.O[si] = self.S[si].copy()
        self.C[:] = 0
        for s in self.S:
            for k in range(len(s) - 1):
                sl, m = self.seg(s[k], s[k + 1]); self.C[sl] += m

    def run(self, passes=4):
        self.extend_tips()
        for _ in range(passes):
            lam = self.iou(); ch = 0
            for si, s in enumerate(self.S):
                for i in range(len(s)):
                    ch += self.step_point(si, i, lam)
            if not ch: break
        return [[[round(v, 1) for v in q] for q in s] for s in self.S]


if __name__ == "__main__":
    sys.argv = ["x", "/mnt/user-data/uploads/unknown/unknown.ttf"]
    sys.path.insert(0, "/home/claude/demo")
    from fixlib import report, retime
    data = json.load(open("added.json", encoding="utf-8"))
    for ch, g in data.items():
        o = Opt(ch, [s["p"] for s in g["s"]])
        print(ch, "start", round(o.iou(), 4))
        for s, p in zip(g["s"], o.run()):
            s["p"] = p
        print(ch, "mine", round(o.iou(), 4)); retime(g)
        print(report(ch, g))
        from smooth_metric import jitter
        print("   jitter", round(max(jitter(s["p"]) for s in g["s"]), 1), "fu")
    json.dump(data, open("added_refined.json", "w", encoding="utf-8"), ensure_ascii=False)
