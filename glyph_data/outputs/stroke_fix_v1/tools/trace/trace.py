"""Build strokes for glyphs missing from the Tegaki export by tracing the font's own
outline: each stroke = list of waypoints (fu, y down). Consecutive waypoints are joined
by the shortest path along the outline's skeleton; width = 2 x distance to the outline.
So the shape comes only from 조선궁서체, the order/direction from the waypoints."""
import json, sys
import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import dijkstra
from tgt import Target, STEP

STROKES = {
 "꿈": [
  [(210,-712),(290,-705),(380,-735),(425,-660),(345,-445)],          # ㄱ
  [(500,-718),(550,-712),(640,-750),(700,-690),(604,-453)],          # ㄱ
  [(45,-452),(180,-420),(580,-450),(760,-470),(810,-460)],           # ㅜ bar
  [(575,-448),(598,-380),(582,-240),(595,-205)],                     # ㅜ leg
  [(300,-205),(375,-130),(395,30),(400,85)],                         # ㅁ left
  [(435,-205),(490,-190),(595,-205),(650,-205),(655,0),(645,35)],    # ㅁ top+right
  [(400,40),(500,45),(640,35),(670,40)],                             # ㅁ bottom
 ],
 "뷔": [
  [(160,-680),(235,-620),(250,-420)],                                # ㅂ left
  [(410,-745),(475,-680),(465,-475)],                                # ㅂ right
  [(245,-578),(300,-582),(375,-600)],                                # ㅂ middle bar
  [(255,-462),(400,-462),(465,-470),(495,-465)],                     # ㅂ bottom bar
  [(70,-325),(180,-300),(350,-310),(700,-345)],                      # ㅜ bar
  [(358,-312),(375,-200),(290,40)],                                  # ㅜ leg
  [(570,-820),(690,-760),(705,-700),(705,100)],                      # ㅣ
 ],
 "홉": [
  [(410,-805),(530,-775),(615,-780)],                                # ㅎ 점
  [(255,-705),(350,-680),(715,-697)],                                # ㅎ bar
  [(520,-600),(450,-540),(470,-470),(560,-447),(640,-470),(645,-560),(560,-600),(520,-600)],  # ㅇ
  [(602,-382),(578,-368),(578,-312)],                                # ㅗ tick
  [(50,-313),(180,-295),(560,-305),(760,-327),(820,-312)],           # ㅗ bar
  [(330,-198),(400,-130),(405,40),(410,85)],                         # ㅂ left
  [(600,-245),(675,-170),(655,30)],                                  # ㅂ right
  [(405,-112),(510,-112),(570,-122)],                                # ㅂ middle bar
  [(410,35),(510,45),(660,32),(695,38)],                             # ㅂ bottom bar
 ],
}


def skel_graph(t):
    ys, xs = np.nonzero(t.sk)
    idx = -np.ones(t.sk.shape, int); idx[ys, xs] = np.arange(len(xs))
    r, c, w = [], [], []
    H, W = t.sk.shape
    for dy, dx in ((0,1),(1,0),(1,1),(1,-1)):
        y2, x2 = ys+dy, xs+dx
        ok = (y2 < H) & (x2 >= 0) & (x2 < W)
        ok[ok] &= t.sk[y2[ok], x2[ok]]
        r += list(idx[ys[ok], xs[ok]]); c += list(idx[y2[ok], x2[ok]]); w += [np.hypot(dy, dx)] * int(ok.sum())
    n = len(xs)
    G = coo_matrix((w + w, (r + c, c + r)), shape=(n, n)).tocsr()
    return G, ys, xs


def trace(t, G, ys, xs, wps, spacing=18.0):
    pts = t.skpts
    near = [int(np.argmin(np.hypot(*(pts - np.array(p)).T))) for p in wps]
    chain = [near[0]]
    for a, b in zip(near, near[1:]):
        if a == b:
            continue
        _, pred = dijkstra(G, indices=a, return_predecessors=True)
        seg, k = [], b
        while k != a and k >= 0:
            seg.append(k); k = pred[k]
        if k < 0:
            raise RuntimeError(f"no skeleton path {pts[a]} -> {pts[b]}")
        chain += seg[::-1]
    P = pts[chain]; R = t.dt[ys[chain], xs[chain]]
    # resample by arc length
    s = np.r_[0, np.cumsum(np.hypot(*np.diff(P, axis=0).T))]
    n = max(2, int(round(s[-1] / spacing)) + 1)
    u = np.linspace(0, s[-1], n)
    x, y, r = (np.interp(u, s, v) for v in (P[:, 0], P[:, 1], R))
    return [[round(a, 1), round(b, 1), round(2 * c, 1)] for a, b, c in zip(x, y, r)]


def build(ch):
    t = Target(ch); G, ys, xs = skel_graph(t)
    strokes = [{"p": trace(t, G, ys, xs, w)} for w in STROKES[ch]]
    from tgt import tt, cmap
    return {"w": tt["hmtx"][cmap[ord(ch)]][0], "t": 0, "s": strokes, "manual": True, "source": "outline-trace"}


if __name__ == "__main__":
    sys.path.insert(0, "/home/claude/demo")
    sys.argv = ["x", "/mnt/user-data/uploads/unknown/unknown.ttf"]
    from fixlib import retime
    out = {}
    for ch in STROKES:
        out[ch] = retime(build(ch))
    json.dump(out, open("added.json", "w", encoding="utf-8"), ensure_ascii=False)
    sys.argv = ["x", "/mnt/user-data/uploads/unknown/unknown.ttf"]
    from fixlib import report
    for ch, g in out.items():
        print(report(ch, g), "w", g["w"])
