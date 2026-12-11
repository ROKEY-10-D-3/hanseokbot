"""Collect candidate scores (outputs/ref_eval_v1/scores/*.json) into a ranked Markdown table.

Ranking (docs/EVALUATION.md §3): fewer 오류, then more 통과; candidates whose mean IoU is more than 0.005 below
the default baseline are marked as failing the shape guard.
usage: python3 scripts/score_all.py [--dir SCORES_DIR ...] [names...]   (default: every scores/*.json with IoU)
  --dir may be repeated to compare candidates scored in different runs
"""
import json, sys
from pathlib import Path

args = sys.argv[1:]
dirs = [Path(args[i + 1]) for i, a in enumerate(args) if a == '--dir']
names = [a for i, a in enumerate(args) if a != '--dir' and (i == 0 or args[i - 1] != '--dir')]
dirs = dirs or [Path(__file__).resolve().parents[1] / 'outputs/ref_eval_v1/scores']
found = {p.stem: p.parent for d in dirs for p in d.glob('*.json')}
names = names or sorted(found)
rows = [json.loads((found[n] / f'{n}.json').read_text()) for n in names]
rows = [r for r in rows if 'iou' in r]
import csv
from collections import Counter
for r in rows:  # R10 (Tegaki warnings) is not available for every candidate -> recount status without it
    st = Counter(); hits = Counter()
    for g in csv.DictReader((found[r['name']] / f"{r['name']}.csv").open()):
        rv = [x for x in g['reviews'].split(' | ') if x and not x.startswith('R10')]
        st['오류' if g['errors'] else ('검토' if rv else '통과')] += 1
        hits.update(x.split()[0] for x in g['errors'].split(' | ') if x)
    r.update(st); r['err_hits'] = dict(hits)
base = next(r['iou'] for r in rows if r['name'] == 'default')
rows.sort(key=lambda r: (r['iou'] < base - 0.005, r['오류'], -r['통과']))
print('| 순위 | 후보 | 통과 | 검토 | 오류 | 획 수=기준 | IoU | 넘침 | 부족 | 형상 기준 | 오류 규칙별 글자 수 |')
print('|---|---|---|---|---|---|---|---|---|---|---|')
for i, r in enumerate(rows, 1):
    ok = '통과' if r['iou'] >= base - 0.005 else '탈락'
    print(f"| {i} | {r['name']} | {r['통과']} | {r['검토']} | {r['오류']} | {r['count_eq']} | {r['iou']:.4f} | "
          f"{100*r['excess']:.2f}% | {100*r['missing']:.2f}% | {ok} | "
          + ' '.join(f'{k}:{v}' for k, v in sorted(r['err_hits'].items())) + ' |')
