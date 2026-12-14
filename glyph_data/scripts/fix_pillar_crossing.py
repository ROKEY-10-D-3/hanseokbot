"""Fix X3 (a stroke carried across a vowel pillar) so strokes follow the real writing order.

  python3 scripts/fix_pillar_crossing.py IN_glyphData.json OUT_glyphData.json [--chars 나다]

Example 나: Tegaki ends ㄴ halfway and starts stroke 3 there, so stroke 3 runs ㄴ's tail -> across ㅏ -> tick (a '+').
Real order: ㄴ (to the pillar), ㅏ pillar, tick (from the pillar). For each crossing (checker.pillar_crossings):
  - split the crossing stroke at the pillar: the left part ends at x = pillar - half width / 2 (inside the pillar ink),
    the right part (tick) starts at the pillar centre;
  - if the crossing stroke starts where an earlier stroke ends, the left part is appended to that stroke;
  - a pillar drawn in two pieces (next piece starts within a width below its end, going down) becomes one stroke;
  - if the rest of the tick is already a separate stroke starting where the right part ends, the two are joined;
  - the tick goes right after the pillar (after other ticks of the pillar that start higher).
Points are never moved; the only new points are the two split points interpolated on the original segment.
Changed glyphs get "fix": "X3". A fix that adds a checker rule the glyph did not have before is not applied
(the glyph is listed for hand repair, e.g. 탈 whose pillar runs on into the ㄹ final). Glyphs whose vowel has no pillar (ㅗㅛㅜㅠㅡ) are not touched (as in the checker).
"""
import argparse
import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from gungseo_strokes.checker import check_glyph, pillar_crossings, pillars  # noqa: E402
from gungseo_strokes.hangul import decompose, HORI, standard_strokes  # noqa: E402


def _interp(a, b, x):
    t = 0.0 if b[0] == a[0] else (x - a[0]) / (b[0] - a[0])
    return [round(a[i] + t * (b[i] - a[i]), 2) for i in range(3)]


def _sub(st, pts, idx_map):
    """Copy of stroke dict with new points; nib entries remapped (dropped if their point is gone)."""
    out = copy.deepcopy(st); out['p'] = pts
    if 'n' in st:
        out['n'] = [[idx_map[e[0]], *e[1:]] for e in st['n'] if e[0] in idx_map]
        if not out['n']:
            del out['n']
    return out


def split_stroke(st, xm, hw, y0, y1):
    """-> (left stroke, right stroke) or None. Split at the first left->right pass of x = xm inside the pillar span."""
    p = st['p']
    for i in range(1, len(p)):
        a, b = p[i - 1], p[i]
        if a[0] < xm <= b[0] and y0 < (a[1] + b[1]) / 2 < y1 and any(q[0] < xm - hw for q in p[:i]):
            xl = xm - hw / 2
            j = next((k for k in range(i, 0, -1) if p[k - 1][0] < xl), None)   # segment holding xl
            if j is None:
                return None
            left = p[:j] + [_interp(p[j - 1], p[j], xl)]
            right = [_interp(a, b, xm)] + [q for q in p[i:]]
            lmap = {k: k for k in range(j)}
            rmap = {k: k - i + 1 for k in range(i, len(p))}
            return _sub(st, left, lmap), _sub(st, right, rmap)
    return None


def _join(a, b):
    """Stroke a followed by stroke b as one stroke (b's first point dropped if it repeats a's last)."""
    out = copy.deepcopy(a); bp = b['p']
    skip = 1 if abs(bp[0][0] - a['p'][-1][0]) < 1e-6 and abs(bp[0][1] - a['p'][-1][1]) < 1e-6 else 0
    n0 = len(a['p']) - skip
    out['p'] = a['p'] + bp[skip:]
    if 'n' in b:
        out['n'] = out.get('n', []) + [[e[0] + n0, *e[1:]] for e in b['n'] if e[0] >= skip]
    return out


def _near(p, q, tol):
    return abs(p[0] - q[0]) < tol and abs(p[1] - q[1]) < tol


def fix_glyph(c, g):
    if decompose(c)[1] in HORI:
        return None
    g = copy.deepcopy(g); S = g['s']; changed = False
    for _ in range(4):
        hits = pillar_crossings([s['p'] for s in S])
        if not hits:
            break
        k, m = hits[0]
        # a pillar drawn in two pieces (next piece starts within a width of its end and goes down): one stroke
        pe = S[m]['p'][-1]
        r2 = next((i for i, s in enumerate(S) if i not in (m, k) and _near(s['p'][0], pe, max(30, pe[2]))
                   and s['p'][0][1] > pe[1] - 5 and s['p'][-1][1] > s['p'][0][1]), None)
        if r2 is not None:
            S[m] = _join(S[m], S[r2]); del S[r2]
            m -= r2 < m; k -= r2 < k
        pillar = S[m]
        _, xm, hw, y0, y1 = next(x for x in pillars([s['p'] for s in S]) if x[0] == m)
        r = split_stroke(S[k], xm, hw, y0 + 0.15 * (y1 - y0), y1)
        if r is None:
            break
        left, right = r
        start = S[k]['p'][0]
        j = next((j for j in range(k) if _near(S[j]['p'][-1], start, 3)), None)
        if j is not None:                       # pattern 나: stroke k = tail of stroke j + tick
            S[j] = _join(S[j], left); del S[k]
        else:                                   # pattern 낙: stroke k = whole consonant stroke + tick
            S[k] = left
        end = right['p'][-1]
        q = next((i for i, s in enumerate(S) if s is not pillar and _near(s['p'][0], end, max(10, end[2] / 2))), None)
        if q is not None:                       # the rest of the tick is already its own stroke: join them
            right = _join(right, S.pop(q))
        mi = next(i for i, s in enumerate(S) if s is pillar)
        pos = mi + 1
        while pos < len(S) and abs(S[pos]['p'][0][0] - xm) < 2.5 * hw and S[pos]['p'][0][1] < right['p'][0][1]:
            pos += 1                            # ticks of this pillar that start higher go first
        S.insert(pos, right)
        changed = True
    if not changed:
        return None
    g['fix'] = 'X3'
    return g


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('src', type=Path); ap.add_argument('out', type=Path); ap.add_argument('--chars')
    a = ap.parse_args()
    d = json.loads(a.src.read_text(encoding='utf-8')); out = dict(d); fixed, left, skipped = [], [], []
    for c, g in d.items():
        if a.chars and c not in a.chars:
            continue
        if not ('가' <= c <= '힣'):
            continue
        ng = fix_glyph(c, g)
        if ng is None:
            continue
        rules = lambda gg: {x.split()[0] for part in check_glyph(c, gg, standard_strokes(c), None)[1:3] for x in part}
        new = rules(ng) - rules(g)
        if new:
            skipped.append(f'{c}({",".join(sorted(new))})')
            continue
        out[c] = ng; fixed.append(c)
        if pillar_crossings([s['p'] for s in ng['s']]):
            left.append(c)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(out, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    print(f'고침 {len(fixed)}자: {"".join(fixed)}')
    if skipped:
        print(f'새 규칙이 생겨 안 고침(손으로) {len(skipped)}자: {" ".join(skipped)}')
    if left:
        print(f'아직 가로지름 {len(left)}자: {"".join(left)}')


if __name__ == '__main__':
    main()
