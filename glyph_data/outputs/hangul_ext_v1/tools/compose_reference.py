"""Compose reference strokes for new syllables from the adopted (hand-checked) reference.

new = (initial+medial strokes of donor A: same initial and medial, with a final consonant if possible)
    + (final strokes of donor B: same final consonant, same medial if possible, else same vowel layout).
Only donors whose stroke count equals the standard count are used, so the stroke split is known.
Strokes are copied as they are (same font, so positions are close); Tegaki fits them to the outline.
usage: python3 compose_reference.py BASE.strokes.json CHARS OUT.strokes.json
"""
import json
import sys
from pathlib import Path

GD = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(GD / 'src'))
from gungseo_strokes.hangul import standard_strokes, CONSONANT_STROKES  # noqa: E402

CHO = 'ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ'
JUNG = 'ㅏㅐㅑㅒㅓㅔㅕㅖㅗㅘㅙㅚㅛㅜㅝㅞㅟㅠㅡㅢㅣ'
JONG = ['', 'ㄱ', 'ㄲ', 'ㄳ', 'ㄴ', 'ㄵ', 'ㄶ', 'ㄷ', 'ㄹ', 'ㄺ', 'ㄻ', 'ㄼ', 'ㄽ', 'ㄾ', 'ㄿ', 'ㅀ', 'ㅁ', 'ㅂ', 'ㅄ', 'ㅅ', 'ㅆ', 'ㅇ', 'ㅈ', 'ㅊ', 'ㅋ', 'ㅌ', 'ㅍ', 'ㅎ']
VERT, HORI = set('ㅏㅐㅑㅒㅓㅔㅕㅖㅣ'), set('ㅗㅛㅜㅠㅡ')


def split(c):
    v = ord(c) - 0xAC00
    return CHO[v // 588], JUNG[(v % 588) // 28], JONG[v % 28]


def layout(m):
    return 'v' if m in VERT else 'h' if m in HORI else 'c'


def jong_n(f):
    return sum(CONSONANT_STROKES[x] for x in f) if f and f in CONSONANT_STROKES else (
        sum(CONSONANT_STROKES[x] for x in {'ㄳ': 'ㄱㅅ', 'ㄵ': 'ㄴㅈ', 'ㄶ': 'ㄴㅎ', 'ㄺ': 'ㄹㄱ', 'ㄻ': 'ㄹㅁ', 'ㄼ': 'ㄹㅂ',
                                           'ㄽ': 'ㄹㅅ', 'ㄾ': 'ㄹㅌ', 'ㄿ': 'ㄹㅍ', 'ㅀ': 'ㄹㅎ', 'ㅄ': 'ㅂㅅ'}[f]) if f else 0)


def main():
    base_p, chars, out_p = sys.argv[1:4]
    base = json.load(open(base_p, encoding='utf-8'))
    G = base['glyphs']
    ok = {c: g for c, g in G.items() if len(c) == 1 and '가' <= c <= '힣' and len(g) == standard_strokes(c)}
    out = dict(base); out['glyphs'] = dict(G); made = []
    for c in chars:
        i, m, f = split(c)
        A = sorted((x for x in ok if split(x)[:2] == (i, m)), key=lambda x: (split(x)[2] == '', split(x)[2] != f))
        B = sorted((x for x in ok if split(x)[2] == f and f),
                   key=lambda x: (split(x)[1] != m, layout(split(x)[1]) != layout(m), split(x)[0] != i))
        if not A or (f and not B):
            print(c, 'no donor', 'A' if not A else 'B'); continue
        a = A[0]; top = G[a][:len(G[a]) - jong_n(split(a)[2])]
        bot = G[B[0]][len(G[B[0]]) - jong_n(f):] if f else []
        out['glyphs'][c] = top + bot; made.append(c)
        print(c, f'top={a} bottom={B[0] if f else "-"}', len(top) + len(bot), '/', standard_strokes(c))
    out['name'] = base.get('name', '') + '+composed'
    out['description'] = (base.get('description', '') + f' | +{len(made)} glyphs composed from adopted-reference donors: {"".join(made)}').strip(' |')
    json.dump(out, open(out_p, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))


main()
