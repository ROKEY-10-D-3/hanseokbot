"""Rebuild Tegaki strokes for Hangul with the same rules used to hand-fix '책':
 keep Tegaki's centerline points and widths, but
 1. cut strokes into pieces at pen jumps, U-turns and sharp corners
 2. drop pieces that only retrace ink another piece already covers
 3. orient pieces: horizontal left->right, vertical/diagonal top->bottom, ㅇ from the top CCW
 4. re-join pieces only at real Hangul pen corners (ㄱ: right->down, ㄴ: down->right)
    and straight continuations
 5. order: initial consonant -> vowel -> final consonant, Hangul rules inside each
Usage: rebuild.py glyphData.json out_glyphData.json out.strokes.json [manual.strokes.json]
"""
import json
import math
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage

FONT_PATH = sys.argv[5] if len(sys.argv) > 5 else "/mnt/user-data/uploads/unknown/unknown.ttf"
_FONT = ImageFont.truetype(FONT_PATH, 500)  # 1000 units -> 500 px, scale 0.5
_MASK = None


def set_mask(ch):
    """Ink mask of the glyph in unit coords (x from origin, y from baseline, y down)."""
    global _MASK
    img = Image.new("L", (700, 700), 0)
    ImageDraw.Draw(img).text((50, 525), ch, font=_FONT, fill=255, anchor="ls")
    m = np.array(img) > 100
    _MASK = ndimage.binary_dilation(m, iterations=3)


def inside(x, y):
    px, py = int(round(50 + x * 0.5)), int(round(525 + y * 0.5))
    if 0 <= px < 700 and 0 <= py < 700:
        return bool(_MASK[py, px])
    return False


def seg_outside_frac(a, b):
    n = max(4, int(math.dist(a[:2], b[:2]) / 6))
    out = sum(0 if inside(a[0] + (b[0] - a[0]) * t / n, a[1] + (b[1] - a[1]) * t / n) else 1 for t in range(n + 1))
    return out / (n + 1)

SRC, OUT_DATA, OUT_REF = sys.argv[1:4]
MANUAL = sys.argv[4] if len(sys.argv) > 4 else None
data = json.load(open(SRC, encoding="utf-8"))
manual = json.load(open(MANUAL, encoding="utf-8"))["glyphs"] if MANUAL else {}

# ---------------------------------------------------------------- geometry

def plen(s):
    return sum(math.dist(s[i][:2], s[i + 1][:2]) for i in range(len(s) - 1))


def seg_dist(p, a, b):
    ax, ay, bx, by = a[0], a[1], b[0], b[1]
    vx, vy = bx - ax, by - ay
    t = ((p[0] - ax) * vx + (p[1] - ay) * vy) / (vx * vx + vy * vy + 1e-9)
    t = max(0.0, min(1.0, t))
    return math.hypot(p[0] - (ax + t * vx), p[1] - (ay + t * vy))


def dist_to_poly(p, poly):
    if len(poly) == 1:
        return math.dist(p[:2], poly[0][:2])
    return min(seg_dist(p, poly[i], poly[i + 1]) for i in range(len(poly) - 1))


def direction(s, at_end, reach=30.0):
    """Unit direction of a piece near its start (at_end=False) or end."""
    pts = s[::-1] if at_end else s
    p0 = pts[0]
    q = next((q for q in pts[1:] if math.dist(q[:2], p0[:2]) >= reach), pts[-1])
    v = (q[0] - p0[0], q[1] - p0[1])
    if at_end:
        v = (-v[0], -v[1])
    n = math.hypot(*v) or 1
    return (v[0] / n, v[1] / n)


def angle_between(u, v):
    return math.degrees(math.acos(max(-1, min(1, u[0] * v[0] + u[1] * v[1]))))


def remove_spurs(s, max_len=150.0):
    pts, i = list(s), 0
    while i < len(pts) - 2:
        run, cut = 0.0, None
        for j in range(i + 1, len(pts)):
            run += math.dist(pts[j - 1][:2], pts[j][:2])
            if run > max_len:
                break
            if j >= i + 2 and math.dist(pts[i][:2], pts[j][:2]) < max(12.0, 0.25 * pts[i][2]) and run > 20:
                cut = j
        if cut is not None:
            del pts[i + 1:cut + 1]
        else:
            i += 1
    return pts


