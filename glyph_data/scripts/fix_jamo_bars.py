"""ㄷ·ㄹ·ㅌ을 정답 획으로 다시 자르기 (2026-12-13, data/jamo/answer_table.json: ㄷ = ㅡ·ㄴ, ㄹ = ㄱ·ㅡ·ㄴ, ㅌ = ㅡ·ㅡ·ㄴ).

usage: python3 scripts/fix_jamo_bars.py IN_glyphData.json outputs/<새 실행명>

글자마다 그 자모(초성 또는 받침, 겹자음 제외)에 속한 획을 위치로 고르고(jamo_answer._geo와 같은 방식), 획들의 점을 모아
가로 점(|dx| >= |dy|)의 높이를 가로대 수(ㄷ 2, ㄹ·ㅌ 3)로 묶어 가로대를 찾고, 가로대 사이의 세로 점으로 세로를 찾은 뒤
  ㄷ: [위 가로 →] [왼 세로 ↓ + 아래 가로 →]
  ㄹ: [위 가로 → + 오른 세로 ↓] [가운데 가로 →] [왼 세로 ↓ + 아래 가로 →]
  ㅌ: [위 가로 →] [가운데 가로 →] [왼 세로 ↓ + 아래 가로 →]
로 다시 만든다. 폭은 가장 가까운 원래 점의 폭. 다시 만든 글자는 (1) 그 자모가 정답표와 맞고 (2) 검사기 판정이 나빠지지 않고
(3) IoU가 0.01 넘게 줄지 않을 때만 쓰고, 아니면 원래 글자를 둔다(이유를 fixes.json에 남김).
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
NBAR = {'ㄷ': 2, 'ㄹ': 3, 'ㅌ': 3}
RANK = {'통과': 0, '검토': 1, '오류': 2}


def jamo_strokes(c, S):
    """Indices of the strokes of the initial and of the final consonant (same rule as jamo_answer._geo)."""
    pts = np.concatenate([np.asarray(p, float)[:, :2] for p in S]); lo = pts.min(0); sz = np.maximum(pts.max(0) - lo, 1)
    cen = [(np.asarray(p, float)[:, :2].mean(0) - lo) / sz for p in S]
    ini, vow, fin = decompose(c)
    F = [i for i in range(len(S)) if fin and cen[i][1] > 0.62]
    rest = [i for i in range(len(S)) if i not in F]
    if vow in VERT: I = [i for i in rest if cen[i][0] < 0.45]
    elif vow in HORI: I = [i for i in rest if cen[i][1] < 0.45]
    else: I = [i for i in rest if cen[i][0] < 0.5 and cen[i][1] < 0.45]
    vp = vowel_parts(S, vow)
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


def rebuild(jamo, strokes, ext=False):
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
    hor = np.abs(P[:, 3]) >= np.abs(P[:, 4])
    H, V = P[hor], P[~hor]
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
    res = []
    for a in out:
        a = resample(a, 10.0)
        a = smooth_w(a, slope=1.0)
        res.append(simplify(a))
    return res


def fix_glyph(c, g, ext=False):
    """-> (new glyph or None, [(position, jamo)] rebuilt)."""
    ini, vow, fin = decompose(c)
    S = [s['p'] for s in g['s']]
    I, F = jamo_strokes(c, S)
    todo = [(idx, j, pos) for idx, j, pos in ((I, ini, '초성'), (F, fin, '받침')) if j in NBAR and idx]
    if not todo:
        return None, []
    new = [np.asarray(p, float) for p in S]; done = []
    repl = {}
    for idx, j, pos in todo:
        r = rebuild(j, [S[i] for i in idx], ext)
        if r is None:
            continue
        repl[min(idx)] = (idx, r); done.append((pos, j))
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
        want = {(pos, j) for pos, j in done}
        sel = lambda x: (('받침' if x[1] == '받침' else '초성'), x[0]) in want
        okj = all(x[2] for x in pc[c] if sel(x)); was = all(x[2] for x in pc0[c] if sel(x))
        s0 = check_glyph(c, d[c], standard_strokes(c), None)[0]; s1 = check_glyph(c, g2, standard_strokes(c), None)[0]
        io = iou_metrics([c], {c: d[c]}, FONT)[c][0]; io2 = iou_metrics([c], {c: g2}, FONT)[c][0]
        rec = {'jamo': [f'{j}({p})' for p, j in done], 'before': [s0, round(io, 4), was], 'after': [s1, round(io2, 4), okj]}
        if was:
            rec['use'] = False; rec['why'] = '원래도 정답과 같음'
        elif not okj:
            rec['use'] = False; rec['why'] = '다시 자른 것도 정답과 다름: ' + ' / '.join(f'{x[0]} {x[3]}' for x in pc[c])
        elif RANK[s1] > RANK[s0]:
            rec['use'] = False; rec['why'] = f'검사기 {s0}→{s1}: ' + '; '.join(check_glyph(c, g2, standard_strokes(c), None)[1])
        elif io2 < io - 0.01:
            rec['use'] = False; rec['why'] = f'IoU {io:.3f}→{io2:.3f}'
        else:
            rec['use'] = True
        return rec

    for c in han:
        for ext in (False, True):          # first the bars as found; then with the joins pulled to the bars
            g2, done = fix_glyph(c, d[c], ext)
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
        f'설정: ㄷㄹㅌ 가로대 k-means(2/3), 띠 0.45×간격, 8 fu 묶음, 관문 = 정답 일치·판정 안 나빠짐·IoU −0.01 이내\n'
        f'출력: glyphData_best.json sha256 {sha(outd / "glyphData_best.json")}… 고친 글자 {len(used)}: {"".join(used)}\n')
    print(f'{outd}: 시도 {len(log)}자, 고침 {len(used)}자 {"".join(used)}')
    for c, r in log.items():
        if not r['use'] and r['why'] != '원래도 정답과 같음':
            print(' 못 고침', c, r['why'][:120])


if __name__ == '__main__':
    main()
