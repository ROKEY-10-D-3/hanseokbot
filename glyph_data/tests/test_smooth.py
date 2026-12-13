import numpy as np

from gungseo_strokes.smooth import trim_head, cut_back, smooth_w, clean_glyph, arclen


def line(*pts, w=60.0, step=10.0):
    out = []
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        n = max(1, int(np.hypot(x1 - x0, y1 - y0) / step))
        out += [[x0 + (x1 - x0) * k / n, y0 + (y1 - y0) * k / n, w] for k in range(n)]
    out.append([*pts[-1], w])
    return np.array(out, float)


def test_trim_head_starts_at_tip():
    # 가로획 머리 가시: starts inside the head, runs left to the tip, comes back right
    a = line((100, 0), (50, 0), (500, 0))
    b, ch = trim_head(a)
    assert ch and b[0, 0] == 50 and b[-1, 0] == 500


def test_trim_head_leaves_real_corner():
    a = line((0, 0), (300, 0), (300, 300))           # ㄱ: corner, no retrace
    b, ch = trim_head(a)
    assert not ch and len(b) == len(a)


def test_cut_back_drops_return_leg_only():
    # ㄹ bar: left to the tip, back right 40 fu, then down-right
    a = line((300, 0), (100, 0), (140, 0), (200, 200))
    b, ch = cut_back(a)
    assert ch
    assert b[:, 0].min() <= 115                       # the tip is kept (bar keeps its length; cusp found on a 10 fu grid)
    assert arclen(b)[-1] < arclen(a)[-1] - 20         # most of the 40 fu return leg is gone


def test_cut_back_drops_penless_spur():
    a = line((0, 0), (300, 0), (340, 0), (300, 0), (300, 300))   # zero-width spur out of a corner
    a[(a[:, 0] > 305) & (a[:, 1] == 0), 2] = 0.0
    b, ch = cut_back(a)
    assert ch and b[:, 0].max() < 320


def test_width_slope_limited():
    a = line((0, 0), (300, 0))
    a[:, 2] = np.where(a[:, 0] < 150, 10.0, 100.0)   # depth jump in 10 fu
    b = smooth_w(a, slope=1.0)
    s = arclen(b)
    assert np.max(np.abs(np.diff(b[:, 2])) / np.diff(s)) <= 1.0 + 1e-6


def test_clean_glyph_keeps_strokes():
    g = {'s': [{'p': line((100, 0), (50, 0), (500, 0)).tolist()}, {'p': line((0, 0), (0, 400)).tolist()}]}
    out, nh, nt, nc = clean_glyph(g)
    assert len(out['s']) == 2 and nh == 1


def test_split_pillar_bar_makes_final_giyeok():
    from gungseo_strokes.smooth import split_pillar_bar
    pillar = line((690, -800), (690, -250), (300, -250))       # ㅣ down, then ← along the 받침 ㄱ bar
    tick = line((700, -450), (850, -450))
    down = line((690, -250), (690, 100))                         # ㄱ's ↓ starting at the corner
    S, n = split_pillar_bar([pillar, tick, down])
    assert n == 1 and len(S) == 3
    assert S[0][-1, 1] == -250 and abs(S[0][-1, 0] - 690) < 1    # pillar ends at the corner
    assert S[2][0, 0] == 300 and S[2][-1, 1] == 100              # ㄱ: → from the left end, then ↓
