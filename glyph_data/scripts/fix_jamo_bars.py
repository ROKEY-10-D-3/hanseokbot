"""ㄷ·ㄹ·ㅌ을 정답 획으로 다시 자르기 (2026-12-13, data/jamo/answer_table.json: ㄷ = ㅡ·ㄴ, ㄹ = ㄱ·ㅡ·ㄴ, ㅌ = ㅡ·ㅡ·ㄴ).

usage: python3 scripts/fix_jamo_bars.py IN_glyphData.json outputs/<새 실행명>

글자마다 그 자모(초성 또는 받침, 겹자음 제외)에 속한 획을 위치로 고르고(jamo_answer._geo와 같은 방식), 획들의 점을 모아
가로 점(|dx| >= |dy|)의 높이를 가로대 수(ㄷ 2, ㄹ·ㅌ 3)로 묶어 가로대를 찾고, 가로대 사이의 세로 점으로 세로를 찾은 뒤
  ㄷ: [위 가로 →] [왼 세로 ↓ + 아래 가로 →]
  ㄹ: [위 가로 → + 오른 세로 ↓] [가운데 가로 →] [왼 세로 ↓ + 아래 가로 →]
  ㅌ: [위 가로 →] [가운데 가로 →] [왼 세로 ↓ + 아래 가로 →]
로 다시 만든다. 폭은 가장 가까운 원래 점의 폭. 다시 만든 글자는 (1) 그 자모가 정답표와 맞고 (2) 검사기 판정이 나빠지지 않고
(3) IoU가 IOU_DROP(0.006) 넘게 줄지 않을 때만 쓰고, 아니면 원래 글자를 둔다(이유를 fixes.json에 남김).
결과: OUT/glyphData_best.json(전체), OUT/glyphData_best_hangul.json, OUT/fixes.json, OUT/RUN.txt
"""
import hashlib, json, subprocess, sys
from datetime import datetime
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src')); sys.path.insert(0, str(ROOT / 'scripts'))
from gungseo_strokes.hangul import decompose, VERT, HORI, standard_strokes  # noqa: E402
from gungseo_strokes.checker import check_glyph, iou_metrics  # noqa: E402
from gungseo_strokes.smooth import resample, simplify, smooth_w  # noqa: E402
import jamo_answer as J  # noqa: E402

FONT = ROOT / 'data/chosun_gs/chosun.ttf'
# 글자 하나의 IoU 허용 감소(모양이 망가진 다시 자르기를 막는 안전장치). 획 순서·방향·개수를 먼저 맞춘다(사용자 결정 12/13):
# 0.006으로 줄이면 평균 IoU는 형상 기준(0.96008)을 넘지만 순서가 맞게 고쳐진 4자(룹 불 립 밖)를 버림.
IOU_DROP = 0.01
NBAR = {'ㄷ': 2, 'ㄹ': 3, 'ㅌ': 3, 'ㅂ': 2}
RANK = {'통과': 0, '검토': 1, '오류': 2}


def jamo_strokes(c, S, ticks=()):
    """Indices of the strokes of the initial and of the final consonant (same rule as jamo_answer._geo)."""
    pts = np.concatenate([np.asarray(p, float)[:, :2] for p in S]); lo = pts.min(0); sz = np.maximum(pts.max(0) - lo, 1)
    cen = [(np.asarray(p, float)[:, :2].mean(0) - lo) / sz for p in S]
    ini, vow, fin = decompose(c)
    F = [i for i in range(len(S)) if fin and cen[i][1] > 0.62]
    rest = [i for i in range(len(S)) if i not in F]
    if vow in VERT: I = [i for i in rest if cen[i][0] < 0.45]
    elif vow in HORI: I = [i for i in rest if cen[i][1] < 0.45]
    else: I = [i for i in rest if cen[i][0] < 0.5 and cen[i][1] < 0.45]
    vp = vowel_parts(S, vow) | set(ticks)
    if vow not in VERT:                     # + a piece that continues a consonant stroke a little lower (ㅌ bottom bar)
        A = [np.asarray(p, float)[:, :2] for p in S]
        for i in rest:
            if i in I or i in vp or cen[i][1] >= 0.55 or np.ptp(A[i][:, 1]) > np.ptp(A[i][:, 0]):
                continue                    # horizontal pieces only (a vertical one here is a vowel tick)
            if any(np.linalg.norm(A[j] - A[i][0], axis=1).min() < 40 for j in I):
                I.append(i)
        I.sort()
    return [i for i in I if i not in vp], [i for i in F if i not in vp]


