"""Run stroke_fix_v1's autofix beam search (cut/reorder/reverse/merge only, no new points) on this run's glyphs.
usage: python3 run_autofix.py CHARS OUT.json [--depth N] [--beam N] [--iou-drop X]"""
import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))                                              # our common.py first
sys.path.insert(1, str(HERE.parents[1] / 'stroke_fix_v1' / 'tools' / 'fix'))
from common import F, check, iou  # noqa: E402
from autofix import search  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument('chars'); ap.add_argument('out')
ap.add_argument('--depth', type=int, default=4); ap.add_argument('--beam', type=int, default=8)
ap.add_argument('--iou-drop', type=float, default=0.012)
a = ap.parse_args()
out = {}
for ch in a.chars:
    st = [[list(q[:3]) for q in s['p']] for s in F[ch]['s']]
    b0 = iou(ch, st); s0 = check(ch, st)
    (k, ni, hist, nst, inf), _ = search(ch, st, beam=a.beam, depth=a.depth, min_iou=b0 - a.iou_drop)
    out[ch] = {'ops': hist, 'status': inf[0], 'err': inf[1], 'rev': inf[2], 'iou': -ni, 'iou0': b0, 'status0': s0[0], 's': nst}
    print(ch, s0[0], '->', inf[0], f'{b0:.4f}->{-ni:.4f}', hist, inf[1], inf[2], flush=True)
json.dump(out, open(a.out, 'w', encoding='utf-8'), ensure_ascii=False)