def dedupe_points(s):
    out = [s[0]]
    for q in s[1:]:
        if math.dist(q[:2], out[-1][:2]) > 0.5:
            out.append(q)
    return out


# ---------------------------------------------------------------- 1. split

def split_piece(s):
    s = dedupe_points(remove_spurs(s))
    if len(s) < 2:
        return [s]
    pieces, cur = [], [s[0]]
    for k in range(1, len(s)):
        if seg_outside_frac(s[k - 1], s[k]) > 0.25:  # pen jump across empty paper
            pieces.append(cur)
            cur = [s[k]]
            continue
        cur.append(s[k])
        if k < len(s) - 1:
            # turning angle at s[k] measured over ~20 units each side
            back = next((q for q in reversed(s[:k]) if math.dist(q[:2], s[k][:2]) >= 40), s[0])
            fwd = next((q for q in s[k + 1:] if math.dist(q[:2], s[k][:2]) >= 40), s[-1])
            u = (s[k][0] - back[0], s[k][1] - back[1])
            v = (fwd[0] - s[k][0], fwd[1] - s[k][1])
            nu, nv = math.hypot(*u), math.hypot(*v)
            if nu > 1 and nv > 1:
                ang = angle_between((u[0] / nu, u[1] / nu), (v[0] / nv, v[1] / nv))
                big = False
                b2 = next((q for q in reversed(s[:k]) if math.dist(q[:2], s[k][:2]) >= 75), None)
                f2 = next((q for q in s[k + 1:] if math.dist(q[:2], s[k][:2]) >= 75), None)
                if b2 is not None and f2 is not None:
                    u2 = (s[k][0] - b2[0], s[k][1] - b2[1])
                    v2 = (f2[0] - s[k][0], f2[1] - s[k][1])
                    n2, m2 = math.hypot(*u2), math.hypot(*v2)
                    big = angle_between((u2[0] / n2, u2[1] / n2), (v2[0] / m2, v2[1] / m2)) > 75
                if ang > 70 or big:
                    pieces.append(cur)
                    cur = [s[k]]
    pieces.append(cur)
    return [p for p in pieces if len(p) >= 2 and plen(p) > 1]


# ---------------------------------------------------------------- 2. dedupe

def drop_retraced(pieces):
    kept = []
    for p in sorted(pieces, key=plen, reverse=True):
        if kept:
            covered = 0
            small = plen(p) < 60
            for q in p:
                tol = max(10.0, (0.7 if small else 0.35) * max(q[2], 20))
                if any(dist_to_poly(q, k) < tol for k in kept):
                    covered += 1
            if covered / len(p) > 0.7:
                continue
        kept.append(p)
    # tiny leftovers (< 22 units) are serif crumbs
    return [p for p in kept if plen(p) >= 22]


# ---------------------------------------------------------------- 2b. smooth merge

def smooth_merge(pieces, max_bend=55.0):
    pieces = [list(p) for p in pieces]
    changed = True
    while changed:
        changed = False
        best = None
        for i in range(len(pieces)):
            for j in range(len(pieces)):
                if i == j:
                    continue
                for ri in (False, True):
                    a = pieces[i][::-1] if ri else pieces[i]
                    for rj in (False, True):
                        b = pieces[j][::-1] if rj else pieces[j]
                        if is_loop(a) or is_loop(b):
                            continue
                        desc = ("v", "lf", "rf")
                        ka, kb = kind(orient(a)), kind(orient(b))
                        if (ka == "h") != (kb == "h") and min(plen(a), plen(b)) > 80:
                            continue  # a stem and a bar meeting: that is a corner, not one smooth line
                        gap = math.dist(a[-1][:2], b[0][:2])
                        if gap > max(14.0, 0.5 * max(a[-1][2], b[0][2], 20)):
                            continue
                        ang = angle_between(direction(a, True), direction(b, False))
                        far = angle_between(direction(a, True, 90.0), direction(b, False, 90.0))
                        if ka in desc and kb in desc and ka != kb and ang > 40:
                            continue  # 삐침 vs 파임 at a ㅅ junction
                        if ang < max_bend and far < 50 and (best is None or ang < best[0]):
                            best = (ang, i, j, a, b)
        if best:
            _, i, j, a, b = best
            merged = a + b[1:]
            pieces = [p for k, p in enumerate(pieces) if k not in (i, j)] + [merged]
            changed = True
    return pieces