def vowel_parts(S, vow):
    """Strokes that are clearly vowel parts, so they are not taken as the consonant: the long horizontal bar of
    ㅗㅛㅜㅠㅡ (>= 55 % of the glyph width) and the short vertical ticks touching it near the middle; a vowel pillar
    (vertical, >= 50 % of the glyph height, right half) and short horizontal ticks starting at it."""
    A = [np.asarray(p, float)[:, :2] for p in S]
    pts = np.concatenate(A); lo, hi = pts.min(0), pts.max(0); W, Hh = np.maximum(hi - lo, 1)
    box = [(a.min(0), a.max(0)) for a in A]
    out = set()
    bars = [i for i, (m, M) in enumerate(box) if M[0] - m[0] >= 0.55 * W and M[1] - m[1] < 0.25 * Hh]
    if vow in HORI or vow not in VERT:
        for b in bars:
            yb = A[b][:, 1].mean(); out.add(b)
            for i, (m, M) in enumerate(box):
                if i == b or M[0] - m[0] > 0.25 * W or M[1] - m[1] > 0.35 * Hh:
                    continue
                cx = (m[0] + M[0]) / 2
                touches = abs(M[1] - yb) < 60 or abs(m[1] - yb) < 60
                if touches and lo[0] + 0.3 * W < cx < lo[0] + 0.8 * W and M[1] - m[1] > M[0] - m[0]:
                    out.add(i)
    if vow in VERT or vow not in HORI:
        pil = [i for i, (m, M) in enumerate(box) if M[1] - m[1] >= 0.5 * Hh and (m[0] + M[0]) / 2 > lo[0] + 0.5 * W
               and M[0] - m[0] < 0.3 * W]
        for pp in pil:
            out.add(pp); xp = A[pp][:, 0].mean()
            for i, (m, M) in enumerate(box):
                if i != pp and M[0] - m[0] < 0.3 * W and M[1] - m[1] < 0.15 * Hh and abs(m[0] - xp) < 60:
                    out.add(i)
    return out


def _bin(P, axis, step=8.0):
    """Average points falling in the same `step` bin along axis (0 = x, 1 = y), sorted along it."""
    if len(P) == 0:
        return P
    k = np.floor(P[:, axis] / step)
    out = [P[k == v].mean(0) for v in np.unique(k)]
    return np.array(out)


