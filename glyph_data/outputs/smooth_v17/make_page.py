"""v16·v17 비교 페이지(한 파일) 만들기. usage (glyph_data/에서): python3 outputs/smooth_v17/make_page.py"""
import json
from fontTools.ttLib import TTFont
from fontTools.pens.svgPathPen import SVGPathPen
A, B = (json.load(open(f'outputs/smooth_{v}/glyphData_best_hangul.json')) for v in ('v16', 'v17'))
font = TTFont('data/chosun_gs/chosun.ttf'); gs = font.getGlyphSet(); cm = font.getBestCmap()
def path(c):
    p = SVGPathPen(gs, ntos=lambda v: str(round(v))); gs[cm[ord(c)]].draw(p); return p.getCommands()
pack = lambda g: [[[round(v) for v in q[:3]] for q in s['p']] for s in g['s']]
D = {c: {'o': path(c), 'b': pack(B[c])} for c in B}
ch = ''.join(c for c in '달월활율윌률될훨' if A[c] != B[c])
assert set(ch) == {c for c in A if A[c] != B[c]}
for c in ch: D[c]['a'] = pack(A[c])
html = open('outputs/smooth_v17/page_template.txt', encoding='utf-8').read()
html = html.replace('/*DATA*/null', json.dumps(D, ensure_ascii=False, separators=(',', ':'))).replace('/*CHANGED*/', ch)
open('outputs/smooth_v17/compare_v16_v17.html', 'w', encoding='utf-8').write(html)
print(len(D), '자', round(len(html) / 1e6, 2), 'MB')
