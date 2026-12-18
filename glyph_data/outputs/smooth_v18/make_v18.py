"""smooth_v18 후보: ㅌ 가운데 가로 2자(탈 텔) + ㄹ 받침 기둥 끝 통일 (2026-12-18).

1) ㄹ 받침 + 기둥 있는 모음(ㅗㅛㅜㅠㅡ 빼고)의 글자: 오른쪽 모음 기둥(ㅐ·ㅔ는 바깥 기둥)을
   - 목(ㄹ 윗선 근처에서 가장 가는 곳)까지는 그대로 두고,
   - 목부터 ㄹ 윗선(ㄹ 첫 획의 가장 높은 y)까지는 목 굵기로 잇고, ㄹ 윗선에서 끝낸다.
   - 기둥이 윗선 위에서 끊겨 있으면 ㄹ 오른쪽 위 모서리 쪽으로 늘린다.
   v17까지는 기둥 끝이 글자마다 ㄹ 안으로 17~32 들어가거나(끝이 다시 굵어져 ㄹ 모서리를 두 번 칠함),
   윗선에 닿거나, 목에서 끊겨 35~59 떨어져 있었다(달 될 월 윌 활 첼 훨).
2) 탈: ㅌ 가운데 가로가 x=233에서 시작 → 탁의 가운데 가로 앞부분(x<230)을 높이만 맞춰 앞에 붙임.
3) 텔: ㅌ 가운데 가로가 ㅔ 곁획 앞(x=396)까지 감 → 텐처럼 가장 굵은 끝(x<=303)에서 끊음.
4) ㅌ 38자(초성 34 + 받침 같 끝 맡 붙): 셋째 획(왼쪽 세로↓ + 아래 가로→)이 가운데 가로 위에서 시작하게 통일.
   시작점~가운데 가로 중심선 거리가 0~41로 달랐다(탁·터·텐 <=10 붙음, 토 41·턴 36·팅 35·특 33은 가로 아래에서 시작).
   12보다 멀면 가운데 가로 중심선에서 가장 가까운 점을 새 시작점으로 하고 원래 시작점까지 점을 채움(굵기 = 원래 시작 굵기).
획 개수·순서·방향은 그대로. 나머지 글자와 한글 아닌 항목은 smooth_v17 그대로.
usage (glyph_data/에서): python3 outputs/smooth_v18/make_v18.py
"""
import json
from pathlib import Path
import numpy as np

SRC, OUT = Path('outputs/smooth_v17'), Path('outputs/smooth_v18')
JUNG = 'ㅏㅐㅑㅒㅓㅔㅕㅖㅗㅘㅙㅚㅛㅜㅝㅞㅟㅠㅡㅢㅣ'
STEP = 22.0   # 새 점 간격(fu), 기존 점 간격과 비슷하게


def r1(p):
    return [[round(float(v), 1) for v in q] for q in p]


