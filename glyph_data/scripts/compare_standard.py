"""표준 획순(hangul-writer, data/references/hangul-writer-650.strokes.json, MIT)과 획 순서·방향 비교 (2026-12-14).

usage: python3 scripts/compare_standard.py OUT_DIR 이름=glyphData.json [이름=glyphData.json ...]
획 수가 같은 글자만 순서를 본다. 글자 상자로 정규화한 (시작, 끝, 가운데) 점 거리로 우리 획과 표준 획을 짝짓고(헝가리안,
뒤집어도 봄), 짝이 i↔i가 아니면 '순서', 짝의 시작→끝 방향이 120° 넘게 다르면 '거꾸로'(짧은 획·닫힌 ㅇ 제외).
위치·비율은 궁서체와 달라도 된다. 같은 방향 획끼리 바뀐 것(ㅂ 왼/오른 세로, ㅕ 위/아래 곁획)은 검사기·자모 정답표가 못 잡아 이걸로 본다.
자동 판정이므로 걸린 글자는 그림으로 확인한다(예: 먹은 오탐).
결과: OUT_DIR/compare.json {이름: {글자: [ok|count|order, 설명]}}, 표준 출력에 요약
"""
import json, math, sys
from pathlib import Path
import numpy as np
from scipy.optimize import linear_sum_assignment

ROOT = Path(__file__).resolve().parents[1]
HW = ROOT / 'data/references/hangul-writer-650.strokes.json'


def norm(strokes):
    P = [np.asarray(p, float)[:, :2] for p in strokes]
    a = np.concatenate(P); lo = a.min(0); sz = np.maximum(a.max(0) - lo, 1)
    return [(p - lo) / sz for p in P]


def cost(a, b):
    m = np.hypot(*(a[len(a) // 2] - b[len(b) // 2]))
    same = np.hypot(*(a[0] - b[0])) + np.hypot(*(a[-1] - b[-1]))
    flip = np.hypot(*(a[0] - b[-1])) + np.hypot(*(a[-1] - b[0]))
    return min(same, flip) + m


def ang(p):
    d = p[-1] - p[0]; return math.degrees(math.atan2(d[1], d[0])), float(np.hypot(*d))


def compare(h, o):
    if len(h) != len(o):
        return 'count', f'{len(o)}획 (표준 {len(h)})'
    H, O = norm(h), norm(o)
    ri, ci = linear_sum_assignment(np.array([[cost(a, b) for b in H] for a in O]))
    msg = []
    sw = [(i + 1, j + 1) for i, j in zip(ri, ci) if i != j]
    if sw:
        msg.append('순서 ' + ' '.join(f'{i}→표준{j}' for i, j in sw))
    for i, j in zip(ri, ci):
        ta, la = ang(O[i]); tb, lb = ang(H[j])
        if la > 0.15 and lb > 0.15 and abs((ta - tb + 180) % 360 - 180) > 120:
            msg.append(f'{i + 1}획 거꾸로')
    return ('ok', '') if not msg else ('order', '; '.join(msg))


def main():
    out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
    hw = json.loads(HW.read_text())['glyphs']
    res = {}
    for spec in sys.argv[2:]:
        name, path = spec.split('=', 1); d = json.loads(Path(path).read_text())
        res[name] = {c: compare(hw[c], [s['p'] for s in d[c]['s']]) for c in hw if c in d and '가' <= c <= '힣'}
    (out / 'compare.json').write_text(json.dumps(res, ensure_ascii=False, indent=0))
    for name, r in res.items():
        k = {t: [c for c, v in r.items() if v[0] == t] for t in ('ok', 'count', 'order')}
        print(f'{name}: {len(r)}자  일치 {len(k["ok"])}  획 수 다름 {len(k["count"])}  순서·방향 다름 {len(k["order"])}')
        print('  순서·방향 다름:', ''.join(k['order']))


if __name__ == '__main__':
    main()
