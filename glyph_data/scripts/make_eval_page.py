"""Build data.json for the candidate comparison page (outputs/ref_eval_v1/page/).

usage: python3 scripts/make_eval_page.py NAME=LABEL=glyphData.json ...   (NAME = scores/<NAME>.csv)
"""
import csv, json, sys, subprocess
from pathlib import Path
from fontTools.ttLib import TTFont
from fontTools.pens.svgPathPen import SVGPathPen

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'outputs/ref_eval_v1/page'
font = TTFont(ROOT / 'data/chosun_gs/chosun.ttf'); gs = font.getGlyphSet(); cm = font.getBestCmap()


def outline(c):
    pen = SVGPathPen(gs, ntos=lambda v: str(round(v))); gs[cm[ord(c)]].draw(pen); return pen.getCommands()


specs = [a.split('=', 2) for a in sys.argv[1:]]
variants, chars = [], None
for name, label, path in specs:
    g = json.loads(Path(path).read_text())
    chars = chars or list(g)
    rows = {r['char']: r for r in csv.DictReader((ROOT / f'outputs/ref_eval_v1/scores/{name}.csv').open())}
    strokes, status = {}, {}
    for c in chars:
        strokes[c] = [[v for p in s['p'] for v in (round(p[0]), round(p[1]), round(p[2]))] for s in g[c]['s']]
        r = rows[c]
        rv = [x for x in r['reviews'].split(' | ') if x and not x.startswith('R10')]
        st = '오류' if r['errors'] else ('검토' if rv else '통과')
        status[c] = [st, r['errors'], ' | '.join(rv), round(float(r['iou']), 4) if r.get('iou') else None, r['strokes'], r['ref']]
    summ = json.loads((ROOT / f'outputs/ref_eval_v1/scores/{name}.json').read_text())
    variants.append({'name': name, 'label': label, 'strokes': strokes, 'status': status,
                     'iou': summ.get('iou'), 'excess': summ.get('excess'), 'missing': summ.get('missing'),
                     'count': {k: sum(v[0] == k for v in status.values()) for k in ('통과', '검토', '오류')}})
table = subprocess.run([sys.executable, str(ROOT / 'scripts/score_all.py')], capture_output=True, text=True).stdout
OUT.mkdir(parents=True, exist_ok=True)
(OUT / 'data.json').write_text(json.dumps({'chars': chars, 'outline': {c: outline(c) for c in chars},
                                           'variants': variants, 'table': table}, ensure_ascii=False, separators=(',', ':')))
print('bytes', (OUT / 'data.json').stat().st_size)
