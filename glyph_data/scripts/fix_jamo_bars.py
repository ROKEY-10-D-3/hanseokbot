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
import hashlib, json, re, subprocess, sys
from datetime import datetime
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src')); sys.path.insert(0, str(ROOT / 'scripts'))
from gungseo_strokes.hangul import decompose, PAIRS, VERT, HORI, standard_strokes  # noqa: E402
from gungseo_strokes.checker import check_glyph, iou_metrics, pillar_crossings, pillars  # noqa: E402
from gungseo_strokes.smooth import resample, simplify, smooth_w  # noqa: E402
import jamo_answer as J  # noqa: E402

FONT = ROOT / 'data/chosun_gs/chosun.ttf'
# 글자 하나의 IoU 허용 감소(모양이 망가진 다시 자르기를 막는 안전장치). 획 순서·방향·개수를 먼저 맞춘다(사용자 결정 12/13):
# 0.006으로 줄이면 평균 IoU는 형상 기준(0.96008)을 넘지만 순서가 맞게 고쳐진 4자(룹 불 립 밖)를 버림.
IOU_DROP = 0.01
NBAR = {'ㄲ': 0, 'ㄸ': 0, 'ㅃ': 0, 'ㅉ': 0, 'ㅄ': 0, 'ㄶ': 0, 'ㄻ': 0, 'ㄼ': 0, 'ㄳ': 0, 'ㄵ': 0, 'ㄺ': 0, 'ㄽ': 0, 'ㄾ': 0, 'ㅀ': 0, 'ㅁ': 2, 'ㅎ': 1, 'ㅅ': 0, 'ㅈ': 1, 'ㅊ': 1, 'ㄷ': 2, 'ㄹ': 3, 'ㅌ': 3, 'ㅂ': 2}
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
    if F:                                   # + a short piece just above the 받침 that touches it (head of its stroke)
        A = [np.asarray(p, float)[:, :2] for p in S]
        for i in range(len(S)):
            L = np.linalg.norm(np.diff(A[i], axis=0), axis=1).sum() if len(A[i]) > 1 else 0
            if (i not in F and i not in vp and L < 200 and cen[i][1] > 0.55
                    and any(np.linalg.norm(A[j] - A[i][-1], axis=1).min() < 30 for j in F)):
                F.append(i)
        F.sort()
    if vow in VERT and vp:                  # + strokes wholly left of the vowel pillar (ㅂ 오른 세로 sits near the middle)
        A = [np.asarray(p, float)[:, :2] for p in S]
        pil = max(vp, key=lambda i: np.ptp(A[i][:, 1]))
        if np.ptp(A[pil][:, 1]) > 0.4 * sz[1]:
            xp = np.median(A[pil][:, 0])
            I = sorted(set(I) | {i for i in rest if i not in vp and A[i][:, 0].max() < xp - 30
                                 and A[i][:, 1].mean() < A[pil][:, 1].max()})
    if vow not in VERT and I:               # + a diagonal piece starting on a consonant stroke (ㅊ 파임 reaching right)
        A = [np.asarray(p, float)[:, :2] for p in S]
        for i in rest:
            if i in I or i in vp or cen[i][1] >= 0.45 or np.ptp(A[i][:, 1]) < 0.3 * np.ptp(A[i][:, 0]):
                continue
            if any(np.linalg.norm(resample(np.asarray(S[j], float), 5.0)[:, :2] - A[i][0], axis=1).min() < 50 for j in I if len(A[j]) > 1):
                I.append(i)
        I.sort()
    if vow not in VERT:                     # + a piece that continues a consonant stroke a little lower (ㅌ bottom bar)
        A = [np.asarray(p, float)[:, :2] for p in S]
        for i in rest:
            if i in I or i in vp or cen[i][1] >= 0.55 or np.ptp(A[i][:, 1]) > np.ptp(A[i][:, 0]):
                continue                    # horizontal pieces only (a vertical one here is a vowel tick)
            if any(np.linalg.norm(A[j] - A[i][0], axis=1).min() < 40 for j in I):
                I.append(i)
        I.sort()
    if vow in ('ㅓ', 'ㅔ', 'ㅕ', 'ㅖ') and vp:   # a short bar whose right end is on the pillar is a vowel tick
        A = [np.asarray(p, float)[:, :2] for p in S]
        xps = [np.median(A[k][:, 0]) for k in vp if np.ptp(A[k][:, 1]) > 0.4 * sz[1]]
        for i in list(I):
            m, M = A[i].min(0), A[i].max(0)
            if (M[0] - m[0] > 2 * (M[1] - m[1]) and any(abs(M[0] - xp) < 40 for xp in xps)
                    and M[0] - m[0] < 0.3 * sz[0] and i != I[0]):
                vp = vp | {i}
    if ini == 'ㅎ':                         # its bar is often as long as a vowel bar: do not filter by vp
        H = _hieut_strokes(S, F, vp, vow)
        if H:
            return H, [i for i in F if i not in vp and i not in H]
    return [i for i in I if i not in vp], [i for i in F if i not in vp]


def _hieut_strokes(S, F, vp, vow):
    """ㅎ: the two top horizontal strokes (머리 점, 가로) + the strokes that start in the ring zone under the bar
    (x within the bar, y down to one bar length) with at least 40 % of their points there. A ring stroke that runs
    on into the vowel (궁서체 ㅇ → ㅗ 세로) has its centre pulled low, so the position rule misses it."""
    A = [np.asarray(p, float)[:, :2] for p in S]
    cand = [i for i in range(len(S)) if i not in F]
    flat = [i for i in cand if np.ptp(A[i][:, 0]) > max(40.0, 2 * np.ptp(A[i][:, 1]))]
    top = sorted(flat, key=lambda i: A[i][:, 1].mean())[:2]
    if len(top) < 2:
        return []
    top.sort(key=lambda i: A[i][:, 1].mean())
    bar = A[top[1]]; x0, x1 = bar[:, 0].min() - 30, bar[:, 0].max() + 30
    y0 = bar[:, 1].mean() + 10; y1 = bar[:, 1].mean() + np.ptp(bar[:, 0])
    inz = lambda q: (q[:, 0] > x0) & (q[:, 0] < x1) & (q[:, 1] > y0) & (q[:, 1] < y1)
    ring = [i for i in cand if i not in top and inz(A[i][:1])[0] and inz(A[i]).mean() >= 0.4
            and not (np.ptp(A[i][:, 0]) > 0.55 * (x1 - x0 - 60) and np.ptp(A[i][:, 1]) < 60)]
    return sorted(top + ring)


def vowel_parts(S, vow):
    """Strokes that are clearly vowel parts, so they are not taken as the consonant: the long horizontal bar of
    ㅗㅛㅜㅠㅡ (>= 55 % of the glyph width) and the short vertical ticks touching it near the middle; a vowel pillar
    (vertical, >= 50 % of the glyph height, right half) and short horizontal ticks starting at it."""
    A = [np.asarray(p, float)[:, :2] for p in S]
    pts = np.concatenate(A); lo, hi = pts.min(0), pts.max(0); W, Hh = np.maximum(hi - lo, 1)
    box = [(a.min(0), a.max(0)) for a in A]
    out = set()
    bars = [i for i, (m, M) in enumerate(box) if M[0] - m[0] >= 0.55 * W and M[1] - m[1] < 0.25 * Hh]
    if bars and vow not in VERT:            # one vowel bar: a wide stroke well above the widest one is the consonant's
        main = max(bars, key=lambda i: box[i][1][0] - box[i][0][0]); ym = A[main][:, 1].mean()
        bars = [i for i in bars if A[i][:, 1].mean() > ym - 60]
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


