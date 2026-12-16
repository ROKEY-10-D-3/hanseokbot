"""Rule-based stroke order/direction checker (rules: docs/EVALUATION.md).

check_glyph(char, glyph, standard_count, warnings) -> (status, errors, reviews, info)
status: '통과' | '검토' | '오류'. Coordinates are Tegaki glyphData units (1000/em, y down).
"""
import math
import numpy as np

from .hangul import decompose, VERT, HORI, PAIRS


def resample(p, step=10.0):
    p = np.asarray(p, float)[:, :2]
    if len(p) < 2:
        return p
    seg = np.linalg.norm(np.diff(p, axis=0), axis=1)
    L = np.concatenate([[0], np.cumsum(seg)])
    if L[-1] == 0:
        return p[:1]
    t = np.linspace(0, L[-1], max(2, int(L[-1] / step) + 1))
    return np.stack([np.interp(t, L, p[:, 0]), np.interp(t, L, p[:, 1])], 1)


def length(q):
    return float(np.linalg.norm(np.diff(q, axis=0), axis=1).sum()) if len(q) > 1 else 0.0


def ang(v):
    return math.degrees(math.atan2(v[1], v[0]))


def turn(a, b):
    d = (b - a + 180) % 360 - 180
    return d


def local_dirs(q, win=2):
    if len(q) < 2 * win + 1:
        return []
    return [ang(q[i + win] - q[i]) for i in range(0, len(q) - win)]


def retrace_len(q, k, w):
    """Length of path after cusp k that runs back over the path before it (within w/2)."""
    before = q[:k + 1]; tol = max(w / 2, 10); r = 0.0
    for j in range(k + 1, len(q)):
        if np.min(np.linalg.norm(before[:-1] - q[j], axis=1)) > tol if len(before) > 1 else True:
            break
        r += float(np.linalg.norm(q[j] - q[j - 1]))
    return r


def _sweep_class(p):
    """Chord class of an open stroke (inked points only): 'ppi' ↙ 삐침, 'pa' ↘ 파임, 'up' ↗, 'ring', 'other'."""
    a = np.asarray(p, float)
    w = np.median(a[:, 2])
    keep = a[:, 2] >= 0.2 * w
    if keep.sum() >= 2:
        a = a[keep]
    d = a[-1, :2] - a[0, :2]; c = float(np.hypot(*d)) or 1.0
    if len(a) > 2 and c < 0.25 * float(np.linalg.norm(np.diff(a[:, :2], axis=0), axis=1).sum()):
        return 'ring', a
    if d[0] < -0.35 * c and d[1] > 0.35 * c: return 'ppi', a
    if d[0] > 0.3 * c and d[1] > 0.3 * c: return 'pa', a
    if d[0] > 0.35 * c and d[1] < -0.35 * c and c > 60: return 'up', a
    return 'other', a


# R2·X1 예외 {(글자, 획 번호): 허용 하한 각도°}. 폰트 모양 때문에 바르게 그은 가로획이 −30°보다 가파른 곳만 (EVALUATION.md §1).
# 벤 3획 = ㅂ 가운데 가로, 조선궁서체에서 약 −33°. 왼→오른이 맞음을 표준 획순과 그림으로 확인 (2026-12-16 사용자 결정).
SLANTED_BAR = {('벤', 3): -40.0}


def sweep_order_errors(S, slanted=()):
    """X1: a stroke going ↗ (no Hangul stroke does; reversed 삐침).
    slanted: 0-based indices of checked bars exempt from X1 (SLANTED_BAR).
    X2: a ↘ stroke (파임) drawn before a ↙ stroke (삐침) it touches (one starts within 45 fu of the other's path)."""
    C = [_sweep_class(p) for p in S]; e = []
    for i, (k, _) in enumerate(C):
        if k == 'up' and i not in slanted: e.append(f'X1 {i+1}획 ↗ 거꾸로 삐침')
    for i, (ki, ai) in enumerate(C):
        if ki != 'pa': continue
        for j, (kj, aj) in enumerate(C):
            if kj != 'ppi' or j < i: continue
            dmin = min(np.min(np.linalg.norm(aj[:, :2] - ai[0, :2], axis=1)),
                       np.min(np.linalg.norm(ai[:, :2] - aj[0, :2], axis=1)))
            if dmin <= 45:
                e.append(f'X2 {i+1}획 파임이 {j+1}획 삐침보다 먼저'); break
    return e