def pillar_end(g):
    s = g['s']; P = [np.array(x['p'], float) for x in s]
    top = P[-3][:, 1].min()                                   # ㄹ 첫 획(ㄱ 모양)의 윗선
    cand = [i for i, p in enumerate(P[:-3]) if np.ptp(p[:, 1]) > 300]
    if not cand:
        return None
    i = max(cand, key=lambda n: P[n][-1, 0])                  # 오른쪽 기둥(ㅐ·ㅔ는 바깥 기둥) = ㄹ 모서리와 이어지는 기둥
    r = P[-3]; corner = r[r[:, 1] < top + 30][:, 0].max()     # ㄹ 오른쪽 위 모서리 x
    a = P[i]; before = a[:, 1].max() - top
    near = np.where((a[:, 1] > top - 130) & (a[:, 1] < top + 40))[0]
    neck = near[a[near, 2].argmin()] if len(near) else len(a) - 1
    w = a[neck, 2]; out = list(a[:neck + 1])
    if a[neck, 1] >= top:                                     # 목이 이미 ㄹ 윗선 아래: 윗선에서 끊기
        k = np.where(a[:, 1] >= top)[0][0]; t = (top - a[k - 1, 1]) / (a[k, 1] - a[k - 1, 1])
        out = list(a[:k]) + [np.array([*(a[k - 1, :2] + t * (a[k, :2] - a[k - 1, :2])), min(w, a[k - 1, 2])])]
    else:
        rest = a[neck + 1:]; rest = rest[rest[:, 1] < top]      # 목 아래 ~ 윗선 위의 원래 점(굵기는 목 굵기로)
        out += [np.array([x, y, w]) for x, y, _ in rest]
        last = out[-1]
        if rest.size and neck + 1 + len(rest) < len(a):        # 원래 점이 윗선 넘어감 → 그 방향으로 윗선까지
            nxt = a[neck + 1 + len(rest)]
            t = (top - last[1]) / (nxt[1] - last[1]); end = last[:2] + t * (nxt[:2] - last[:2])
        else:                                                  # 기둥이 윗선 위에서 끝남 → ㄹ 모서리 쪽으로 연장
            end = np.array([(last[0] + corner) / 2, top])      # 기둥 끝과 모서리 사이 가운데로
        n = int(np.ceil(np.linalg.norm(end - last[:2]) / STEP))
        out += [np.array([*(last[:2] + (end - last[:2]) * k / n), w]) for k in range(1, n + 1)]
    s[i]['p'] = r1(out)
    return i + 1, round(float(before)), round(float(w))


def fix_tal(d):
    tak = np.array(d['탁']['s'][1]['p'], float); p = d['탈']['s'][1]['p']
    dy = p[0][1] - np.interp(p[0][0], tak[:, 0], tak[:, 1])
    d['탈']['s'][1]['p'] = r1([[x, y + dy, w] for x, y, w in tak if x < p[0][0] - 3]) + p


def fix_tel(d):
    d['텔']['s'][1]['p'] = [q for q in d['텔']['s'][1]['p'] if q[0] <= 303.5]


def nearest_on(poly, q):
    best = None
    for a, b in zip(poly[:-1], poly[1:]):
        e = b - a; t = np.clip(np.dot(q - a, e) / max(np.dot(e, e), 1e-9), 0, 1); p = a + t * e
        if best is None or np.linalg.norm(q - p) < np.linalg.norm(q - best):
            best = p
    return best


def join_tieut(g, final):
    s = g['s']; i = len(s) - 3 if final else 0
    bar = np.array(s[i + 1]['p'], float)[:, :2]; n = s[i + 2]['p']; q = np.array(n[0][:2], float)
    p = nearest_on(bar, q); dist = np.linalg.norm(q - p)
    if dist <= 12:
        return None
    m = int(np.ceil(dist / STEP))
    s[i + 2]['p'] = r1([[*(p + (q - p) * j / m), n[0][2]] for j in range(m)]) + n
    return round(float(dist))


if __name__ == '__main__':
    for f in ('glyphData_best.json', 'glyphData_best_hangul.json'):
        d = json.loads((SRC / f).read_text()); log = {}
        for c, g in d.items():
            o = ord(c) - 0xAC00
            if len(c) == 1 and 0 <= o < 11172 and o % 28 == 8 and JUNG[o % 588 // 28] not in 'ㅗㅛㅜㅠㅡ':
                r = pillar_end(g)
                if r: log[c] = r
        fix_tal(d); fix_tel(d); tlog = {}
        for c, g in d.items():
            o = ord(c) - 0xAC00
            if len(c) == 1 and 0 <= o < 11172 and (o // 588 == 16 or o % 28 == 25):
                r = join_tieut(g, o // 588 != 16)
                if r: tlog[c] = r
        (OUT / f).write_text(json.dumps(d, ensure_ascii=False, separators=(',', ':')))
    print(len(log), '자: (기둥 획, 고치기 전 기둥끝-ㄹ윗선, 목 굵기)')
    print(log)
    print(len(tlog), '자 ㅌ 셋째 획 시작을 가운데 가로에 붙임 (고치기 전 거리):', tlog)
