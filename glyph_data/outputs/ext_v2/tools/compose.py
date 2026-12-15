"""새 글자 레퍼런스 조합 (ext_v2, 2026-12-15). hangul_ext_v1/tools/compose_reference.py를 넓힌 것.

1) 윗부분+받침: 새 글자 = (초성+중성이 같은 글자의 윗부분 획) + (받침이 같은 글자의 받침 획)
2) 윗부분 재료가 없으면(C 묶음): (초성이 같고 모음 배치(세로/가로/섞임, 섞임은 가로로 대신 가능)가 같은 글자의 초성 획)
   + (중성이 같은 글자의 모음 획) + 받침 획
자모별 획 수는 표준 획 수(standard_strokes)의 차로 셈: 받침 = 글자 − 받침 뺀 글자, 모음 = 'ㅇ+모음' − 1.
재료는 획 수가 표준과 같은 글자만 쓴다. 획을 그대로 옮길 뿐(같은 폰트라 위치가 비슷), Tegaki가 외곽선에 맞춘다.
usage: python3 compose.py BASE.strokes.json CHARS OUT.strokes.json
"""
import json
import sys
from pathlib import Path

GD = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(GD / 'src'))
from gungseo_strokes.hangul import standard_strokes  # noqa: E402

VERT, HORI = set('ㅏㅐㅑㅒㅓㅔㅕㅖㅣ'), set('ㅗㅛㅜㅠㅡ')
JUNG = 'ㅏㅐㅑㅒㅓㅔㅕㅖㅗㅘㅙㅚㅛㅜㅝㅞㅟㅠㅡㅢㅣ'


def dec(c):
    v = ord(c) - 0xAC00
    return v // 588, (v % 588) // 28, v % 28


def syl(i, m, f=0):
    return chr(0xAC00 + i * 588 + m * 28 + f)


def lay(m):
    j = JUNG[m]
    return 'v' if j in VERT else 'h' if j in HORI else 'c'


def n_fin(c):
    i, m, f = dec(c)
    return standard_strokes(c) - standard_strokes(syl(i, m)) if f else 0


def n_vow(m):
    return standard_strokes(syl(11, m)) - 1  # ㅇ = 1획


def main():
    base_p, chars, out_p = sys.argv[1:4]
    base = json.load(open(base_p, encoding='utf-8'))
    G = base['glyphs']
    ok = {c: g for c, g in G.items() if len(c) == 1 and '가' <= c <= '힣' and len(g) == standard_strokes(c)}
    out = dict(base); out['glyphs'] = dict(G); made = {}
    for c in chars:
        i, m, f = dec(c)
        A = sorted((x for x in ok if dec(x)[:2] == (i, m)), key=lambda x: (dec(x)[2] == 0, dec(x)[2] != f))
        B = sorted((x for x in ok if f and dec(x)[2] == f),
                   key=lambda x: (dec(x)[1] != m, lay(dec(x)[1]) != lay(m), dec(x)[0] != i))
        if f and not B:
            print(c, '받침 재료 없음'); continue
        bot = G[B[0]][len(G[B[0]]) - n_fin(B[0]):] if f else []
        if A:
            a = A[0]; top = G[a][:len(G[a]) - n_fin(a)]; how = f'top={a}'
        else:
            # 초성: 모음 배치가 같은 글자 우선, 없으면 섞임(ㅘ ㅝ ㅟ…) 글자는 가로 모음(ㅗ ㅜ) 글자의 초성
            I = sorted((x for x in ok if dec(x)[0] == i and (lay(dec(x)[1]) == lay(m) or (lay(m) == 'c' and lay(dec(x)[1]) == 'h'))),
                       key=lambda x: (lay(dec(x)[1]) != lay(m), dec(x)[2] != 0, dec(x)[2] != f))
            V = sorted((x for x in ok if dec(x)[1] == m), key=lambda x: (dec(x)[2] != 0, dec(x)[0] != 11))
            if not I or not V:
                print(c, '초성/모음 재료 없음', 'I' if not I else 'V'); continue
            ni = len(G[I[0]]) - n_fin(I[0]) - n_vow(dec(I[0])[1])
            v0 = len(G[V[0]]) - n_fin(V[0]) - n_vow(m)
            top = G[I[0]][:ni] + G[V[0]][v0:v0 + n_vow(m)]; how = f'cho={I[0]} jung={V[0]}'
        out['glyphs'][c] = top + bot; made[c] = how + (f' jong={B[0]}' if f else '')
        n = len(top) + len(bot)
        print(c, made[c], n, '/', standard_strokes(c), '' if n == standard_strokes(c) else '획 수 다름')
    out['name'] = base.get('name', '') + '+composed'
    out['description'] = (base.get('description', '') + f' | +{len(made)} composed: {"".join(made)}').strip(' |')
    json.dump(out, open(out_p, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    json.dump(made, open(Path(out_p).with_suffix('.donors.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)


main()
