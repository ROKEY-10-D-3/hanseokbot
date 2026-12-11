"""Pick per glyph among candidates (fewest errors, then reviews, then IoU), retime, write glyphData.
usage: python3 assemble.py OUT.json NAME=POST_glyphData.json ... auto:NAME=AUTOFIX.json ... [--hand HAND.json] [--force c=NAME ...]
--force c=NAME: use that candidate for char c (after looking at the plots).
HAND.json (optional): {char: [[ [x,y,w], ... ], ...]} hand/trace strokes that override everything."""
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import check, iou  # noqa: E402

args = sys.argv[1:]
hand = {}
if '--hand' in args:
    i = args.index('--hand'); hand = json.load(open(args[i + 1], encoding='utf-8')); del args[i:i + 2]
force = {}
while '--force' in args:
    i = args.index('--force'); c, n = args[i + 1].split('='); force[c] = n; del args[i:i + 2]
out_p, *srcs = args
post, cands = {}, {}
for sp in srcs:
    auto = sp.startswith('auto:'); name, path = sp.removeprefix('auto:').split('=', 1)
    for c, g in json.load(open(path, encoding='utf-8')).items():
        if auto:
            cands[c].append((f"{name} " + '+'.join(g['ops']), g['s']))
        else:
            post.setdefault(c, g)
            cands.setdefault(c, []).append((name, [[q[:3] for q in s['p']] for s in g['s']]))
L = lambda p: sum(math.dist(p[i][:2], p[i + 1][:2]) for i in range(len(p) - 1))
out = {}
for c in post:
    if c in hand:
        src, st = 'hand', hand[c]
    elif c in force:
        src, st = next(x for x in cands[c] if x[0].split()[0] == force[c])
    else:
        def score(x):
            s, e, r = check(c, x[1]); return (len(e), len(r), -iou(c, x[1]))
        src, st = min(cands[c], key=score)
    t = 0.0; S = []
    for p in st:
        a = round(L(p) / 3000, 3); S.append({'p': [[round(v, 2) for v in q[:3]] for q in p], 'd': round(t, 3), 'a': a}); t += a + 0.15
    out[c] = {'w': post[c]['w'], 't': round(t - 0.15, 3), 's': S}
    out[c]['source'] = src
    if src.split()[0] not in ('hw', 'composed'):
        out[c]['manual'] = True
    s, e, r = check(c, st)
    print(c, s, f'{iou(c, st):.4f}', src, e, r)
json.dump(out, open(out_p, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