R3_SHORT_LEFT = True   # R3 기둥 후보에서 자음 세로 빼기 (EVALUATION.md R3)
R3_VOWEL_FINAL = True  # R3 받침 영역 보정: 받침 높이로 내려온 모음 획은 빼고, 높이 뜬 받침 ㅊ·ㅎ 점은 넣기 (12/14)
O_VOWELS, U_VOWELS = 'ㅗㅘㅙㅚㅛ', 'ㅜㅝㅞㅟㅠ'


def _r3_fix_final_band(Q, cen, L, W, H, y0, vow, fin, region):
    """12/14 (EVALUATION.md R3): the band rule (centre y > 0.62) mislabels
    (1) the ㅗ/ㅜ bar of a compound vowel that sits low (환) and a ㅜ leg hanging from that bar (원 윈): vowel, not final;
    (2) the dot of a final ㅊ/ㅎ (및 빛 많) sitting just above the rest of the final: final."""
    n = len(Q)
    top = [(q[:, 1].min() - y0) / H for q in Q]; bot = [(q[:, 1].max() - y0) / H for q in Q]
    if vow in O_VOWELS + U_VOWELS:
        hz = [i for i in range(n) if len(Q[i]) > 1 and L[i] > 0.35 * W
              and abs(Q[i][-1, 0] - Q[i][0, 0]) > 2 * abs(Q[i][-1, 1] - Q[i][0, 1]) and 0.35 < cen[i][1] < 0.75]
        if hz:
            bar = max(hz, key=lambda i: L[i])        # the vowel bar spans the glyph (ㅎ·ㅊ bars are shorter)
            below = [j for j in range(n) if j != bar and region[j] == 'F' and top[j] > bot[bar]]
            if region[bar] == 'F' and below:
                region[bar] = 'x'
            if vow in U_VOWELS:
                yb = (Q[bar][:, 1].mean() - y0) / H; bx0, bx1 = Q[bar][:, 0].min(), Q[bar][:, 0].max()
                for i in range(n):
                    q = Q[i]
                    if (region[i] == 'F' and len(q) > 1 and abs(q[-1, 1] - q[0, 1]) > 2 * abs(q[-1, 0] - q[0, 0])
                            and abs((q[0, 1] - y0) / H - yb) < 0.08 and bx0 < q[0, 0] < bx1):
                        region[i] = 'x'
    if fin in ('ㅊ', 'ㅎ', 'ㄶ', 'ㅀ'):
        for i in range(n):
            if region[i] != 'F' and L[i] < 0.25 * H:
                if any(region[j] == 'F' and abs(cen[j][0] - cen[i][0]) < 0.12 and -0.05 < top[j] - bot[i] < 0.12
                       for j in range(n)):
                    region[i] = 'F'


def pillars(S):
    """Vertical vowel pillars: strokes whose straight core (points within 25 fu of the median x) runs >= 300 fu
    down. -> [(index, x, half_width, y_top, y_bottom)]"""
    out = []
    for i, p in enumerate(S):
        a = np.asarray(p, float)
        if len(a) < 2 or np.ptp(a[:, 1]) < 350:
            continue
        xm = float(np.median(a[:, 0])); band = np.abs(a[:, 0] - xm) < 25
        # the core is one unbroken run of points in the band (two separate crossings — ㅋ's bar and its foot — are not
        # a pillar, EVALUATION.md R3/X3 12/13)
        runs, cur = [], []
        for k in range(len(a)):
            if band[k]: cur.append(k)
            elif cur: runs.append(cur); cur = []
        if cur: runs.append(cur)
        core = max((a[r] for r in runs), key=lambda q: np.ptp(q[:, 1]), default=a[:0])
        if len(core) < 2 or np.ptp(core[:, 1]) < 300:
            continue
        out.append((i, xm, max(30.0, float(np.median(core[:, 2])) / 2), float(core[:, 1].min()), float(core[:, 1].max())))
    return out


def pillar_crossings(S, margin=15.0):
    """X3: a stroke that goes across a vowel pillar from left to right below its top 15 % (a consonant's bottom
    stroke carried on into the ㅏ tick, or ㅗ of ㅘ into the ㅏ tick). The real order ends the left part at the
    pillar, writes the pillar, then starts the tick at the pillar. ㅜ bars at the pillar top are not counted;
    check_glyph skips glyphs whose vowel has no pillar (ㅗㅛㅜㅠㅡ, where a long ㄱ stem would look like one).
    -> [(stroke, pillar)]"""
    hits = []
    for m, xm, hw, y0, y1 in pillars(S):
        top = y0 + 0.15 * (y1 - y0)
        for k, p in enumerate(S):
            if k == m:
                continue
            a = np.asarray(p, float); a = a[(a[:, 1] > top) & (a[:, 1] < y1)]
            if len(a) and (a[:, 0] < xm - hw - margin).any() and (a[:, 0] > xm + hw + margin).any():
                hits.append((k, m))
    return hits


