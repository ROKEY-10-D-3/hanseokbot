"""Score a Tegaki glyphData with the stroke checker (+ optional round-pen IoU).

usage: python3 scripts/evaluate.py NAME glyphData.json [--report stroke_order_report.json] [--iou] [--out DIR]
writes DIR/NAME.csv (per glyph) and DIR/NAME.json (summary). Default DIR: outputs/ref_eval_v1/scores
"""
import argparse, csv, json, sys
from collections import Counter
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from gungseo_strokes.checker import check_glyph, iou_metrics  # noqa: E402
from gungseo_strokes.hangul import standard_strokes  # noqa: E402
FONT = ROOT / 'data/chosun_gs/chosun.ttf'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('name'); ap.add_argument('glyphs', type=Path)
    ap.add_argument('--report', type=Path); ap.add_argument('--iou', action='store_true')
    ap.add_argument('--out', type=Path, default=ROOT / 'outputs/ref_eval_v1/scores')
    a = ap.parse_args()
    data = json.loads(a.glyphs.read_text())
    canon = {c: standard_strokes(c) for c in data}
    warn = {}
    if a.report and a.report.exists():
        warn = {g['char']: g.get('warnings') or [] for g in json.loads(a.report.read_text())['glyphs']}
    ious = iou_metrics(list(data), data, FONT) if a.iou else {}
    rows = []
    for c in data:
        st, e, r, inf = check_glyph(c, data[c], canon[c], warn.get(c))
        row = {'char': c, 'status': st, 'strokes': len(data[c]['s']), 'ref': canon[c],
               'errors': ' | '.join(e), 'reviews': ' | '.join(r), 'info': ' | '.join(inf)}
        if c in ious: row.update(iou=ious[c][0], excess=ious[c][1], missing=ious[c][2])
        rows.append(row)
    a.out.mkdir(parents=True, exist_ok=True)
    with (a.out / f'{a.name}.csv').open('w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    summ = {'name': a.name, 'glyphs': str(a.glyphs), 'n': len(rows)}
    for s in ('통과', '검토', '오류'): summ[s] = sum(r['status'] == s for r in rows)
    summ['count_eq'] = sum(r['strokes'] == r['ref'] for r in rows)
    summ['rule_hits'] = dict(Counter(x.split()[0] for r in rows for x in (r['errors'] + ' | ' + r['reviews']).split(' | ') if x))
    if ious:
        for k in ('iou', 'excess', 'missing'): summ[k] = float(np.mean([r[k] for r in rows]))
    (a.out / f'{a.name}.json').write_text(json.dumps(summ, ensure_ascii=False, indent=1))
    print(json.dumps(summ, ensure_ascii=False))


if __name__ == '__main__':
    main()