# ---------------------------------------------------------------- 3. orient

def is_loop(p):
    L = plen(p)
    return L > 80 and math.dist(p[0][:2], p[-1][:2]) < 0.25 * L


def orient(p):
    if is_loop(p):
        # start at the top point, go counter-clockwise (left first, y down)
        k = min(range(len(p)), key=lambda i: p[i][1])
        ring = p[k:] + p[1:k + 1] if math.dist(p[0][:2], p[-1][:2]) < 1 else p[k:] + p[:k + 1]
        nxt = next((q for q in ring[1:] if math.dist(q[:2], ring[0][:2]) > 10), ring[-1])
        return ring if nxt[0] <= ring[0][0] else ring[::-1]
    dx, dy = p[-1][0] - p[0][0], p[-1][1] - p[0][1]
    if abs(dx) > 2 * abs(dy):
        return p if dx >= 0 else p[::-1]
    return p if dy >= 0 else p[::-1]


def kind(p):
    if is_loop(p):
        return "loop"
    dx, dy = p[-1][0] - p[0][0], p[-1][1] - p[0][1]
    if abs(dx) > 2 * abs(dy):
        return "h"
    if dx < -0.35 * abs(dy):
        return "lf"  # 삐침 (down-left)
    if dx > 0.35 * abs(dy):
        return "rf"  # 파임 (down-right)
    return "v"


# ---------------------------------------------------------------- 4. join

def join_ok(a, b):
    ka, kb = kind(a), kind(b)
    gap = math.dist(a[-1][:2], b[0][:2])
    wref = max(a[-1][2], b[0][2], 20)
    ang = angle_between(direction(a, True), direction(b, False))
    if ang < 35 and ka == kb and gap <= 20.0:  # straight continuation
        return True
    if gap > max(45.0, 1.3 * wref):
        return False
    da = direction(a, True)
    if ka in ("h", "rf") and kb in ("v", "lf") and da[0] > 0.3:  # ㄱ / ㅈ corner: rightward then down
        return True
    if ka in ("v", "lf", "rf") and kb == "h" and da[1] > 0.2 and da[0] > -0.3:  # ㄴ corner: down then right
        return True
    return False


def join_pieces(pieces):
    pieces = list(pieces)
    changed = True
    while changed:
        changed = False
        for i in range(len(pieces)):
            for j in range(len(pieces)):
                if i != j and join_ok(pieces[i], pieces[j]):
                    pieces[i] = pieces[i] + pieces[j][1:]
                    del pieces[j]
                    changed = True
                    break
            if changed:
                break
    return pieces


# ---------------------------------------------------------------- 4a. stem -> final bar

def split_down_then_left(pieces):
    out = []
    for s in pieces:
        pts = [q[:2] for q in s]
        done = False
        for k in range(1, len(s) - 1):
            back = next((q for q in reversed(pts[:k + 1]) if math.dist(q, pts[k]) >= 150), None)
            fwd = next((q for q in pts[k:] if math.dist(q, pts[k]) >= 120), None)
            if back is None or fwd is None:
                continue
            vdx, vdy = pts[k][0] - back[0], pts[k][1] - back[1]
            hdx, hdy = fwd[0] - pts[k][0], fwd[1] - pts[k][1]
            if vdy > 0 and abs(vdx) < 0.4 * vdy and hdx < 0 and abs(hdy) < 0.5 * abs(hdx):
                # turn point: lowest-right point near k
                j = max(range(max(0, k - 6), min(len(s), k + 6)), key=lambda i: s[i][1] - 0.3 * abs(s[i][0] - s[k][0]))
                head, tail = s[:j + 1], s[j:]
                if len(head) >= 2 and len(tail) >= 2:
                    out.append(head)
                    out.append(tail[::-1])  # bar drawn left -> right
                    done = True
                    break
        if not done:
            out.append(s)
    return out


# ---------------------------------------------------------------- 4b. split at stems

