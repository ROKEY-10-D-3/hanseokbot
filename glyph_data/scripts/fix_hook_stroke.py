"""Fix X4 (a ㄷ·ㅌ·ㄹ middle bar drawn right -> left and carried on into the ㄴ part) so the stroke follows the
real writing order: the bar left -> right, then ㄴ from the bar's left end.

  python3 scripts/fix_hook_stroke.py IN_glyphData.json OUT_glyphData.json [--chars 트두]

Example 트: Tegaki's stroke 2 starts at the right end of the middle bar, runs left, turns down and goes right
along the bottom (one stroke, bar backwards). For each hit (checker.hook_reversals, glyphs with ㄷㄸㅌㄹ only):
  - split the stroke at the left turn point;
  - the bar part is reversed (now left -> right) and goes first, the ㄴ part (from the turn point) right after.
Points are never moved or added (the turn point is kept in both parts). Changed glyphs get "fix" + "X4".
A fix that adds a checker rule the glyph did not have before is not applied (listed for hand repair).
"""
import argparse
import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src')); sys.path.insert(0, str(ROOT / 'scripts'))
from gungseo_strokes.checker import BAR_JAMO, check_glyph, hook_reversals  # noqa: E402
from gungseo_strokes.hangul import decompose, standard_strokes  # noqa: E402
from fix_pillar_crossing import _sub  # noqa: E402


def split_hook(st, k):
    """-> (bar stroke left -> right, ㄴ stroke) split at point index k."""
    p = st['p']
    bar = [list(q) for q in p[:k + 1]][::-1]
    bmap = {i: k - i for i in range(k + 1)}
    tail = [list(q) for q in p[k:]]
    tmap = {i: i - k for i in range(k, len(p))}
    return _sub(st, bar, bmap), _sub(st, tail, tmap)


def fix_glyph(c, g):
    """-> fixed copy of glyph g, or None if nothing to fix."""
    ini, _, fin = decompose(c)
    if not set(ini + (fin or '')) & BAR_JAMO:
        return None
    g = copy.deepcopy(g); changed = False
    for _ in range(4):                                  # one hit per pass (indices shift after a split)
        hits = hook_reversals([s['p'] for s in g['s']])
        if not hits:
            break
        i, k = hits[0]
        g['s'][i:i + 1] = list(split_hook(g['s'][i], k)); changed = True
    if not changed:
        return None
    g['fix'] = (g.get('fix', '') + ' X4').strip()
    return g


def _rules(c, g):
    st, err, rev, _ = check_glyph(c, g, standard_strokes(c), [])
    return {m.split()[0] for m in err + rev}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('src', type=Path); ap.add_argument('out', type=Path); ap.add_argument('--chars')
    a = ap.parse_args()
    data = json.loads(a.src.read_text(encoding='utf-8'))
    out = dict(data); fixed, skipped = [], []
    for c, g in data.items():
        if not ('가' <= c <= '힣') or (a.chars and c not in a.chars):
            continue
        new = fix_glyph(c, g)
        if new is None:
            continue
        added = _rules(c, new) - _rules(c, g) - {'X4'}
        if added:
            skipped.append(f'{c}({",".join(sorted(added))})'); continue
        out[c] = new; fixed.append(c)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(out, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    print(f'고침 {len(fixed)}자: {"".join(fixed)}')
    if skipped:
        print(f'새 규칙이 생겨 안 고침(손으로) {len(skipped)}자: {" ".join(skipped)}')


if __name__ == '__main__':
    main()