def rebuild(jamo, strokes, ext=False, ink=None):
    """-> list of new strokes (arrays x, y, w) or None (shape not understood)."""
    P = []
    for p in strokes:
        a = resample(np.asarray(p, float), 5.0)
        if len(a) < 2:
            continue
        d = np.gradient(a[:, :2], axis=0)
        P.append(np.c_[a, d])
    if not P:
        return None
    P = np.vstack(P)
    if ink is not None:                     # only points on the font's ink (paths that jump across white are dropped)
        P = P[ink(P[:, :2])]
        if len(P) < 10:
            return None
    hor = np.abs(P[:, 3]) >= np.abs(P[:, 4])
    H, V = P[hor], P[~hor]
    if jamo == 'ㅂ':
        out = _bieup(H, V, [resample(np.asarray(q, float), 5.0) for q in strokes])
        return None if out is None else _finish(out)
    nb = NBAR[jamo]
    if len(H) < 6 * nb:
        return None
    lv = np.quantile(H[:, 1], np.linspace(0.1, 0.9, nb))           # k-means on bar heights
    for _ in range(20):
        lab = np.argmin(np.abs(H[:, 1:2] - lv[None]), 1)
        if any((lab == k).sum() < 6 for k in range(nb)):
            return None
        lv = np.array([H[lab == k, 1].mean() for k in range(nb)])
    order = np.argsort(lv); lv = lv[order]
    gap = np.diff(lv).min()
    if gap < 60:
        return None
    bars = []
    for k in range(nb):
        b = H[np.abs(H[:, 1] - lv[k]) < 0.45 * gap]
        b = _bin(b[:, :3], 0)
        if len(b) < 3 or b[-1, 0] - b[0, 0] < 60:
            return None
        bars.append(b)
    xmid = np.median(np.concatenate([b[:, 0] for b in bars]))

    def vert(y0, y1, side, x_at):
        """Vertical points between heights y0 and y1 on one side of the bars' middle and within 150 fu (x) of
        x_at (the bar end it hangs from), binned along y."""
        v = V[(V[:, 1] > y0) & (V[:, 1] < y1) & ((V[:, 0] > xmid) if side == 'R' else (V[:, 0] < xmid))
              & (np.abs(V[:, 0] - x_at) < 150)]
        if len(v):                          # one line only: drop points off the main x (hooks, jumps from other parts)
            v = v[np.abs(v[:, 0] - np.median(v[:, 0])) < 40]
        return _bin(v[:, :3], 1) if len(v) else np.zeros((0, 3))

    def join(a, b):
        """a then b with a straight piece between if they do not touch."""
        if len(a) == 0:
            return b
        if len(b) == 0:
            return a
        gapd = np.linalg.norm(a[-1, :2] - b[0, :2])
        if gapd > 10:
            n = int(gapd // 10)
            mid = np.array([a[-1] + (b[0] - a[-1]) * t for t in np.linspace(0, 1, n + 2)[1:-1]])
            return np.vstack([a, mid, b]) if len(mid) else np.vstack([a, b])
        return np.vstack([a, b])

    def hang(bar, v, y_end):
        """ㄱ: with ext, the ↓ reaches y_end (the middle bar's height), touching it."""
        if ext and y_end - v[-1, 1] > 15:
            v = np.vstack([v, [v[-1, 0], y_end, v[-1, 2]]])
        return join(bar, v)

    def foot(v, bar, y_start):
        """ㄴ: with ext, the ↓ starts at the height of the bar above it (touching it), then the bottom bar."""
        xl = np.median(v[-3:, 0])            # bottom bar starts at the ↓, not left of it (궁서체 ㄴ curls left)
        if (bar[:, 0] >= xl - 10).sum() >= 3:
            bar = bar[bar[:, 0] >= xl - 10]
        if len(v) > 1 and (v[:, 1] <= bar[0, 1] + 5).any():   # the ↓ ends where the bottom bar starts (no ← curl below it)
            v = v[v[:, 1] <= bar[0, 1] + 5]
        if ext and v[0, 1] - y_start > 15:
            v = np.vstack([[v[0, 0], y_start, v[0, 2]], v])
        return join(v, bar)

    top, bot = bars[0], bars[-1]
    if jamo == 'ㄹ':
        mid = bars[1]
        rv = vert(lv[0], lv[1], 'R', top[-1, 0]); lvv = vert(lv[1], lv[2], 'L', mid[0, 0])
        if len(rv) == 0:
            rv = np.array([[top[-1, 0], (lv[0] + lv[1]) / 2, top[-1, 2]]])
        if len(lvv) == 0:
            lvv = np.array([[mid[0, 0], (lv[1] + lv[2]) / 2, mid[0, 2]]])
        out = [hang(top, rv, lv[1]), mid, foot(lvv, bot, lv[1])]
    elif jamo == 'ㅌ':
        mid = bars[1]
        lvv = vert(lv[1], lv[2], 'L', mid[0, 0])
        if len(lvv) == 0:
            lvv = np.array([[mid[0, 0], (lv[1] + lv[2]) / 2, mid[0, 2]]])
        out = [top, mid, foot(lvv, bot, lv[1])]
    else:                                                         # ㄷ
        lvv = vert(lv[0] + 0.15 * gap, lv[1], 'L', top[0, 0])
        if len(lvv) == 0:
            lvv = np.array([[top[0, 0], (lv[0] + lv[1]) / 2, top[0, 2]]])
        out = [top, foot(lvv, bot, lv[0])]
    return _finish(out)


def _finish(out):
    res = []
    for a in out:
        a = resample(a, 10.0)
        a = smooth_w(a, slope=1.0)
        res.append(simplify(a))
    return res


def _head(v, strokes):
    """Prepend the stroke path that leads into the top of vertical v from above (궁서체 slanted head): of the stroke
    points within 25 fu of its top, the one from which the path climbs back the longest."""
    best = None
    for a in strokes:
        for k in np.flatnonzero(np.linalg.norm(a[:, :2] - v[0, :2], axis=1) < 25):
            for step in (-1, 1):             # the stroke may have been drawn down (head before) or up (head after)
                j = k
                while (0 <= j + step < len(a) and a[j + step, 1] < a[j, 1] + 2 and abs(a[j + step, 0] - v[0, 0]) < 150
                       and a[j + step, 1] < v[0, 1]):
                    j += step
                if best is None or abs(k - j) > best[0]:
                    best = (abs(k - j), a, j, k)
    if best is None or best[0] == 0:
        return v
    _, a, j, k = best
    hd = a[j:k, :3] if j < k else a[k + 1:j + 1, :3][::-1]
    return np.vstack([hd, v])


def _bieup(H, V, strokes=()):
    """ㅂ = [왼 세로 ↓] [오른 세로 ↓] [가운데 가로 →] [아래 가로 →] from horizontal (H) / vertical (V) points, or None."""
    if len(V) < 12 or len(H) < 12:
        return None
    cx = np.quantile(V[:, 0], [0.1, 0.9])                         # two vertical lines: k-means on x
    for _ in range(20):
        lab = np.argmin(np.abs(V[:, :1] - cx[None]), 1)
        if any((lab == k).sum() < 6 for k in range(2)):
            return None
        cx = np.array([np.median(V[lab == k, 0]) for k in range(2)])
    cx.sort()
    if cx[1] - cx[0] < 80:
        return None
    vs = []
    for k in range(2):
        v = V[np.abs(V[:, 0] - cx[k]) < 40]
        v = _bin(v[:, :3], 1)
        if len(v) < 3 or v[-1, 1] - v[0, 1] < 80:
            return None
        vs.append(v)
    top = min(vs[0][0, 1], vs[1][0, 1]); bot = max(vs[0][-1, 1], vs[1][-1, 1])
    h = H[(H[:, 1] > top + 0.25 * (bot - top)) & (H[:, 0] > cx[0] - 40) & (H[:, 0] < cx[1] + 80)]
    if len(h) < 12:
        return None
    lv = np.quantile(h[:, 1], [0.1, 0.9])                          # two bars: k-means on y
    for _ in range(20):
        lab = np.argmin(np.abs(h[:, 1:2] - lv[None]), 1)
        if any((lab == k).sum() < 6 for k in range(2)):
            return None
        lv = np.array([h[lab == k, 1].mean() for k in range(2)])
    lv.sort(); gap = lv[1] - lv[0]
    if gap < 60:
        return None
    bars = []
    for k in range(2):
        b = _bin(h[np.abs(h[:, 1] - lv[k]) < 0.45 * gap][:, :3], 0)
        if len(b) < 3 or b[-1, 0] - b[0, 0] < 60:
            return None
        bars.append(b)
    head = H[H[:, 1] < lv[0] - 0.3 * gap]                          # stroke heads above the middle bar are slanted
    vs = []
    for k in range(2):
        v = np.vstack([V, head])
        v = v[(np.abs(v[:, 0] - cx[k]) < 45) & (v[:, 1] <= lv[1] + 0.45 * gap)]   # ends at the bottom bar
        v = _bin(v[:, :3], 1)
        if len(v) < 3:
            return None
        vs.append(_head(v, strokes))
    return [vs[0], vs[1], bars[0], bars[1]]


_FONT = {}


def ink_lookup(c, step=2.0, grow=3):
    """-> f(points xy) -> bool array: point lies on the glyph's ink (font outline, grown by `grow` px of `step` fu)."""
    from fontTools.ttLib import TTFont
    from hangeul_audit.geometry import glyph_bounds, make_grid, target_mask
    if 'gs' not in _FONT:
        f = TTFont(FONT); _FONT['gs'] = f.getGlyphSet(); _FONT['cm'] = f.getBestCmap()
    gs, cm = _FONT['gs'], _FONT['cm']; name = cm[ord(c)]
    grid = make_grid(glyph_bounds(gs, name), [np.zeros((1, 3))], step)
    m = target_mask(gs, name, grid)
    for _ in range(grow):                   # dilate
        m = m | np.roll(m, 1, 0) | np.roll(m, -1, 0) | np.roll(m, 1, 1) | np.roll(m, -1, 1)

    def f(xy):
        ix = np.floor((xy[:, 0] - grid.x0) / grid.step).astype(int); iy = np.floor((xy[:, 1] - grid.y0) / grid.step).astype(int)
        ok = (ix >= 0) & (iy >= 0) & (ix < grid.width) & (iy < grid.height)
        out = np.zeros(len(xy), bool); out[ok] = m[iy[ok], ix[ok]]
        return out
    return f


def _tidy(a):
    """A cut piece, spaced like the other strokes (10 fu, then simplified)."""
    return simplify(resample(a, 10.0))


def split_ticks(S, vow):
    """Cut off a vowel tick (ㅗㅛㅜ…) drawn in one go with the consonant: a short mostly-vertical tail (80-300 fu)
    after a turn of >= 40 deg, fairly straight and starting along its chord, ending within 60 fu of the vowel's long horizontal bar. -> (new stroke list, indices of the cut-off ticks)."""
    if vow not in HORI and vow in VERT:
        return S, set()
    A = [np.asarray(p, float) for p in S]
    pts = np.concatenate([a[:, :2] for a in A]); lo, hi = pts.min(0), pts.max(0); W, Hh = np.maximum(hi - lo, 1)
    bars = [a for a in A if np.ptp(a[:, 0]) >= 0.55 * W and np.ptp(a[:, 1]) < 0.25 * Hh]
    if not bars:
        return S, set()
    ybar = [b[:, 1].mean() for b in bars]
    out, ticks = [], set()
    for a in A:
        if any(a is b for b in bars) or len(a) < 2:
            out.append(a); continue
        r = resample(a, 5.0); best = None
        for m in (4, 8):                    # corners over 20 fu either side; if none, 40 fu (궁서체 corners are rounded)
            for k in range(m, len(r) - m):
                u = r[k] - r[k - m]; v = r[k + m] - r[k]
                nu, nv = np.linalg.norm(u[:2]), np.linalg.norm(v[:2])
                if nu < 1 or nv < 1:
                    continue
                ang = np.degrees(np.arccos(np.clip(np.dot(u[:2], v[:2]) / nu / nv, -1, 1)))
                tail = r[k:]; L = np.linalg.norm(np.diff(tail[:, :2], axis=0), axis=1).sum()
                head = np.linalg.norm(np.diff(r[:k + 1, :2], axis=0), axis=1).sum()
                d = tail[-1, :2] - tail[0, :2]
                nd = np.linalg.norm(d)
                dev = np.abs(np.cross(d, tail[:, :2] - tail[0, :2])).max() / max(nd, 1)   # tick is nearly straight
                q = tail[max(1, int(0.3 * len(tail))), :2] - tail[0, :2]               # its first 30 % goes along its chord
                c0 = np.dot(q, d) / max(np.linalg.norm(q), 1) / max(nd, 1)
                if (ang >= 40 and dev < 0.25 * L and c0 > np.cos(np.radians(30)) and 80 <= L <= 300 and head >= 100
                        and abs(d[1]) > abs(d[0]) and min(abs(tail[-1, 1] - y) for y in ybar) < 60) \
                        and (best is None or ang > best[0]):
                    best = (ang, k)
            if best is not None:
                break
        if best is None:
            out.append(a); continue
        k = best[1]; out += [_tidy(r[:k + 1]), _tidy(r[k:])]; ticks.add(len(out) - 1)
    for t in sorted(ticks):                 # ㅛㅠ: ticks go left to right, so move a cut-off right tick after a
        n = t + 1                           # following tick that lies left of it
        while (n < len(out) and n not in ticks and np.ptp(out[n][:, 1]) > np.ptp(out[n][:, 0])
               and np.ptp(out[n][:, 1]) < 0.35 * Hh and out[n][:, 0].mean() < out[t][:, 0].mean()):
            n += 1
        if n > t + 1:
            out.insert(n - 1, out.pop(t)); ticks = (ticks - {t}) | {n - 1}
    return out, ticks


def split_pillar(S, vow, fin):
    """For ㅏㅐㅑ… : (a) cut the pillar where a 받침 bar meets it from the left (the pillar ran on into the 받침),
    (b) cut a horizontal stroke where it crosses the pillar and goes on 60-250 fu (the ㅏ tick drawn with the
    consonant). The tick is put right after the pillar. -> (new stroke list, indices of the vowel pieces)."""
    if vow not in VERT:
        return S, set()
    A = [np.asarray(p, float) for p in S]
    pts = np.concatenate([a[:, :2] for a in A]); lo, hi = pts.min(0), pts.max(0); W, Hh = np.maximum(hi - lo, 1)
    pil = [i for i, a in enumerate(A) if np.ptp(a[:, 1]) >= 0.5 * Hh and a[0, 0] > lo[0] + 0.5 * W]
    if len(pil) != 1:
        return S, set()
    pi = pil[0]; P = resample(A[pi], 5.0)
    top = P[P[:, 1] < P[0, 1] + 0.4 * np.ptp(P[:, 1])]; xp = np.median(top[:, 0])
    pieces = {}; tick_of = None
    if fin:                                                   # (a)
        for i, a in enumerate(A):
            if i == pi or np.ptp(a[:, 0]) < 150 or np.ptp(a[:, 0]) < 2 * np.ptp(a[:, 1]):
                continue
            end = a[np.argmax(a[:, 0]), :2]; dd = np.linalg.norm(P[:, :2] - end, axis=1); k = int(np.argmin(dd))
            if dd[k] < 40 and P[k, 1] > P[0, 1] + 0.5 * np.ptp(P[:, 1]) and len(P) - k > 16:
                pieces[pi] = [_tidy(P[:k + 1]), _tidy(P[k:])]; break
    for i, a in enumerate(A):                                 # (b)
        if i == pi or tick_of is not None:
            continue
        r = resample(a, 5.0)
        if r[0, 0] > xp - 60 or r[-1, 0] - xp < 60 or r[-1, 0] - xp > 250:
            continue
        k = int(np.argmax(r[:, 0] > xp))
        t = r[k:]
        if (t[:, 0] > xp - 10).all() and np.ptp(t[:, 1]) < 0.5 * np.ptp(t[:, 0]) and k > 10:
            pieces[i] = [_tidy(r[:k + 1]), _tidy(r[k:])]; tick_of = (i, 1)
    out, vp = [], set()
    tick = pieces[tick_of[0]][1] if tick_of else None
    for i, a in enumerate(A):
        for n, q in enumerate(pieces.get(i, [a])):
            if tick_of and (i, n) == tick_of:
                continue
            out.append(q)
            if i == pi and n == 0:
                vp.add(len(out) - 1)
                if tick is not None:
                    out.append(tick); vp.add(len(out) - 1)
    return out, vp


def fix_glyph(c, g, ext=False, ink=None):
    """-> (new glyph or None, [(position, jamo)] rebuilt)."""
    ini, vow, fin = decompose(c)
    S, ticks = split_ticks([s['p'] for s in g['s']], vow)
    if not ticks:
        S, ticks = split_pillar(S, vow, fin)
    I, F = jamo_strokes(c, S, ticks)
    todo = [(idx, j, pos) for idx, j, pos in ((I, ini, '초성'), (F, fin, '받침')) if j in NBAR and idx]
    if not todo:
        return None, []
    new = [np.asarray(p, float) for p in S]; done = []
    repl = {}
    for idx, j, pos in todo:
        r = rebuild(j, [S[i] for i in idx], ext, ink(c) if ink else None)
        if r is None:
            continue
        repl[min(idx)] = (idx, r); done.append((pos, j, r))
    if not repl:
        return None, []
    out, skip = [], set()
    for k in sorted(repl):
        skip |= set(repl[k][0])
    for i in range(len(new)):
        if i in repl:
            out += repl[i][1]
        if i not in skip:
            out.append(new[i])
    return {**g, 's': [{'p': [[round(float(v), 1) for v in q] for q in a]} for a in out]}, done


# 자동 규칙으로 못 푸는 글자: 좌표(1000/em, smooth_v9 기준)로 적은 편집. 점은 가장 가까운 점(6 fu 안)으로 찾는다.
#   cut A B   : A까지 한 획, B부터 다른 획 (사이 되짚기는 버림)
#   head A    : A가 있는 획을 A에서 시작 (앞의 되짚기 버림)
#   join A B  : A에서 끝나는 획 뒤에 B에서 시작하는 획을 이음
#   order [..]: 획을 시작점 목록 순서로
MANUAL = {
    '됐': [('cut', (553, -330), (560, -464)),        # ㅐ 왼 기둥을 내려갔다 120 fu 되짚어 올라와 곁획 → 기둥 / 곁획
           ('cut', (545, -353), (553, -325)),        # ㅗ 가로 끝이 꺾여 ㅐ 왼 기둥 아래(−325→−249)까지 → 떼어
           ('join', (553, -330), (553, -325)),       #   기둥 끝에 이음
           ('head', (311, -239)),                    # 왼 ㅅ 삐침이 가운데서 위로 올라갔다 되돌아옴(180 fu) → 위 끝에서 시작
           ('join', (658, -168), (632, -114)),       # 오른 ㅅ 삐침 머리 조각 + 삐침 (왼 ㅅ과 같은 모양)
           ('order', [(127, -643), (184, -617), (208, -494), (69, -328), (437, -770), (560, -464), (595, -815),
                      (311, -239), (395, -126), (591, -255), (658, -168)])],   # ㄷ, ㅗ, ㅐ, ㅆ
}


def manual_edit(g, ops):
    """-> glyph after the MANUAL operations, or None if an anchor point is not found."""
    S = [np.asarray(q['p'], float) for q in g['s']]

    def find(pt, where='any', after=None):
        best = None
        for i, a in enumerate(S):
            ks = {'any': range(len(a)), 'start': [0], 'end': [len(a) - 1]}[where]
            if after is not None:                # B of a cut: later on the same stroke as A
                ks = range(after[1] + 1, len(a)) if i == after[0] else []
            for k in ks:
                dd = np.hypot(*(a[k, :2] - pt))
                if dd < 6 and (best is None or dd < best[0]):
                    best = (dd, i, k)
        return None if best is None else best[1:]
    for op in ops:
        if op[0] == 'cut':
            f1 = find(op[1]); f2 = find(op[2], after=f1) if f1 else None
            if not f1 or not f2:
                return None
            i = f1[0]; a = S[i]; S[i:i + 1] = [a[:f1[1] + 1], a[f2[1]:]]
        elif op[0] == 'head':
            f = find(op[1])
            if not f:
                return None
            S[f[0]] = S[f[0]][f[1]:]
        elif op[0] == 'join':
            f1, f2 = find(op[1], 'end'), find(op[2], 'start')
            if not f1 or not f2 or f1[0] == f2[0]:
                return None
            S[f1[0]] = np.vstack([S[f1[0]], S[f2[0]]]); del S[f2[0]]
        elif op[0] == 'order':
            idx = [find(pt, 'start') for pt in op[1]]
            if None in idx or sorted(i for i, _ in idx) != list(range(len(S))):
                return None
            S = [S[i] for i, _ in idx]
    return {**g, 's': [{'p': [[round(float(v), 1) for v in q] for q in a]} for a in S]}


def main():
    src, outd = Path(sys.argv[1]), Path(sys.argv[2])
    if outd.exists():
        sys.exit(f'{outd} 이미 있음 — 새 실행명을 쓰세요')
    d = json.loads(src.read_text())
    table = json.loads(J.TABLE.read_text()); ans, ent = J.expand(table)
    han = [c for c in d if len(c) == 1 and '가' <= c <= '힣']
    res = dict(d); log = {}
    def gate(c, g2, done):
        _, pc, _ = J.check({c: g2}, table)
        _, pc0, _ = J.check({c: d[c]}, table)
        want = {(pos, j) for pos, j, _ in done}
        sel = lambda x: (('받침' if x[1] == '받침' else '초성'), x[0]) in want
        was = all(x[2] for x in pc0[c] if sel(x))
        # the rebuilt consonant matches the answer: as the scorer splits the glyph, or (if another jamo has the
        # wrong stroke count, so the scorer falls back to splitting by position) the rebuilt strokes themselves
        okj = all(x[2] for x in pc[c] if sel(x)) or all(J.match([a.tolist() for a in r], ans[j])[0] for _, j, r in done)
        s0 = check_glyph(c, d[c], standard_strokes(c), None)[0]; s1 = check_glyph(c, g2, standard_strokes(c), None)[0]
        io = iou_metrics([c], {c: d[c]}, FONT)[c][0]; io2 = iou_metrics([c], {c: g2}, FONT)[c][0]
        rec = {'jamo': [f'{j}({p})' for p, j, _ in done], 'before': [s0, round(io, 4), was], 'after': [s1, round(io2, 4), okj]}
        if was:
            rec['use'] = False; rec['why'] = '원래도 정답과 같음'
        elif not okj:
            rec['use'] = False; rec['why'] = '다시 자른 것도 정답과 다름: ' + ' / '.join(f'{x[0]} {x[3]}' for x in pc[c])
        elif RANK[s1] > RANK[s0]:
            rec['use'] = False; rec['why'] = f'검사기 {s0}→{s1}: ' + '; '.join(check_glyph(c, g2, standard_strokes(c), None)[1])
        elif io2 < io - IOU_DROP:
            rec['use'] = False; rec['why'] = f'IoU {io:.3f}→{io2:.3f}'
        else:
            rec['use'] = True
        return rec

    for c in han:
        for ext in (False, True):          # first the bars as found; then with the joins pulled to the bars
            g2, done = fix_glyph(c, d[c], ext, ink_lookup)
            if g2 is None:
                break
            rec = gate(c, g2, done); rec['ext'] = ext
            if rec['use'] or rec['why'] == '원래도 정답과 같음':
                break
        if g2 is None:
            continue
        if rec['use']:
            res[c] = g2
        log[c] = rec
    for c, ops in MANUAL.items():         # hand edits: kept only if every jamo matches, verdict and IoU not worse
        g0 = res[c]; g2 = manual_edit(g0, ops)
        if g2 is None:
            log[c] = {'manual': True, 'use': False, 'why': '편집 좌표를 못 찾음'}; continue
        _, pc, _ = J.check({c: g2}, table)
        s0 = check_glyph(c, g0, standard_strokes(c), None)[0]; s1 = check_glyph(c, g2, standard_strokes(c), None)[0]
        io = iou_metrics([c], {c: g0}, FONT)[c][0]; io2 = iou_metrics([c], {c: g2}, FONT)[c][0]
        ok = all(x[2] for x in pc[c])
        rec = {'manual': True, 'jamo': [x[0] for x in pc[c]], 'before': [s0, round(io, 4)], 'after': [s1, round(io2, 4), ok]}
        rec['use'] = ok and RANK[s1] <= RANK[s0] and io2 >= io - IOU_DROP
        if not rec['use']:
            rec['why'] = f'수동 편집 관문: 판정 {s0}→{s1}, IoU {io:.3f}→{io2:.3f}, ' + ' / '.join(f'{x[0]} {x[3]}' for x in pc[c])
        else:
            res[c] = g2
        log[c] = rec
    outd.mkdir(parents=True)
    (outd / 'glyphData_best.json').write_text(json.dumps(res, ensure_ascii=False))
    (outd / 'glyphData_best_hangul.json').write_text(json.dumps({c: res[c] for c in han}, ensure_ascii=False))
    (outd / 'fixes.json').write_text(json.dumps(log, ensure_ascii=False, indent=1))
    sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()[:16]
    commit = subprocess.run(['git', 'rev-parse', '--short', 'HEAD'], capture_output=True, text=True, cwd=ROOT).stdout.strip()
    used = [c for c, r in log.items() if r['use']]
    (outd / 'RUN.txt').write_text(
        f'실행: {outd.name} ({datetime.now():%Y-%m-%d %H:%M}, 커밋 {commit})\n입력: {src} sha256 {sha(src)}…\n'
        f'명령: python3 scripts/fix_jamo_bars.py {src} {outd}\n'
        f'설정: ㄷㄹㅌ 가로대 k-means(2/3), 띠 0.45×간격, 8 fu 묶음, 폰트 먹 밖 점 뺌, 세로는 중앙 x ±40, ㄴ 왼쪽 말림 자름, '
        f'모음 곁획·기둥 떼기(split_ticks·split_pillar), ㅂ(세로 2·가로 2, 비스듬한 머리 붙임), 수동 편집 MANUAL(됐), 관문 = 정답 일치(채점 분할 또는 다시 자른 획)·판정 안 나빠짐·IoU −{IOU_DROP} 이내\n'
        f'출력: glyphData_best.json sha256 {sha(outd / "glyphData_best.json")}… 고친 글자 {len(used)}: {"".join(used)}\n')
    print(f'{outd}: 시도 {len(log)}자, 고침 {len(used)}자 {"".join(used)}')
    for c, r in log.items():
        if not r['use'] and r['why'] != '원래도 정답과 같음':
            print(' 못 고침', c, r['why'][:120])


if __name__ == '__main__':
    main()