def split_at_stems(pieces, ch):
    jung = ((ord(ch) - 0xAC00) // 28) % 21
    if jung in H_VOWELS:  # ㅗㅛㅜㅠㅡ have no right-hand stem
        return pieces
    ys = [q[1] for p in pieces for q in p]
    xs_all = [q[0] for p in pieces for q in p]
    H = max(ys) - min(ys)
    xcut = min(xs_all) + 0.6 * (max(xs_all) - min(xs_all))
    stems = [p for p in pieces if bottom(p) - top(p) > 0.45 * H and abs(p[-1][0] - p[0][0]) < 0.3 * (bottom(p) - top(p))
             and cx(p) > xcut]
    out = []
    for p in pieces:
        if p in stems:
            out.append(p)
            continue
        cut = None
        for st in stems:
            sxc = float(np.median([q[0] for q in st]))
            half = 0.5 * float(np.median([q[2] for q in st]))
            xs = [q[0] for q in p]
            if min(xs) < sxc - half - 30 and max(xs) > sxc + half + 30:
                # crossing must happen within the stem's vertical span
                yc = float(np.mean([q[1] for q in p if abs(q[0] - sxc) < half + 60] or [cy(p)]))
                if top(st) - 20 < yc < bottom(st) + 20:
                    cut = (sxc, half)
                    break
        if cut is None:
            out.append(p)
            continue
        sxc, half = cut
        leftp = [q for q in p if q[0] < sxc - half * 0.6]
        rightp = [q for q in p if q[0] > sxc + half * 0.6]
        for part in (leftp, rightp):
            if len(part) >= 2 and plen(part) > 20:
                out.append(part)
    return out


# ---------------------------------------------------------------- 4c. bar repair

def repair_bars(pieces):
    changed = True
    while changed:
        changed = False
        hs = sorted([p for p in pieces if kind(p) == "h"], key=left)
        for a in hs:
            for b in hs:
                if a is b:
                    continue
                gap = b[0][0] - a[-1][0]
                inked = gap >= 50 and gap < 260 and seg_outside_frac(a[-1], b[0]) < 0.1
                if inked:
                    yb = 0.5 * (a[-1][1] + b[0][1])
                    for c in pieces:  # never bridge across a stem that passes through (ㄴ bar | ㅏ bar)
                        if c is a or c is b or kind(c) == "h":
                            continue
                        if any(a[-1][0] < q[0] < b[0][0] for q in c) and top(c) < yb - 40 and bottom(c) > yb + 20:
                            inked = False
                            break
                if (-15 < gap < 50 or inked) and abs(b[0][1] - a[-1][1]) < 35:
                    pieces = [p for p in pieces if p is not a and p is not b] + [a + b]
                    changed = True
                    break
            if changed:
                break
    return pieces


def trim_heads(pieces):
    """A leg (ㅜ, ㅠ, 파임) that starts by running along a bar: drop that head,
    the bar already paints it."""
    bars = [p for p in pieces if kind(p) == "h"]
    out = []
    for p in pieces:
        if kind(p) == "h" or not bars or len(p) < 3:
            out.append(p)
            continue
        k = 0
        while k < len(p) - 2:
            dx, dy = p[k + 1][0] - p[k][0], p[k + 1][1] - p[k][1]
            on_bar = any(dist_to_poly(p[k + 1], b) < 0.6 * max(p[k + 1][2], 30) for b in bars)
            if abs(dy) < 0.6 * abs(dx) and on_bar:
                k += 1
            else:
                break
        out.append(p[k:] if k else p)
    return out


# ---------------------------------------------------------------- 5. order

V_VOWELS = {0, 1, 2, 3, 4, 5, 6, 7, 20}       # ㅏㅐㅑㅒㅓㅔㅕㅖㅣ
H_VOWELS = {8, 12, 13, 17, 18}                # ㅗㅛㅜㅠㅡ
C_VOWELS = {9, 10, 11, 14, 15, 16, 19}        # ㅘㅙㅚㅝㅞㅟㅢ


def top(p): return min(q[1] for q in p)
def left(p): return min(q[0] for q in p)
def right(p): return max(q[0] for q in p)
def bottom(p): return max(q[1] for q in p)
def cy(p): return float(np.mean([q[1] for q in p]))
def cx(p): return float(np.mean([q[0] for q in p]))


def consonant_order(ps):
    # top-to-bottom, ties (within 25 units) left-to-right
    ps = sorted(ps, key=lambda p: top(p))
    rows, out = [], []
    for p in ps:  # group strokes starting at about the same height, then left-to-right
        if rows and top(p) - top(rows[-1][0]) < 40:
            rows[-1].append(p)
        else:
            rows.append([p])
    # merge rows for tall descending strokes that overlap vertically (ㅂ, ㅃ)
    desc = ("v", "lf", "rf")
    i = 0
    while i < len(rows) - 1:
        a_row, b_row = rows[i], rows[i + 1]
        a_t = [p for p in a_row if kind(p) in desc]
        b_t = [p for p in b_row if kind(p) in desc]
        def ov(p, q):
            o = min(bottom(p), bottom(q)) - max(top(p), top(q))
            return o / max(1, min(bottom(p) - top(p), bottom(q) - top(q)))
        pull = [q for q in b_t if any(ov(p, q) > 0.6 for p in a_t) and top(q) - top(a_row[0]) < 120]
        if pull:
            rows[i] = a_row + pull
            rows[i + 1] = [q for q in b_row if q not in pull]
            if not rows[i + 1]:
                del rows[i + 1]
        else:
            i += 1
    for r in rows:
        r = sorted(r, key=left)
        # ㅈ/ㅊ: a sweep that starts on a bar is written after that bar
        moved = True
        while moved:
            moved = False
            for i, a in enumerate(r):
                if kind(a) != "lf":
                    continue
                for j in range(i + 1, len(r)):
                    b = r[j]
                    if kind(b) == "h" and left(b) - 20 <= a[0][0] <= right(b) + 20:
                        r.insert(j, r.pop(i))
                        moved = True
                        break
                if moved:
                    break
        out.extend(r)
    i = 0
    while i < len(out):
        a = out[i]
        if kind(a) == "v":
            for j in range(i + 1, len(out)):
                b = out[j]
                if right(b) <= left(a) + 20 and top(b) - top(a) < 130 and kind(b) != "lf":
                    out.insert(i, out.pop(j))
                    break
        i += 1
    return out


DOUBLE_CHO = {1, 4, 8, 10, 13}                 # ㄲ ㄸ ㅃ ㅆ ㅉ
CLUSTER_JONG = {2, 3, 5, 6, 9, 10, 11, 12, 13, 14, 15, 18, 20}


def two_columns(ps):
    if len(ps) < 2:
        return consonant_order(ps)
    xs = sorted(ps, key=cx)
    gaps = [(cx(xs[i + 1]) - cx(xs[i]), i) for i in range(len(xs) - 1)]
    g, i = max(gaps)
    if g < 40:
        return consonant_order(ps)
    return consonant_order(xs[:i + 1]) + consonant_order(xs[i + 1:])


def order_syllable(ch, pieces):
    c = ord(ch) - 0xAC00
    jung, jong = (c // 28) % 21, c % 28
    ys = [q[1] for p in pieces for q in p]
    y0, y1 = min(ys), max(ys)
    h = y1 - y0
    upper, final = pieces, []
    if jong:
        cut = y0 + 0.62 * h
        final = [p for p in pieces if cy(p) > cut]
        upper = [p for p in pieces if cy(p) <= cut]
        # a vowel stem that reaches down stays upper (cy check already does it)

    init, vowel_h, vowel_v = [], [], []
    stems = []
    if jung in V_VOWELS or jung in C_VOWELS:
        uy0 = min(q[1] for p in upper for q in p)
        uy1 = max(q[1] for p in upper for q in p)
        uh = uy1 - uy0
        cand = [p for p in upper if bottom(p) - top(p) > 0.45 * uh and
                abs(p[-1][0] - p[0][0]) < 0.3 * (bottom(p) - top(p))]
        if cand:
            stem_x = min(cx(p) for p in cand if cx(p) >= max(cx(q) for q in cand) - 260)
            stems = [p for p in cand if cx(p) >= stem_x - 5]
    sx = min((left(p) for p in stems), default=None)
    long_h = None
    if jung in H_VOWELS or jung in C_VOWELS:
        hs = [p for p in upper if kind(p) == "h" and p not in stems]
        if hs:
            wmax = max(right(p) - left(p) for p in hs)
            wide = [p for p in hs if right(p) - left(p) >= 0.7 * wmax]
            long_h = max(wide, key=cy)  # the vowel bar sits below the initial consonant

    for p in upper:
        if p in stems:
            vowel_v.append(p)
        elif sx is not None and (left(p) >= sx - 30 or (kind(p) == "h" and right(p) >= sx - 40 and left(p) > sx - 260)):
            vowel_v.append(p)  # short bars on/next to the stem (ㅏ ㅓ ㅑ ㅕ ㅐ ㅔ ...)
        elif long_h is not None and (p is long_h or (
                kind(p) in ("v", "lf") and left(long_h) < cx(p) < right(long_h) and (
                    (bottom(p) - top(p) < 0.35 * h and abs(bottom(p) - cy(long_h)) < 90) or   # ㅗ ㅛ tick above the bar
                    (abs(top(p) - cy(long_h)) < 90 and top(p) > cy(long_h) - 90 and cy(p) > cy(long_h))))):  # ㅜ ㅠ leg below
            vowel_h.append(p)  # ㅡ and the short ticks of ㅗ ㅜ ㅛ ㅠ
        else:
            init.append(p)

    cho = c // 588
    init = two_columns(init) if cho in DOUBLE_CHO else consonant_order(init)
    if long_h is not None and long_h in vowel_h:
        ticks = sorted([p for p in vowel_h if p is not long_h], key=lambda p: (top(p), left(p)))
        above = [p for p in ticks if cy(p) < cy(long_h)]
        below = [p for p in ticks if cy(p) >= cy(long_h)]
        vowel_h = above + [long_h] + below  # ㅗ: tick, bar / ㅜ: bar, tick
    else:
        vowel_h = sorted(vowel_h, key=lambda p: (top(p), left(p)))
    vowel_v = sorted(vowel_v, key=lambda p: (round(left(p) / 30), top(p)))
    final = two_columns(final) if jong in CLUSTER_JONG else consonant_order(final)
    return init + vowel_h + vowel_v + final


# ---------------------------------------------------------------- driver

def rebuild(ch, g):
    set_mask(ch)
    pieces = []
    for s in g["s"]:
        pieces.extend(split_piece(s["p"]))
    pieces = drop_retraced(pieces)
    pieces = smooth_merge(pieces)
    pieces = [orient(p) for p in pieces]
    pieces = join_pieces(pieces)
    pieces = split_down_then_left(pieces)
    pieces = join_pieces(pieces)
    pieces = split_at_stems(pieces, ch)
    pieces = repair_bars(pieces)
    pieces = trim_heads(pieces)
    return order_syllable(ch, pieces)


out, ref = {}, {"format": "tegaki-stroke-order", "version": 1, "name": "rokey-gungseo-rebuilt",
                "description": "Rebuilt stroke order/direction for 조선궁서체 (rules from the hand fix of 책).",
                "glyphs": {}}
for ch, g in data.items():
    if not (len(ch) == 1 and 0 <= ord(ch) - 0xAC00 < 11172):
        out[ch] = g
        continue
    if ch in manual:
        # hand-checked glyph: keep its order, take width from the nearest Tegaki point
        allp = [q for s in g["s"] for q in s["p"]]
        strokes = [[[x, y, min(allp, key=lambda q: (q[0] - x) ** 2 + (q[1] - y) ** 2)[2]] for x, y in st] for st in manual[ch]]
    else:
        strokes = rebuild(ch, g)
    tmpl = g["s"][0]
    out[ch] = {**g, "s": [{**tmpl, "p": [list(q) for q in s]} for s in strokes]}
    ref["glyphs"][ch] = [[[round(q[0], 1), round(q[1], 1)] for q in s] for s in strokes]

json.dump(out, open(OUT_DATA, "w", encoding="utf-8"), ensure_ascii=False)
json.dump(ref, open(OUT_REF, "w", encoding="utf-8"), ensure_ascii=False)
print("rebuilt", len(ref["glyphs"]))