def _runs(a, min_run=60.0):
    """[(dir, i0, i1)] of a resampled stroke a: dir 0 → 1 ↓ 2 ← 3 ↑ (as jamo_answer.code), runs < min_run join
    the run before (or after, at the start)."""
    d = np.diff(a[:, :2], axis=0)
    k = np.where(np.abs(d[:, 0]) >= np.abs(d[:, 1]), np.where(d[:, 0] >= 0, 0, 2), np.where(d[:, 1] >= 0, 1, 3))
    L = np.linalg.norm(d, axis=1)
    R = []
    for i, v in enumerate(k):
        if R and R[-1][0] == v: R[-1][2] = i + 1; R[-1][3] += L[i]
        else: R.append([v, i, i + 1, L[i]])
    out = []
    for r in R:
        if r[3] >= min_run or not out:
            if out and out[-1][3] < min_run:             # a short first run goes into this one
                r = [r[0], out[-1][1], r[2], r[3] + out[-1][3]]; out.pop()
            if out and out[-1][0] == r[0]:
                out[-1][2] = r[2]; out[-1][3] += r[3]
            else:
                out.append(list(r))
        else:
            out[-1][2] = r[2]; out[-1][3] += r[3]
    return [(v, i0, i1) for v, i0, i1, _ in out]


def _corner_pieces(strokes, W_frac=0.45):
    """Cut each stroke at ↓→ and ↓← corners (and at →↓ after a bar longer than W_frac of the jamo width), turn
    ← bars round, and fold short pieces that only go over another piece again into it."""
    A = [resample(np.asarray(p, float), 10.0) for p in strokes]
    A = [a for a in A if len(a) >= 2]
    if not A:
        return [], 1.0
    pts = np.vstack([a[:, :2] for a in A]); W = max(np.ptp(pts[:, 0]), 1.0)
    pieces = []
    for a in A:
        R = _runs(a); cut = [0]
        for (v0, _, e0), (v1, s1, _) in zip(R, R[1:]):
            long_bar = v0 == 0 and np.ptp(a[cut[-1]:e0 + 1, 0]) > W_frac * W
            if (v0 == 1 and v1 in (0, 2)) or (v0 == 0 and v1 == 1 and long_bar):
                cut.append(s1)
        cut.append(len(a) - 1)
        pieces += [a[i:j + 1] for i, j in zip(cut, cut[1:]) if j > i]
    # a bar drawn right→left (the tail of a ↓← corner) is the same ink drawn the answer's way round
    pieces = [q[::-1] if J.code(q) == '←' else q for q in pieces]
    return _merge_overlaps(_fold_duplicates(pieces)), W


def _merge_overlaps(pieces):
    """Two vertical pieces where one starts on the other's path (within half its width) and goes on lower are one
    vertical written twice (궁서체 두꺼운 세로): keep the first up to that point, then the second."""
    P = list(pieces)
    isv = lambda q: J.code(q).endswith('↓') and np.ptp(q[:, 1]) > np.ptp(q[:, 0])
    k = 0
    while k < len(P):
        b = P[k]; hit = None
        if isv(b):
            for j, a in enumerate(P):
                if j == k or not isv(a):
                    continue
                d = np.linalg.norm(a[:, :2] - b[0, :2], axis=1); i = int(np.argmin(d))
                if d[i] < max(20.0, 0.5 * a[i, 2]) and 0 < i < len(a) - 1 and b[-1, 1] > a[-1, 1] + 20:
                    hit = (j, i); break
        if hit is None:
            k += 1; continue
        j, i = hit; P[j] = np.vstack([P[j][:i], b]); del P[k]
    return P


def _ellipse(P):
    """Axis-aligned ellipse ((cx, cy), (rx, ry)) through most of the points P: least squares on
    a x² + b y² + c x + d y = 1, refitted on the 75 % of points closest to it, 6 times (drops tails)."""
    m = P.mean(0); s = max(np.ptp(P, 0).max(), 1.0); Q = (P - m) / s
    keep = np.ones(len(Q), bool)
    for _ in range(6):
        X = np.c_[Q[keep] ** 2, Q[keep]]
        if len(X) < 10:
            return None
        a, b, c, d = np.linalg.lstsq(X, np.ones(len(X)), rcond=None)[0]
        if a <= 0 or b <= 0:
            return None
        cx, cy = -c / (2 * a), -d / (2 * b); k = 1 + a * cx ** 2 + b * cy ** 2
        rx, ry = np.sqrt(k / a), np.sqrt(k / b)
        res = np.abs(np.hypot((Q[:, 0] - cx) / rx, (Q[:, 1] - cy) / ry) - 1)
        keep = res <= np.quantile(res, 0.75)
    cx, cy = m + s * np.array([cx, cy]); rx, ry = s * rx, s * ry
    return ((cx, cy), (rx, ry)) if min(rx, ry) > 25 and max(rx, ry) < 4 * min(rx, ry) else None


def _straight_tail(a, min_len=60.0):
    """Index where the downward run at the end of stroke a starts (or None): going back from the end while the
    direction stays 35°..145° (down); the ring's bottom, drawn sideways, stops it."""
    if len(a) < 4:
        return None
    d = a[2:, :2] - a[:-2, :2]                 # 2-step directions (less noise)
    ang = np.degrees(np.arctan2(d[:, 1], d[:, 0]))
    k = len(d) - 1
    while k >= 0 and 35 <= ang[k] <= 145:
        k -= 1
    k += 1
    t = a[k:]
    L = np.linalg.norm(np.diff(t[:, :2], axis=0), axis=1).sum() if len(t) > 1 else 0
    return k if L > min_len and k > 3 and t[-1, 1] - t[0, 1] > 0.7 * L else None


