"""smooth_v17 후보: ㄹ 받침 8자의 모음 기둥이 ㄹ 안까지 내려간 것을 고친다 (2026-12-17).

기둥 굵기가 가장 가는 곳(ㄹ과 이어지는 목)에서 기둥을 끊고, 그 아래 점은 ㄹ 첫 획(ㄱ 모양)의 세로 부분으로 옮긴다.
획 개수·순서·방향과 나머지 글자는 smooth_v16 그대로. 점을 새로 만들지 않는다.
usage (glyph_data/에서): python3 outputs/smooth_v17/make_v17.py
"""
import json
from pathlib import Path
import numpy as np
SRC, OUT = Path('outputs/smooth_v16'), Path('outputs/smooth_v17')
# 글자: (기둥 획, ㄹ 첫 획, ㄹ 둘째 획) — 1부터
FIX = {'율': (4, 5, 6), '윌': (4, 5, 6), '월': (5, 6, 7), '률': (6, 7, 8), '될': (5, 6, 7), '달': (3, 5, 6), '활': (6, 8, 9), '훨': (7, 8, 9)}


def fix(g, i, j, k):
    s = g['s']; a, b, c = (np.array(s[n - 1]['p'], float) for n in (i, j, k))
    top = b[:, 1].min()                                   # ㄹ 첫 가로획의 가장 높은 곳
    near = np.where((a[:, 1] > top - 130) & (a[:, 1] < top + 40))[0]
    neck = near[a[near, 2].argmin()]                      # 가장 가는 곳 = 목
    right = np.where(b[:, 0] > (b[:, 0].min() + b[:, 0].max()) / 2)[0]
    horiz = b[:right[b[right, 1].argmin()] + 1]           # 세로로 꺾이기 전 = 오른쪽 위 모서리까지
    end = c[-1, 1] - 12                                   # ㄹ 둘째 가로획에 닿는 곳까지
    tail = a[neck + 1:]; tail = tail[(tail[:, 1] > horiz[-1, 1] + 8) & (tail[:, 1] < end)]
    assert len(tail) >= 2 and len(horiz) >= 4
    for n, p in ((i, a[:neck + 1]), (j, np.vstack([horiz, tail]))):
        s[n - 1]['p'] = [[round(float(v), 1) for v in q] for q in p]
    return round(float(a[neck, 1])), len(tail)


if __name__ == '__main__':
    for f in ('glyphData_best.json', 'glyphData_best_hangul.json'):
        d = json.loads((SRC / f).read_text())
        log = {c: fix(d[c], *v) for c, v in FIX.items()}
        (OUT / f).write_text(json.dumps(d, ensure_ascii=False, separators=(',', ':')))
    print('글자: (끊은 높이 y, 옮긴 점 수)', log)