BAR_JAMO = set('ㄷㄸㅌㄹㄺㄻㄼㄽㄾㄿㅀ')   # X4: jamo with a middle bar that turns into a ㄴ part


def hook_reversals(S, back=150.0, flat=80.0, drop=100.0, out_=100.0):
    """X4: a stroke that starts with a horizontal bar drawn right -> left, turns down at its left end and then
    runs right along the bottom (ㄷ·ㅌ·ㄹ middle bar carried on into the ㄴ part, written backwards). The real
    order is the bar left -> right, then ㄴ from the bar's left end. Strokes that climb back up more than half the
    drop after the bottom (ㅇ loops) are not counted. -> [(stroke, index of the left turn point)]"""
    hits = []
    for i, p in enumerate(S):
        a = np.asarray(p, float)
        if len(a) < 4:
            continue
        k = 0                                          # follow the leftward run while it stays level
        while k + 1 < len(a) and a[k + 1, 0] <= a[k, 0] + 5 and abs(a[k + 1, 1] - a[0, 1]) < flat:
            k += 1
        if a[0, 0] - a[k, 0] < back:
            continue
        rest = a[k:]; j = int(rest[:, 1].argmax()); h = rest[j, 1] - a[k, 1]
        if h > drop and rest[-1, 0] - a[k, 0] > out_ and rest[j:, 1].min() > rest[j, 1] - 0.5 * h:   # not a loop (ㅇ)
            hits.append((i, k))
    return hits