def _hieut(strokes):
    """ㅎ = [머리 점, 가로, ㅇ] + tails. The two top horizontal strokes stay as they are. The ㅇ is drawn again from
    the points of the other strokes that lie on its circle, ordered counter-clockwise from the top (10° bins); runs
    of those strokes that leave the circle (궁서체: the ㅇ runs on into ㅗ's vertical) come back as extra strokes."""
    A = [resample(np.asarray(p, float), 5.0) for p in strokes]
    A = [a for a in A if len(a) >= 2]
    hz = [i for i in sorted(range(len(A)), key=lambda i: A[i][:, 1].mean())[:2]
          if np.ptp(A[i][:, 0]) > 2 * np.ptp(A[i][:, 1])]
    if len(hz) != 2:
        return None
    rest = [A[i] for i in range(len(A)) if i not in hz]
    if not rest:
        return None
    cut = [_straight_tail(a) for a in rest]  # a downward end run > 60 fu = tail into the vowel ...
    body = [a if k is None else a[:k + 1] for a, k in zip(rest, cut)]
    ybot = np.vstack(body)[:, 1].max()
    body, tails = [], []
    for a, k in zip(rest, cut):              # ... if it ends below the ring's bottom
        if k is not None and a[-1, 1] > ybot + 30:
            tails.append(a[k:]); a = a[:k + 1]
        body.append(a)
    P = np.vstack(body)[:, :2]
    lo, hi = P.min(0), P.max(0); cx, cy = (lo + hi) / 2; rx, ry = np.maximum((hi - lo) / 2, 1.0)
    if min(rx, ry) < 25:
        return None
    rho = lambda q: np.hypot((q[:, 0] - cx) / rx, (q[:, 1] - cy) / ry)
    phi = lambda q: np.mod(-90.0 - np.degrees(np.arctan2((q[:, 1] - cy) / ry, (q[:, 0] - cx) / rx)), 360.0)
    ring = [a[np.abs(rho(a) - 1) < 0.45] for a in body]
    R = np.vstack(ring); f = phi(R); b = (f // 10).astype(int)
    if len(set(b)) < 30:                     # the ring must go (nearly) all round
        return None
    loop = np.array([R[b == k].mean(0) for k in range(36) if (b == k).any()])
    loop = np.vstack([loop, loop[:1]])
    tails = [t[::-1] if J.code(t) == '←' else t for t in tails]
    return [A[hz[0]], A[hz[1]], loop] + tails


DIAG_DEBUG = False


def _sharp_cuts(a, win=25.0, min_ang=55.0):
    """Indices where a resampled (5 fu) stroke turns by more than min_ang degrees, measured between the chords
    win fu before and after the point (local maxima, at least 30 fu apart and 25 fu from the ends)."""
    n = len(a); k = max(2, int(round(win / 5.0)))
    if n < 2 * k + 1:
        return []
    ang = np.zeros(n)
    for i in range(k, n - k):
        u = a[i, :2] - a[i - k, :2]; v = a[i + k, :2] - a[i, :2]
        nu, nv = np.linalg.norm(u), np.linalg.norm(v)
        if nu > 1e-6 and nv > 1e-6:
            ang[i] = np.degrees(np.arccos(np.clip(u @ v / (nu * nv), -1, 1)))
    cuts = []
    m = int(np.argmin(a[:, 1]))                # ∧ apex: the path climbs at least 40 fu to it and falls 40 fu after
    if 5 <= m <= n - 6 and a[:m, 1].max() - a[m, 1] > 40 and a[m:, 1].max() - a[m, 1] > 40:
        cuts.append(m)
    for i in np.argsort(-ang):
        if ang[i] < min_ang:
            break
        if i < 5 or i > n - 6 or any(abs(i - j) < 6 for j in cuts):
            continue
        cuts.append(int(i))
    return sorted(cuts)


def _diag_split(jamo, strokes):
    """See _diag_split1: tried with sharp turns from 55°, then from 45° (a 삐침 that bends back on itself)."""
    for ang in (55.0, 45.0):
        r = _diag_split1(jamo, strokes, ang)
        if r is not None and J.match([q.tolist() for q in r], DIAG_ANS[jamo])[0]:
            return r
    return None


DIAG_ANS = {j: J.expand(json.loads(J.TABLE.read_text()))[0][j] for j in ('ㅅ', 'ㅈ', 'ㅊ')}


def _diag_split1(jamo, strokes, min_ang):
    """ㅅ = [삐침 ↙, 파임 ↘], ㅈ = [가로, 삐침, 파임], ㅊ = [머리 점, 가로, 삐침, 파임] from the original strokes:
    cut at sharp turns (∧ apex of a ㅅ drawn in one go, the 7 of a 가로 that turns back into the 삐침, the 삐침–파임
    junction), turn every piece to run downward (bars left→right), join the 삐침 pieces end to start, then order as the
    answer. The ink is kept. None unless the pieces read as the answer."""
    A = [resample(np.asarray(p, float), 5.0) for p in strokes]
    A = [a for a in A if len(a) >= 2]
    if not A:
        return None
    L = lambda q: float(np.linalg.norm(np.diff(q[:, :2], axis=0), axis=1).sum()) if len(q) > 1 else 0.0
    pieces = []
    for a in A:
        cut = [0] + _sharp_cuts(a, min_ang=min_ang) + [len(a) - 1]
        pieces += [a[i:j + 1] for i, j in zip(cut, cut[1:]) if j > i]
    pieces = [q for q in pieces if L(q) > 45]   # hooks at the ends of a cut go
    out = []
    for q in pieces:                          # run downward; bars left→right (a bar rises at most 1:4 — a piece that
        dx, dy = q[-1, :2] - q[0, :2]         # climbs more steeply to the right is a 삐침 drawn from its tail)
        hz = abs(dy) < 0.25 * abs(dx) or (abs(dy) < 0.5 * abs(dx) and dy > 0)
        if (hz and dx < 0) or (not hz and dy < 0):
            q = q[::-1]
        out.append(q)
    pieces = _fold_duplicates(out)            # a piece going over another one again (되짚기) only adds width
    if not pieces:
        return None
    dot = None
    if jamo == 'ㅊ':                          # the head dot: the highest short piece
        i = min(range(len(pieces)), key=lambda i: pieces[i][:, 1].mean())
        if L(pieces[i]) < 260:
            dot = pieces.pop(i)
        else:
            return None
    cls = []
    for q in pieces:
        dx, dy = q[-1, :2] - q[0, :2]
        if abs(dy) < 0.25 * abs(dx) or (abs(dy) < 0.5 * abs(dx) and dy > 0 and dx > 0 and jamo != 'ㅅ'
                                         and q[:, 1].mean() < min(p[:, 1].mean() for p in pieces) + 30):
            cls.append('H')
        elif abs(dx) < 0.35 * dy:
            cls.append('V')
        else:
            cls.append('L' if dx < 0 else 'R')
    if DIAG_DEBUG:
        print('  pieces', [(c_, J.code(q), tuple(q[0, :2].astype(int)), tuple(q[-1, :2].astype(int))) for q, c_ in zip(pieces, cls)])
    H = [q for q, c in zip(pieces, cls) if c == 'H']
    nh = {'ㅅ': 0, 'ㅈ': 1, 'ㅊ': 1}[jamo]
    if len(H) != nh:
        return None
    rest = [(q, c) for q, c in zip(pieces, cls) if c != 'H']
    # 삐침 = chain of L / V pieces joined end to start (top to bottom); 파임 = the R piece(s) (also joined)
    def chain(qs):
        qs = sorted(qs, key=lambda q: q[0, 1])
        outq = qs[0]
        for q in qs[1:]:
            if np.linalg.norm(outq[-1, :2] - q[0, :2]) > 40:
                return None
            outq = np.vstack([outq, q[1:]])
        return outq
    Ls = [q for q, c in rest if c in 'LV']; Rs = [q for q, c in rest if c == 'R']
    if not Ls or not Rs:
        return None
    if not any(c == 'L' for _, c in rest):
        return None
    pp = chain(Ls); pa = chain(Rs)
    if pp is None or pa is None:
        # a V piece may instead be the head of the 파임 (junction drawn down first)
        return None
    res = ([dot] if dot is not None else []) + H + [pp, pa]
    return res


def _mieum_split(strokes):
    """ㅁ from the original strokes: [left vertical, ㄱ (top bar → right vertical), bottom bar]. Cut at ↓→ corners
    only; a vertical piece that starts where the ㄱ ends (or a top bar that ends where a right vertical starts) is
    joined to it. None unless the pieces read as the answer."""
    pieces, W = _corner_pieces(strokes, W_frac=9.0)      # keep →↓ (the ㄱ) whole
    if not pieces:
        return None
    L = lambda q: np.linalg.norm(np.diff(q[:, :2], axis=0), axis=1).sum()
    pieces = [q for q in pieces if L(q) > 25]
    near = lambda a, b: np.linalg.norm(a[-1, :2] - b[0, :2]) < 30
    joined = True
    while joined:                                         # join consecutive pieces of the ㄱ / right vertical
        joined = False
        for i, a in enumerate(pieces):
            for j, b in enumerate(pieces):
                if i != j and near(a, b) and J.code(b) == '↓' and J.code(a) in ('→', '→↓') \
                        and (J.code(a) == '→↓' or a[:, 1].mean() < b[:, 1].mean()):
                    pieces[i] = np.vstack([a, b[1:]]); del pieces[j]; joined = True; break
            if joined:
                break
    cs = [J.code(q) for q in pieces]
    giyeok = [q for q, c in zip(pieces, cs) if c == '→↓' and np.ptp(q[:, 0]) > 0.45 * W]
    rest = [q for q, c in zip(pieces, cs) if not (c == '→↓' and np.ptp(q[:, 0]) > 0.45 * W)]
    ver = [q for q in rest if J.code(q) in ('↓', '→↓')]
    bar = [q for q in rest if J.code(q) == '→']
    if len(giyeok) != 1 or len(ver) != 1 or len(bar) != 1 or len(rest) != 2:
        return None
    g, v, b = giyeok[0], ver[0], bar[0]
    if not (v[:, 0].mean() < g[:, 0].mean() and b[:, 1].mean() > g[:, 1].min() + 0.5 * np.ptp(g[:, 1])):
        return None
    return [v, g, b]


def _bieup_split(strokes):
    """ㅂ from the original strokes without redrawing: cut at corners (see _corner_pieces), then order as
    [left vertical, right vertical, middle bar, bottom bar]. None unless exactly 2 verticals and 2 bars come out."""
    pieces, W = _corner_pieces(strokes)
    if not pieces:
        return None
    ver, bar = [], []
    for q in pieces:
        dx, dy = q[-1, :2] - q[0, :2]
        if np.ptp(q[:, 1]) > 1.2 * np.ptp(q[:, 0]) and dy > 0:
            ver.append(q)
        elif np.ptp(q[:, 0]) > 1.2 * np.ptp(q[:, 1]) and dx > 0:
            bar.append(q)
        elif np.linalg.norm(np.diff(q[:, :2], axis=0), axis=1).sum() > 40:
            return None                         # a backward or slanted piece we do not understand
    if len(ver) != 2 or len(bar) != 2:
        return None
    ver.sort(key=lambda q: q[:, 0].mean()); bar.sort(key=lambda q: q[:, 1].mean())
    if ver[1][:, 0].mean() - ver[0][:, 0].mean() < 80 or bar[1][:, 1].mean() - bar[0][:, 1].mean() < 60:
        return None
    if [J.code(q) for q in ver + bar] not in ([v1, v2, '→', '→'] for v1 in ('↓', '→↓') for v2 in ('↓', '→↓')):
        return None                             # pieces must read as the answer (head → allowed on verticals)
    return ver + bar


def _pair(jamo, strokes, ext, ink):
    """쌍자음·겹받침 = two letters side by side: split the strokes at the widest gap between stroke centres (x) and
    rebuild each letter on its own (ㄱ ㄴ: kept when already one stroke). None if a stroke spans both letters."""
    A = [np.asarray(p, float) for p in strokes if len(p) > 1]
    if len(A) < 2:
        return None
    pts = np.vstack([a[:, :2] for a in A]); W = max(np.ptp(pts[:, 0]), 1.0)
    if any(np.ptp(a[:, 0]) > 0.7 * W for a in A):
        return None
    cx = np.array([a[:, 0].mean() for a in A]); o = np.argsort(cx)
    k = int(np.argmax(np.diff(cx[o]))) + 1
    out = []
    for j, idx in zip(PAIRS[jamo], (o[:k], o[k:])):
        grp = [A[i] for i in sorted(idx)]
        if j in ('ㄱ', 'ㄴ', 'ㅅ') and len(grp) == (2 if j == 'ㅅ' else 1):
            r = grp
        elif j in NBAR:
            r = rebuild(j, grp, ext, ink)
        else:
            return None
        if r is None:
            return None
        out += [np.asarray(q, float) for q in r]
    return out


def rebuild(jamo, strokes, ext=False, ink=None):
    """-> list of new strokes (arrays x, y, w) or None (shape not understood)."""
    if jamo in PAIRS:
        return _pair(jamo, strokes, ext, ink)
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
    if jamo in ('ㅅ', 'ㅈ', 'ㅊ'):
        return _diag_split(jamo, strokes)     # 사선 자음: only cut, turn round and reorder, never redraw
    if jamo == 'ㅁ':
        return _mieum_split(strokes)          # ㅁ: only cut and reorder, never redraw
    if jamo == 'ㅎ':
        return _hieut(strokes)
    if jamo == 'ㅂ':
        out = _bieup_split(strokes)          # first: only cut the original strokes at corners and reorder (keeps ink)
        if out is not None:
            return out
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
        if len(b) >= 3:                      # drop end bins off the bar line (heads of the verticals)
            ym = np.median(b[:, 1]); keep = np.abs(b[:, 1] - ym) < 25
            i0 = int(np.argmax(keep)); i1 = len(b) - int(np.argmax(keep[::-1]))
            b = b[i0:i1]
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
            if (i == pi or np.ptp(a[:, 0]) < 150 or np.ptp(a[:, 0]) < 2 * np.ptp(a[:, 1])
                    or a[:, 1].mean() < lo[1] + 0.62 * Hh):    # a 받침 bar (ㅕ ticks higher up are not)
                continue
            end = a[np.argmax(a[:, 0]), :2]; dd = np.linalg.norm(P[:, :2] - end, axis=1); k = int(np.argmin(dd))
            if dd[k] < 40 and P[k, 1] > P[0, 1] + 0.5 * np.ptp(P[:, 1]) and len(P) - k > 16:
                pieces[pi] = [_tidy(P[:k + 1]), _tidy(P[k:])]; break
        if pi not in pieces:                                  # (a') no bar meets it (ㅂ is open on top): cut where the
            low = [a for i, a in enumerate(A) if i != pi and a[:, 1].mean() > lo[1] + 0.62 * Hh]   # 받침 begins
            if low:
                yc = min(a[:, 1].min() for a in low); k = int(np.argmin(np.abs(P[:, 1] - yc)))
                if (P[-1, 1] - yc > 100 and P[k, 1] > P[0, 1] + 0.5 * np.ptp(P[:, 1]) and len(P) - k > 16
                        and abs(P[k, 1] - yc) < 20):
                    pieces[pi] = [_tidy(P[:k + 1]), _tidy(P[k:])]
    for i, a in enumerate(A):                                 # (b)
        if i == pi or tick_of is not None:
            continue
        r = resample(a, 5.0)
        if r[0, 0] > xp - 60 or r[-1, 0] - xp < 60 or r[-1, 0] - xp > 250:
            continue
        k = int(np.argmax(r[:, 0] > xp))
        t = r[k:]
        if ((t[:, 0] > xp - 10).all() and np.ptp(t[:, 1]) < 0.5 * np.ptp(t[:, 0]) and k > 10 and vow in 'ㅏㅐㅑㅒ'
                and t[:, 1].mean() < lo[1] + 0.62 * Hh):      # a right tick, above the 받침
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


def _join_heads(out):
    """A short loose piece (< 200 fu) that ends at a vertical stroke's top is that stroke's head (궁서체 ㅂ 오른 세로
    머리): prepend it. A dot may sit up to 80 fu from the start (a '·' piece < 60 fu: 50 fu); a piece ending inside the top 40 % of the vertical
    (within 15 fu) adds only its start point, so the vertical keeps all its ink."""
    A = [np.asarray(a, float) for a in out]
    k = 0
    while k < len(A):
        a = A[k]; L = np.linalg.norm(np.diff(a[:, :2], axis=0), axis=1).sum() if len(a) > 1 else 0.0
        hit = None
        if L < 200:
            for j, b in enumerate(A):
                if j == k or len(b) < 2 or np.ptp(b[:, 1]) <= 2 * np.ptp(b[:, 0]) or b[0, 1] <= a[:, 1].min() - 20:
                    continue
                if np.linalg.norm(b[0, :2] - a[-1, :2]) < (80 if L < 20 else 50 if L < 60 else 15):
                    hit = (j, a); break
                br = resample(b, 5.0); top = br[br[:, 1] < b[0, 1] + 0.4 * np.ptp(b[:, 1])]
                if L >= 20 and np.linalg.norm(top[:, :2] - a[-1, :2], axis=1).min() < 15 and a[0, 1] < b[0, 1] + 20:
                    hit = (j, a[:1]); break
        if hit is None:
            k += 1; continue
        j, h = hit; A[j] = np.vstack([h, A[j]]); del A[k]
    return A


def _bar_first(out):
    """ㅜㅠ: the long bar is one stroke written before its ticks. Join two bar pieces cut by a tick (end-to-start gap
    < 100 fu on one line), then move the bar before ticks that start on it."""
    A = [np.asarray(a, float) for a in out]
    pts = np.concatenate([a[:, :2] for a in A]); W = max(np.ptp(pts[:, 0]), 1)
    hz = lambda a: np.ptp(a[:, 0]) > 2 * np.ptp(a[:, 1])
    for i in range(len(A)):
        for j in range(len(A)):
            if i != j and i < len(A) and j < len(A) and hz(A[i]) and hz(A[j]) and np.ptp(A[i][:, 0]) > 0.3 * W:
                g = A[j][0, :2] - A[i][-1, :2]
                if -5 <= g[0] < 100 and abs(g[1]) < 25:
                    A[i] = np.vstack([A[i], A[j]]); del A[j]
                    break
    bars = [i for i, a in enumerate(A) if hz(a) and np.ptp(a[:, 0]) >= 0.55 * W]
    if not bars:
        return A
    b = bars[0]; yb = A[b][:, 1].mean()
    ticks = [i for i in range(b) if not hz(A[i]) and abs(A[i][0, 1] - yb) < 40
             and A[b][:, 0].min() < A[i][0, 0] < A[b][:, 0].max()]
    if ticks:
        t = ticks[0]; A.insert(t, A.pop(b))
    return A


def _duplicate(a, others):
    """Index of the stroke a short stroke (< 150 fu) only goes over again (every point within half its width), or None."""
    a = resample(np.asarray(a, float), 5.0)
    if len(a) < 2 or np.linalg.norm(np.diff(a[:, :2], axis=0), axis=1).sum() > 150:
        return None
    for j, o in enumerate(others):
        o = resample(np.asarray(o, float), 5.0)
        tol = max(15.0, 0.5 * float(np.median(o[:, 2])))
        if len(o) > len(a) and all(np.linalg.norm(o[:, :2] - p[:2], axis=1).min() < tol for p in a):
            return j
    return None


def _fold_duplicates(out):
    """Drop strokes that only go over another stroke again, but first give that stroke their width (a 궁서체 corner
    is often a short thick piece on top of the long stroke: dropping it would thin the corner)."""
    A = [np.asarray(a, float) for a in out]
    k = 0
    while k < len(A):
        j = _duplicate(A[k], A[:k] + A[k + 1:])
        if j is None:
            k += 1; continue
        j += j >= k
        a = resample(A[k], 5.0); h = resample(A[j], 10.0)
        for p in a:                             # each piece point widens the nearest host point
            i = int(np.argmin(np.linalg.norm(h[:, :2] - p[:2], axis=1)))
            h[i, 2] = max(h[i, 2], p[2] + 2 * np.linalg.norm(h[i, :2] - p[:2]))
        A[j] = h; del A[k]
    return A


def fix_glyph(c, g, ext=False, ink=None, only=None):
    """-> (new glyph or None, [(position, jamo)] rebuilt). only: rebuild just this position ('초성' / '받침')."""
    ini, vow, fin = decompose(c)
    S, ticks = split_ticks([s['p'] for s in g['s']], vow)
    if not ticks:
        S, ticks = split_pillar(S, vow, fin)
    I, F = jamo_strokes(c, S, ticks)
    todo = [(idx, j, pos) for idx, j, pos in ((I, ini, '초성'), (F, fin, '받침')) if j in NBAR and idx
            and (only is None or pos == only)]
    if not todo:
        return None, []
    new = [np.asarray(p, float) for p in S]; done = []
    repl = {}
    for idx, j, pos in todo:
        r = rebuild(j, [S[i] for i in idx], ext, ink(c) if ink else None)
        if r is None:
            continue
        repl[min(idx) if pos == '초성' else len(new)] = (idx, r); done.append((pos, j, r))   # 받침 goes last
    if not repl:
        return None, []
    out, skip = [], set()
    for k in sorted(repl):
        skip |= set(repl[k][0])
    for i in range(len(new) + 1):
        if i in repl:
            out += repl[i][1]
        if i < len(new) and i not in skip:
            out.append(new[i])
    out = _fold_duplicates(out)
    out = _join_heads(out)
    if vow in ('ㅜ', 'ㅠ'):
        out = _bar_first(out)
    return {**g, 's': [{'p': [[round(float(v), 1) for v in q] for q in a]} for a in out]}, done


VOWEL_SHAPE = {'ㅗ': (1, 1), 'ㅜ': (1, 1), 'ㅠ': (1, 2), 'ㅓ': (1, 1), 'ㅔ': (1, 2), 'ㅕ': (2, 1), 'ㅖ': (2, 2),
               'ㅚ': (1, 2)}   # (가로 수, 세로 수) — 점(ㅗ의 위 세로)은 길이로 따로 고름


def _geo_idx(c, A):
    """jamo_answer._geo with indices: (I, V, F) by stroke centres."""
    pts = np.concatenate([a[:, :2] for a in A]); lo = pts.min(0); sz = np.maximum(pts.max(0) - lo, 1)
    cen = [(a[:, :2].mean(0) - lo) / sz for a in A]
    ini, vow, fin = decompose(c)
    Fi = [i for i in range(len(A)) if fin and cen[i][1] > 0.62]
    rest = [i for i in range(len(A)) if i not in Fi]
    if vow in VERT: I = [i for i in rest if cen[i][0] < 0.45]
    elif vow in HORI: I = [i for i in rest if cen[i][1] < 0.45]
    else: I = [i for i in rest if cen[i][0] < 0.5 and cen[i][1] < 0.45]
    return I, [i for i in rest if i not in I], Fi


def _vowel_idx(c, A):
    """(I, V, F) for the vowel stage. Vertical vowels: by stroke centres (_geo_idx). ㅗㅜㅠㅚ: the bar is the widest
    horizontal stroke; ㅜㅠ take the strokes hanging below it (also from the 받침 zone if they start on the bar),
    ㅗㅚ the short stroke just above its middle (the dot), ㅚ also the tall pillar on the right."""
    I, V, Fi = _geo_idx(c, A)
    ini, vow, fin = decompose(c)
    if vow not in 'ㅗㅜㅠㅚ':
        return I, V, Fi
    pts = np.concatenate([a[:, :2] for a in A]); W = max(np.ptp(pts[:, 0]), 1); H = max(np.ptp(pts[:, 1]), 1)
    L = lambda q: np.linalg.norm(np.diff(q[:, :2], axis=0), axis=1).sum() if len(q) > 1 else 0.0
    hz = lambda q: np.ptp(q[:, 0]) >= np.ptp(q[:, 1])
    bars = [i for i in range(len(A)) if i not in Fi and hz(A[i]) and np.ptp(A[i][:, 0]) > 0.5 * W]
    if not bars:
        return I, V, Fi
    b = max(bars, key=lambda i: np.ptp(A[i][:, 0])); yb = A[b][:, 1].mean(); x0, x1 = A[b][:, 0].min(), A[b][:, 0].max()
    Vn = [b]
    for i in range(len(A)):
        if i == b:
            continue
        a = A[i]
        if L(a) < 20 and np.min(np.abs(a[0, 0] - np.array([x0, x1]))) < 120 and abs(a[0, 1] - yb) < 40:
            Vn.append(i); continue                 # a dot at the bar's end
        if vow in 'ㅜㅠ' and not hz(a) and x0 < a[0, 0] < x1 and a[0, 1] > yb - 40 and a[:, 1].mean() > yb \
                and (i not in Fi or abs(a[0, 1] - yb) < 40):
            Vn.append(i)
    if vow in 'ㅗㅚ':
        dots = [i for i in range(len(A)) if i not in Fi and i != b and L(A[i]) < 220
                and yb - 0.25 * H < A[i][-1, 1] < yb + 15 and x0 + 0.15 * (x1 - x0) < A[i][:, 0].mean() < x1 - 0.15 * (x1 - x0)
                and A[i][:, 1].mean() < yb]
        if not dots:
            return I, V, Fi
        Vn.append(max(dots, key=lambda i: A[i][-1, 1]))
    if vow == 'ㅚ':
        pil = [i for i in range(len(A)) if i not in Fi and i not in Vn and not hz(A[i]) and np.ptp(A[i][:, 1]) > 0.4 * H
               and (A[i][:, 0].mean() - pts[:, 0].min()) / W > 0.55]
        if not pil:
            return I, V, Fi
        Vn.append(max(pil, key=lambda i: np.ptp(A[i][:, 1])))
    Fn = [i for i in Fi if i not in Vn]
    return [i for i in range(len(A)) if i not in Vn and i not in Fn], sorted(Vn), Fn


def fix_vowel(c, g):
    """모음 획을 정답 순서·방향·개수로: 원래 획을 자르고·잇고·순서만 바꾼다(잉크 보존). -> (glyph or None, done).
    (a) 자음 획 끝이 모음 기둥까지 이어진 곁획(ㄹ 가운데 가로 → ㅓ 곁획, ㅇ 꼬리 → ㅔ 곁획): 자음 오른 끝에서 자름
    (b) 자음 획이 ㅜㅠ 가로 아래로 내려가 세로가 된 것(ㄲ → ㅜ 세로): 가로 높이에서 자름
    (c) 끊긴 모음 세로 두 조각 잇기, 가로 끝 너머 짧은 점은 가로에 붙임
    (d) ㅗ·ㅚ 점이 계단처럼 꺾여 읽히면(↓→↓) 시작-끝 직선으로
    (e) 획 순서를 초성·중성·받침, 중성 안은 정답 순서(VOWEL_SHAPE)로"""
    ini, vow, fin = decompose(c)
    if vow not in VOWEL_SHAPE:
        return None, []
    A0 = [np.asarray(s['p'], float) for s in g['s']]
    A = [a for a in A0]
    I, V, Fi = _vowel_idx(c, A)
    L = lambda q: np.linalg.norm(np.diff(q[:, :2], axis=0), axis=1).sum() if len(q) > 1 else 0.0
    hz = lambda q: np.ptp(q[:, 0]) >= np.ptp(q[:, 1])
    pts = np.concatenate([a[:, :2] for a in A]); H = np.ptp(pts[:, 1])
    changed = False
    I_new, V_new = [A[i] for i in I], [A[i] for i in V]
    if vow in 'ㅓㅔㅕㅖ':                       # (a)
        pill = [q for q in V_new if not hz(q) and np.ptp(q[:, 1]) > 0.4 * H]
        if pill:
            xp = min(np.median(q[:, 0]) for q in pill)
            for k, a in enumerate(list(I_new)):          # a leading ← tick from the pillar (ㅇ: 에): cut, turn round
                r = resample(a, 10.0)
                R = _runs(r)
                if len(r) < 3 or not R or R[0][0] != 2 or abs(r[0, 0] - xp) > 100 or len(R) < 2:
                    continue
                others = [q for q in I_new if q is not a]
                xb = max([q[:, 0].max() for q in others] + [r[R[0][2]:, 0].max()])
                far = np.where(r[:, 0] <= xb + 10)[0]
                if not len(far) or far[0] < 2:
                    continue
                t = r[:far[0] + 1]
                if L(t) < 60 or not (np.diff(t[:, 0]) < 3).all():
                    continue
                I_new[k] = r[far[0]:]; V_new.append(t[::-1]); changed = True
            for k, a in enumerate(list(I_new)):
                r = resample(a, 10.0)
                R = _runs(r)
                if len(r) < 3 or not R or R[-1][0] != 0 or abs(r[-1, 0] - xp) > 100 or r[-1, 0] > xp + 20:
                    continue
                others = [q for q in I_new if q is not a]
                xb = max([q[:, 0].max() for q in others] + ([r[:R[-1][1] + 1, 0].max()] if R[-1][1] > 0 else [-1e9]))
                cut = np.where(r[:, 0] > xb + 10)[0]
                if not len(cut) or cut[0] < 2:
                    continue
                t = r[cut[0] - 1:]
                if L(t) < 60 or not (np.diff(t[:, 0]) > -3).all():
                    continue
                I_new[k] = r[:cut[0]]; V_new.append(t); changed = True
    if vow in 'ㅜㅠ':                          # (b)
        bars = [q for q in V_new if hz(q)]
        if bars:
            bar = max(bars, key=lambda q: np.ptp(q[:, 0])); yb = bar[:, 1].mean()
            for k, a in enumerate(list(I_new)):
                r = resample(a, 10.0)
                if r[-1, 1] < yb + 60 or not (bar[:, 0].min() < r[-1, 0] < bar[:, 0].max()):
                    continue
                cut = np.where(r[:, 1] > yb - 20)[0]
                if not len(cut) or cut[0] < 3:
                    continue
                t = r[cut[0]:]
                if L(t) < 60 or hz(t) or (np.diff(t[:, 1]) < -15).any():
                    continue
                I_new[k] = r[:cut[0] + 1]; V_new.append(t); changed = True
    # (c) join two vertical vowel pieces; a short dot just beyond a bar's end joins the bar
    k = 0
    while k < len(V_new):
        a = V_new[k]; hit = None
        for j, b in enumerate(V_new):
            if j == k:
                continue
            if not hz(a) and not hz(b) and L(a) > 30 and L(b) > 30:
                gap = b[0, :2] - a[-1, :2]
                if 0 <= gap[1] < 60 and abs(gap[0]) < 30:
                    hit = ('v', j); break
            if L(b) < 20 and hz(a) and np.ptp(a[:, 0]) > 150:
                gx = b[0, 0] - a[-1, 0]
                if 0 < gx < 120 and abs(b[0, 1] - a[-1, 1]) < 30:
                    hit = ('d', j); break
        if hit is None:
            k += 1; continue
        kind, j = hit
        V_new[k] = np.vstack([a, V_new[j]]); del V_new[j]; changed = True
        if j < k:
            k -= 1
    nh, nv = VOWEL_SHAPE[vow]
    hs = [q for q in V_new if hz(q)]; vs = [q for q in V_new if not hz(q)]
    if vow in 'ㅗㅚ':                          # dot = the shortest of the strokes above the bar
        if not hs:
            return None, []
        bar = max(hs, key=lambda q: np.ptp(q[:, 0]))
        rest = [q for q in V_new if q is not bar]
        if vow == 'ㅗ' and len(rest) != 1 or vow == 'ㅚ' and len(rest) != 2:
            return None, []
        dot = min(rest, key=L)
        if not re.fullmatch(r'↓|↓→|·|→↓|→↓→', J.code(dot)) and L(dot) < 170:   # (d)
            dot = np.array([dot[0], dot[-1]]); changed = True
        order = [dot, bar] + [q for q in rest if q is not dot]
    else:
        if len(hs) != nh or len(vs) != nv:
            return None, []
        hs.sort(key=lambda q: q[:, 1].mean()); vs.sort(key=lambda q: q[:, 0].mean())
        order = hs + vs
    out = I_new + order + [A[i] for i in Fi]
    if not changed and len(out) == len(A0) and all(a is b for a, b in zip(out, A0)):
        return None, []
    if len(out) == len(A0) and all(np.array_equal(a, b) for a, b in zip(out, A0)):
        return None, []
    return {**g, 's': [{'p': [[round(float(v), 1) for v in q] for q in a]} for a in out]}, [('초성', vow, order)]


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



# ---- 후처리 관문(POST): 재구성 대상이 아닌 글자의 작은 결함. 원래 획을 다듬기·자르기·순서 바꾸기만 한다(잉크 보존).
def _arc(a):
    return np.linalg.norm(np.diff(a[:, :2], axis=0), axis=1).sum() if len(a) > 1 else 0.0


def t_spur(S):
    """Short spurs: the path goes out (< 75 fu each way) and comes back to where it left (within half the width)."""
    out, hit = [], False
    for p in S:
        a = resample(np.asarray(p, float), 5.0); w = float(np.median(a[:, 2])); tol = max(10.0, 0.5 * w)
        i = 0; keep = []; here = False
        while i < len(a):
            keep.append(i); cut = None
            for j in range(i + 3, min(len(a), i + 32)):
                seg = a[i:j + 1]
                if _arc(seg) > 150:
                    break
                far = np.linalg.norm(seg[:, :2] - a[i, :2], axis=1).max(); ret = np.linalg.norm(a[j, :2] - a[i, :2])
                if far > 20 and ret < min(tol, 0.5 * far):    # really out and back (a straight run never comes back)
                    cut = j
            if cut is not None:                  # the spur's ink goes into the width where it left the path
                sp = a[i + 1:cut + 1]
                a[i, 2] = max(a[i, 2], float((2 * np.linalg.norm(sp[:, :2] - a[i, :2], axis=1) + sp[:, 2]).max()) * 0.8)
                hit = here = True; i = cut + 1
            else:
                i += 1
        out.append(a[keep] if here else np.asarray(p, float))
    return [out] if hit else []


def t_x3(S):
    """A stroke carried on across a vowel pillar: end it at the pillar (the bit past the pillar, if short, goes)."""
    C = []
    P = {m: (xm, hw) for m, xm, hw, _, _ in pillars(S)}
    for k, m in pillar_crossings(S):
        xm, hw = P[m]
        a = np.asarray(S[k], float)
        ins = np.where(a[:, 0] > xm - 0.3 * hw)[0]
        if not len(ins) or ins[0] < 2:
            continue
        i = ins[0]; left, right = a[:i + 1], a[i:]
        new = [np.asarray(p, float) for p in S]; new[k] = left
        if _arc(right) > 80 and (right[:, 0] > xm + hw + 15).sum() > 3:
            new.insert(m + 1 if m > k else k + 1, right[right[:, 0] >= xm + hw * 0.3])
        C.append(new)
    return C


def t_tail(S):
    """A short tail (< 70 fu) at the end of a stroke that turns back left or up after the stroke went right/down."""
    C = []
    for k, p in enumerate(S):
        a = resample(np.asarray(p, float), 5.0)
        if _arc(a) < 150:
            continue
        R = _runs(a, 25.0)
        if len(R) >= 2 and R[-1][0] in (2, 3) and R[-2][0] in (0, 1):
            t = a[R[-1][1]:]
            if _arc(t) < 70:
                new = [np.asarray(q, float) for q in S]; new[k] = a[:R[-1][1] + 1]; C.append(new)
        if len(R) >= 2 and R[0][0] in (2, 3) and R[1][0] in (0, 1):
            t = a[:R[0][2] + 1]
            if _arc(t) < 70:
                new = [np.asarray(q, float) for q in S]; new[k] = a[R[0][2]:]; C.append(new)
    return C


def t_head(S):
    """ㅅ·ㅈ·ㅊ: the 파임 starts at the top and runs down the 삐침's head before turning ↘, while the 삐침 starts at the
    joint: give the head to the 삐침 (cut the 파임 where it passes the 삐침's start)."""
    C = []
    A = [np.asarray(p, float) for p in S]
    for i in range(len(A)):
        for j in range(len(A)):
            if i == j:
                continue
            a, b = A[i], A[j]            # a = 삐침 (goes down-left), b = 파임 with the head
            if not (a[-1, 0] < a[0, 0] - 60 and a[-1, 1] > a[0, 1] + 60 and b[-1, 0] > b[0, 0] and b[0, 1] < a[0, 1] - 40):
                continue
            br = resample(b, 5.0)
            d = np.linalg.norm(br[:, :2] - a[0, :2], axis=1); t = int(np.argmin(d))
            if d[t] > max(30.0, 0.8 * a[0, 2]) or t < 3 or len(br) - t < 4:
                continue
            new = [x.copy() for x in A]
            new[i] = np.vstack([br[:t], a]); new[j] = br[t:]
            if j < i:                     # 삐침 first
                new.insert(j, new.pop(i))
            C.append(new)
    return C


def t_swap(S):
    """Swap two neighbouring strokes, unless one carries straight on from the other (a stroke cut in two)."""
    A = [np.asarray(q, float) for q in S]
    return [A[:k] + [A[k + 1], A[k]] + A[k + 2:] for k in range(len(A) - 1)
            if np.linalg.norm(A[k][-1, :2] - A[k + 1][0, :2]) > 15 and np.linalg.norm(A[k + 1][-1, :2] - A[k][0, :2]) > 15]


def t_join(S):
    """Two strokes in a row where the second starts where the first ends (< 10 fu) and carries on the same way
    (directions at the joint within 45°): one stroke cut in two (끊긴 모음 기둥)."""
    A = [np.asarray(q, float) for q in S]
    C = []
    for k in range(len(A) - 1):
        a, b = A[k], A[k + 1]
        if len(a) < 2 or len(b) < 2 or np.linalg.norm(a[-1, :2] - b[0, :2]) >= 10:
            continue
        u = a[-1, :2] - a[max(0, len(a) - 4), :2]; v = b[min(len(b) - 1, 3), :2] - b[0, :2]
        if np.linalg.norm(u) < 1e-6 or np.linalg.norm(v) < 1e-6 or u @ v < np.cos(np.radians(45)) * np.linalg.norm(u) * np.linalg.norm(v):
            continue
        C.append(A[:k] + [np.vstack([a, b[1:]])] + A[k + 2:])
    return C


def t_join_ends(S):
    """Two strokes that end at the same point (< 10 fu): one path drawn from both ends (ㅇ 고리 끝을 따로 그음):
    join the first and the second turned round."""
    A = [np.asarray(q, float) for q in S]
    C = []
    for k in range(len(A)):
        for j in range(k + 1, len(A)):
            if len(A[k]) > 1 and len(A[j]) > 1 and np.linalg.norm(A[k][-1, :2] - A[j][-1, :2]) < 10:
                new = A[:j] + A[j + 1:]; new[k] = np.vstack([A[k], A[j][::-1][1:]]); C.append(new)
    return C


def t_cut_end(S):
    """A stroke whose last run goes → (> 60 fu) after a turn: the run is another stroke carried on (ㅈ·ㅊ 파임 →
    ㅕ 아래 곁획). Cut it off at the turn; try it at every later place in the order."""
    A = [np.asarray(q, float) for q in S]
    C = []
    for k, a in enumerate(A):
        r = resample(a, 5.0)
        if len(r) < 4:
            continue
        R = _runs(r)
        if len(R) < 2 or R[-1][0] != 0 or _arc(r[R[-1][1]:]) < 60:
            continue
        head, tail = r[:R[-1][1] + 1], r[R[-1][1]:]
        if _arc(head) < 60:
            continue
        rest = A[:k] + [head] + A[k + 1:]
        for j in range(k + 1, len(rest) + 1):
            C.append(rest[:j] + [tail] + rest[j:])
    return C


POST = [t_spur, t_x3, t_tail, t_head, t_join, t_join_ends, t_cut_end, t_swap]


def post_fix(c, g, table):
    """Try the POST changes (up to 3 in a row); keep one only if no jamo goes wrong, the verdict is not worse, and
    the jamo, the verdict or the number of checker messages gets better, with IoU within IOU_DROP of the start."""
    def score(g2):
        _, pc, _ = J.check({c: g2}, table)
        r = check_glyph(c, g2, standard_strokes(c), None)
        return pc[c], RANK[r[0]], len(r[1]), (len(r[2]) if len(r) > 2 else 0)
    pc0, r0, m0, v0 = score(g); io0 = iou_metrics([c], {c: g}, FONT)[c][0]
    cur, curk = g, (sum(not x[2] for x in pc0), r0, m0); steps = []
    for _ in range(3):
        best = None
        S = [s['p'] for s in cur['s']]
        for t in POST:
            for new in t(S):
                g2 = {**cur, 's': [{'p': [[round(float(v), 1) for v in q] for q in a]} for a in new]}
                pc, r, m, v = score(g2)
                if any(x0[2] and not x1[2] for x0, x1 in zip(pc0, pc)) or v > v0:
                    continue
                k = (sum(not x[2] for x in pc), r, m)
                if k[0] > curk[0] or k[1] > curk[1] or k >= curk:
                    continue
                if k[0] >= curk[0] and k[0] > 0:
                    continue                      # a jamo must become right, or all jamo are right already: a change
                                                  # that only pleases the checker would hide a wrong stroke order
                if t is t_swap and k[0] >= curk[0]:
                    continue                      # order swaps only when a jamo becomes right (the checker can be fooled)
                if best is not None and k >= best[0]:
                    continue
                io = iou_metrics([c], {c: g2}, FONT)[c][0]
                if io < io0 - IOU_DROP:
                    continue
                best = (k, g2, t.__name__, io)
        if best is None:
            break
        curk, cur = best[0], best[1]; steps.append(best[2])
        if curk[:2] == (0, 0):
            break
    if not steps:
        return None, None
    return cur, {'post': steps, 'after': list(curk), 'iou': [round(io0, 4), round(best[3] if best else io0, 4)]}


_ONE = None
NPROC = int(__import__('os').environ.get('FIX_PROCS', '6'))   # 병렬 프로세스 수 (노트북 발열: 기본 6)
_PF = None


def _call_one(c):
    return _ONE(c)


def _call_pf(c):
    return _PF(c)


def main():
    src, outd = Path(sys.argv[1]), Path(sys.argv[2])
    if outd.exists():
        sys.exit(f'{outd} 이미 있음 — 새 실행명을 쓰세요')
    d = json.loads(src.read_text())
    table = json.loads(J.TABLE.read_text()); ans, ent = J.expand(table)
    han = [c for c in d if len(c) == 1 and '가' <= c <= '힣']
    res = dict(d); log = {}
    def gate(c, g2, done, base=None):
        g0 = d[c] if base is None else base       # 비교 기준(모음 단계는 자음 단계 결과)
        _, pc, _ = J.check({c: g2}, table)
        _, pc0, _ = J.check({c: g0}, table)
        want = {(pos, j) for pos, j, _ in done}
        sel = lambda x: (('받침' if x[1] == '받침' else '초성'), x[0]) in want
        was = all(x[2] for x in pc0[c] if sel(x))
        # the rebuilt consonant matches the answer: as the scorer splits the glyph, or (if another jamo has the
        # wrong stroke count, so the scorer falls back to splitting by position) the rebuilt strokes themselves
        okj = all(x[2] for x in pc[c] if sel(x)) or all(J.match([a.tolist() for a in r], ans[j])[0] for _, j, r in done)
        s0 = check_glyph(c, g0, standard_strokes(c), None)[0]; s1 = check_glyph(c, g2, standard_strokes(c), None)[0]
        io = iou_metrics([c], {c: g0}, FONT)[c][0]; io2 = iou_metrics([c], {c: g2}, FONT)[c][0]
        rec = {'jamo': [f'{j}({p})' for p, j, _ in done], 'before': [s0, round(io, 4), was], 'after': [s1, round(io2, 4), okj]}
        if was and RANK[s1] >= RANK[s0]:
            rec['use'] = False; rec['why'] = '원래도 정답과 같음'
        elif was and okj and io2 >= io - IOU_DROP and not any(x0[2] and not x1[2] for x0, x1 in zip(pc0[c], pc[c])):   # 정답 부호는 같지만(ㅂ 두 가로는 둘 다 →) 검사기가 순서 오류를 봄
            rec['use'] = True; rec['note'] = f'부호는 원래도 정답, 검사기 {s0}→{s1} (가로 순서 등)'
        elif any(x0[2] and not x1[2] for x0, x1 in zip(pc0[c], pc[c])):
            rec['use'] = False; rec['why'] = '맞던 자모가 틀려짐: ' + ' / '.join(f'{x[0]} {x[3]}' for x in pc[c] if not x[2])
        elif not okj:
            rec['use'] = False; rec['why'] = '다시 자른 것도 정답과 다름: ' + ' / '.join(f'{x[0]} {x[3]}' for x in pc[c])
        elif RANK[s1] > RANK[s0]:
            rec['use'] = False; rec['why'] = f'검사기 {s0}→{s1}: ' + '; '.join(check_glyph(c, g2, standard_strokes(c), None)[1])
        elif io2 < io - IOU_DROP:
            rec['use'] = False; rec['why'] = f'IoU {io:.3f}→{io2:.3f}'
        else:
            rec['use'] = True
        return rec

    def one(c):
        first = None; g2 = rec = None
        for only in (None, '초성', '받침'):   # both jamo; if that fails, each one alone
            for ext in (False, True):          # first the bars as found; then with the joins pulled to the bars
                g2, done = fix_glyph(c, d[c], ext, ink_lookup, only)
                if g2 is None:
                    break
                rec = gate(c, g2, done); rec['ext'] = ext
                if only:
                    rec['only'] = only
                if rec['use'] or rec['why'] == '원래도 정답과 같음':
                    break
            if g2 is not None and first is None:
                first = (g2, rec)
            if g2 is not None and (rec['use'] or rec['why'] == '원래도 정답과 같음'):
                break
            if only is None and (g2 is None or len(done) < 2):
                break                          # only one jamo was rebuilt: nothing else to try
        if first is not None and (g2 is None or not (rec['use'] or rec['why'] == '원래도 정답과 같음')):
            g2, rec = first
        if first is None:
            g2 = rec = None
        base = g2 if rec is not None and rec['use'] else d[c]
        gv, dv = fix_vowel(c, base)          # 모음 단계: 자음 단계 결과 위에서, 같은 관문
        if gv is not None:
            rv = gate(c, gv, dv, base); rv['vowel'] = True
            if rv['use']:
                if rec is not None and rec['use']:
                    rv['prev'] = rec
                return c, gv, rv
            if rec is None:
                return c, gv, rv
        if rec is None:
            return c, None, None
        return c, g2, rec

    global _ONE
    _ONE = one
    import multiprocessing as mp
    with mp.get_context('fork').Pool(NPROC) as pool:   # glyphs are independent: one per process
        for c, g2, rec in pool.imap(_call_one, han, chunksize=4):
            if rec is None:
                continue
            if rec['use']:
                res[c] = g2
            log[c] = rec
    global _PF
    def pf(c):
        return (c,) + post_fix(c, res[c], table)
    _PF = pf
    import multiprocessing as mp
    bad = [c for c in han if check_glyph(c, res[c], standard_strokes(c), None)[0] != '통과'
           or not all(x[2] for x in J.check({c: res[c]}, table)[1][c])]
    with mp.get_context('fork').Pool(NPROC) as pool:
        for c, g2, rec in pool.imap(_call_pf, bad, chunksize=2):
            if g2 is not None:
                res[c] = g2; rec['use'] = True
                log[c] = {**log.get(c, {}), **rec} if not log.get(c, {}).get('use') else {**log[c], 'post2': rec}
                log[c]['use'] = True
    for c, ops in MANUAL.items():         # hand edits: kept only if every jamo matches, verdict and IoU not worse
        g0 = res[c]
        if all(x[2] for x in J.check({c: g0}, table)[1][c]):
            continue                          # already right (input made after the edit)
        g2 = manual_edit(g0, ops)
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
        f'설정: [자음] ㄷㄹㅌ 가로대 k-means 재구성(폰트 먹 밖 점 뺌), ㅂ·ㅁ·ㅅㅈㅊ·쌍자음/겹받침은 원래 획을 모서리에서 자르고·뒤집고·정답 순서로 다시 놓기(잉크 보존, ㅂ은 안 되면 재구성), '
        f'ㅎ은 ㅇ을 타원 맞춤 반시계 고리로 다시 그리고 모음으로 이어진 꼬리 떼기; 중복 짧은 획은 굵기만 옮기고 지움; 둘 다 실패하면 자모 하나씩. '
        f'[모음] 곁획·기둥 떼기(split_ticks·split_pillar), fix_vowel(곁획 자르기·끊긴 세로 잇기·정답 순서). '
        f'[후처리] 가시(굵기로 옮김)·기둥 넘은 획·끝 꼬리·ㅅ 머리·끊긴 획 잇기·끝 → 구간 떼기·이웃 순서 바꾸기 — 자모가 맞아지거나 이미 다 맞을 때만. 수동 편집 MANUAL(됐). '
        f'관문 = 정답 일치·맞던 자모 유지·판정 안 나빠짐·IoU −{IOU_DROP} 이내(단계마다), 병렬 {NPROC}프로세스\n'
        f'출력: glyphData_best.json sha256 {sha(outd / "glyphData_best.json")}… 고친 글자 {len(used)}: {"".join(used)}\n')
    print(f'{outd}: 시도 {len(log)}자, 고침 {len(used)}자 {"".join(used)}')
    for c, r in log.items():
        if not r['use'] and r['why'] != '원래도 정답과 같음':
            print(' 못 고침', c, r['why'][:120])


if __name__ == '__main__':
    main()