def check_glyph(c, g, ref_n, warnings):
    S = [s['p'] for s in g['s']]
    # inked polyline: drop near-zero-width points (spur/nib placeholders); counted separately as R11
    def inked(p):
        a = np.asarray(p, float); w = np.median(a[:, 2]) if len(a) else 0
        keep = a[:, 2] >= 0.2 * w
        return a[keep] if keep.sum() >= 1 else a[:1], int((~keep).sum())
    INK = [inked(p) for p in S]
    Q = [resample(k[0]) for k in INK]
    pts = np.concatenate([np.asarray(p, float)[:, :2] for p in S])
    x0, y0 = pts.min(0); x1, y1 = pts.max(0); W = max(x1 - x0, 1); H = max(y1 - y0, 1)
    cen = [((q[:, 0].mean() - x0) / W, (q[:, 1].mean() - y0) / H) for q in Q]
    start = [((np.asarray(p)[0, 0] - x0) / W, (np.asarray(p)[0, 1] - y0) / H) for p in S]
    L = [length(q) for q in Q]
    ini, vow, fin = decompose(c)
    err, rev, info = [], [], []

    # R1 count
    n = len(S)
    # 2026-12-13: 정자체 획 수를 지킴 → 적어도 오류 (이어 쓴 ㄹ·ㅌ 등, EVALUATION.md §0)
    if n > ref_n: err.append(f'R1 획 수 {n}>{ref_n}')
    elif n < ref_n: err.append(f'R1 획 수 {n}<{ref_n}')

    closed, slanted = [], set()
    for i, q in enumerate(Q):
        is_closed = len(q) > 2 and np.linalg.norm(q[-1] - q[0]) < 0.25 * max(L[i], 1)
        closed.append(is_closed)
        if len(q) < 2 or L[i] < 1:
            continue
        # R2 direction of open strokes
        if not is_closed:
            a = ang(q[-1] - q[0])
            if SLANTED_BAR.get((c, i + 1), -30) <= a < -30:
                slanted.add(i); info.append(f'R2·X1 예외 {i+1}획 기운 가로({a:.0f}°)')
            elif not (-30 <= a <= 170):
                err.append(f'R2 {i+1}획 거꾸로({a:.0f}°)')
            # R2b reversed piece: 100 fu window going up, or going left horizontally at the stroke start or
            # right after a straight downward run (stem turning back into a horizontal). A leftward tail that
            # ends a diagonal sweep (ㄱ, ㅅ, ㅈ) is allowed.
            for k in range(0, len(q) - 10):
                dx, dy = q[k + 10] - q[k]
                if abs(dy) > 2.5 * abs(dx) and dy < 0:
                    err.append(f'R2b {i+1}획 세로 조각 아래→위'); break
                if abs(dx) > 2.5 * abs(dy) and dx < 0:
                    down = any(abs((q[j + 6] - q[j])[1]) > 2.5 * abs((q[j + 6] - q[j])[0]) and (q[j + 6] - q[j])[1] > 0
                               for j in range(max(0, k - 16), max(0, k - 5)))
                    ex, ey = q[-1] - q[k]
                    sweep = ex < -150 and ey > 0.25 * -ex    # a flat 삐침 (ㅅ above ㅡ) sweeping left and down to its end
                    if (k < 3 or down) and not sweep:
                        err.append(f'R2b {i+1}획 가로 조각 오른→왼'); break
        else:
            # R9 ring direction: visual CCW in y-down coords => negative shoelace
            area = 0.5 * float(np.sum(q[:-1, 0] * q[1:, 1] - q[1:, 0] * q[:-1, 1]))
            if area > 0:
                rev.append(f'R9 {i+1}획 고리 시계방향')
        # R5 retrace, R6 zigzag
        d = local_dirs(q)
        big = [turn(a, b) for a, b in zip(d, d[2:])]
        wmed = float(np.median(np.asarray(S[i], float)[:, 2]))
        rlen = 0.0
        for k, t in enumerate(big):
            if abs(t) > 150:
                rlen = max(rlen, retrace_len(q, k + 2, wmed))
        if rlen > max(0.8 * wmed, 40):
            err.append(f'R5 {i+1}획 되짚기({rlen:.0f}fu)')
        sharp = [(k, t) for k, t in enumerate(big) if abs(t) > 60]
        for (k1, t1), (k2, t2) in zip(sharp, sharp[1:]):
            if k2 - k1 <= 6 and t1 * t2 < 0:
                rev.append(f'R6 {i+1}획 지그재그'); break
        # R8 fragment
        if L[i] < 40:
            rev.append(f'R8 {i+1}획 조각({L[i]:.0f}fu)')
    for i, q in enumerate(Q):
        if L[i] < 40 and len(q) < 2:
            rev.append(f'R8 {i+1}획 점')

    zero = sum(k[1] for k in INK)
    if zero: info.append(f'R11 0폭 점 {zero}개')  # informational: tapered corner tips, not a status rule
    # R7 unnecessary lift
    for i in range(n - 1):
        a, b = np.asarray(S[i]), np.asarray(S[i + 1])
        gap = np.linalg.norm(a[-1, :2] - b[0, :2])
        if gap < 0.5 * (a[-1, 2] + b[0, 2]) / 2 + 10 and len(Q[i]) > 2 and len(Q[i + 1]) > 2:
            da = ang(Q[i][-1] - Q[i][-3]); db = ang(Q[i + 1][2] - Q[i + 1][0])
            if abs(turn(da, db)) < 45:
                rev.append(f'R7 {i+1}-{i+2}획 불필요한 들기')

    # R3 jamo order
    region = ['x'] * n
    if fin:
        for i in range(n):
            if cen[i][1] > 0.62: region[i] = 'F'
        if R3_VOWEL_FINAL:
            _r3_fix_final_band(Q, cen, L, W, H, y0, vow, fin, region)
        fs = [i for i in range(n) if region[i] == 'F']
        if not fs: rev.append('R3 받침 획 식별 실패')
        elif max((i for i in range(n) if region[i] != 'F'), default=-1) > min(fs):
            err.append('R3 받침 획 뒤에 다른 획')
    top = [i for i in range(n) if region[i] != 'F']
    main = None
    if vow in VERT:
        cand = [i for i in top if len(Q[i]) > 1 and cen[i][0] > 0.45 and L[i] > 0.35 * H
                and abs(Q[i][-1, 1] - Q[i][0, 1]) > 2 * abs(Q[i][-1, 0] - Q[i][0, 0])]
        if R3_SHORT_LEFT:   # a consonant vertical (ㅂ 오른 세로) is not the pillar: a much longer one stands right of it
            cand = [i for i in cand if not any(cen[j][0] > cen[i][0] + 0.12 and L[j] > 1.5 * L[i] for j in cand)]
        if cand:
            main = min(cand, key=lambda i: cen[i][0])
            mx = cen[main][0]
            for i in top:
                if i != main and cen[i][0] < mx - 0.12 and i > main and not (vow in 'ㅓㅔㅕㅖ' and cen[i][0] > mx - 0.3):
                    err.append(f'R3 초성 획 {i+1}이 모음 기둥 뒤'); break
            for i in top:
                # ㅓㅔㅕㅖ ticks sit left of the stem but belong to the vowel (same exception as R3 above)
                if cen[i][0] < mx - 0.12 and not (vow in 'ㅓㅔㅕㅖ' and cen[i][0] > mx - 0.3): region[i] = 'I'
    elif vow in HORI:
        cand = [i for i in top if len(Q[i]) > 1 and L[i] > 0.4 * W
                and abs(Q[i][-1, 0] - Q[i][0, 0]) > 2 * abs(Q[i][-1, 1] - Q[i][0, 1])]
        if cand:
            main = max(cand, key=lambda i: L[i])
            my = cen[main][1]
            yb = Q[main][:, 1].mean(); bx0, bx1 = Q[main][:, 0].min(), Q[main][:, 0].max()
            on_bar = lambda q: (vow in ('ㅗ', 'ㅛ') and np.ptp(q[:, 1]) > 1.5 * np.ptp(q[:, 0])
                                and abs(q[-1, 1] - yb) < 0.08 * H and bx0 < q[:, 0].mean() < bx1)
            for i in top:
                if on_bar(Q[i]):     # ㅗ 점·ㅛ 세로: stands on the bar, part of the vowel (EVALUATION.md R3/R4 12/13)
                    continue
                if cen[i][1] < my - 0.15:
                    region[i] = 'I'
                    if i > main:
                        err.append(f'R3 초성 획 {i+1}이 모음 막대 뒤'); break
    else:
        for i in top:
            if cen[i][0] < 0.55 and cen[i][1] < 0.35: region[i] = 'I'
    if not fin and vow not in VERT | HORI:
        pass
    # R4 order within initial / final consonant
    for key, jm in (('I', ini), ('F', fin)):
        # double/cluster consonants (ㄲ ㅆ ㅉ ㄺ ...): the second letter starts at the top again after the
        # first one is finished, so 'start above the previous stroke' is the correct order there.
        if jm in ('ㅌ', '') or jm in PAIRS:
            continue
        idx = [i for i in range(n) if region[i] == key]
        for t, (a, b) in enumerate(zip(idx, idx[1:])):
            if jm == 'ㅂ' and t == 0:   # 궁서체 ㅂ: the right vertical (2nd stroke) starts higher than the left one
                continue
            if start[b][1] < start[a][1] - 0.12:
                err.append(f'R4 {"초성" if key == "I" else "받침"} {b+1}획 시작이 앞 획보다 위'); break

    for k, m in (pillar_crossings(S)[:1] if vow not in HORI else []):   # ㅗㅛㅜㅠㅡ: no pillar
        err.append(f'X3 {k+1}획이 {m+1}획 모음 기둥을 가로지름')
    for k, _ in (hook_reversals(S)[:1] if set(ini + (fin or '')) & BAR_JAMO else []):
        err.append(f'X4 {k+1}획 가로획을 오른→왼으로 긋고 꺾어 내림')
    err.extend(sweep_order_errors(S, slanted))
    if warnings:
        info.append('R10 Tegaki 경고: ' + ';'.join(map(str, warnings))[:80])
    status = '오류' if err else ('검토' if rev else '통과')
    return status, err, rev, info


def iou_metrics(chars, data, font_path):
    """Round-pen sweep vs TTF at 2 fu: {char: (iou, excess/target, missing/target)}; nib stamps ignored."""
    from fontTools.ttLib import TTFont
    from hangeul_audit.geometry import glyph_bounds, make_grid, target_mask, sweep_mask
    font = TTFont(font_path); gs = font.getGlyphSet(); cm = font.getBestCmap()
    out = {}
    for c in chars:
        ps = [np.asarray(s['p'], float) for s in data[c]['s']]
        grid = make_grid(glyph_bounds(gs, cm[ord(c)]), ps, 2.0)
        t = target_mask(gs, cm[ord(c)], grid); m = np.zeros_like(t)
        for p in ps: m |= sweep_mask(p, grid)
        ta = int(t.sum()); it = int((t & m).sum())
        out[c] = (it / int((t | m).sum()), int((m & ~t).sum()) / ta, (ta - it) / ta)
    return out
