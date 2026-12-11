"""Hand fixes by point index (cut / reorder / reverse / join existing points only; nothing is invented).
Each output stroke = list of pieces (source stroke index, first point, last point inclusive, reversed?).
Indices were read from point dumps after looking at the plots (check_*.png).
usage: python3 hand.py OUT_hand.json"""
import json
import sys

SRC = {'hw': 'glyphData.post.json', 'composed': 'glyphData.composed.post.json', 'compfix': 'autofix_composed_d7.json', 'hwfix': 'autofix_d4.json'}
RECIPES = {
    # 곽: ㅗ 가로획과 ㅏ 짧은 가로획이 한 획(기둥보다 먼저), ㄱ받침이 기둥 끝에서 오른→왼으로 이어짐
    #  -> ㄱ, ㅗ|, ㅗ─, ㅏ| (갈림점까지), ㅏ─, ㄱ받침(왼→오른 가로 + 세로)
    '곽': ('hw', [[(0, 0, 14, 0)], [(1, 0, 7, 0)], [(2, 0, 8, 0)], [(3, 0, 12, 0)], [(2, 9, 15, 0)],
                  [(3, 13, 21, 1), (4, 0, 9, 0)]]),
    # 셉: ㅂ을 오른 세로→가운데→왼쪽 꼬투리→왼 세로+아래 순으로 씀 (ㅔ 사이에 ㅂ 가운데 획이 끼어 있음)
    #  -> ㅅ, ㅔ(─, |, |), ㅂ(왼 | , 오른 |, 가운데 ─, 아래 ─). 되짚은 꼬투리 7번 11-20점은 버림
    '셉': ('composed', [[(0, 0, 13, 0)], [(1, 0, 6, 0)], [(2, 0, 5, 0)], [(3, 0, 13, 0)], [(5, 0, 13, 0)],
                        [(7, 0, 10, 1), (8, 1, 2, 0)], [(6, 0, 12, 0)], [(4, 0, 3, 0)], [(8, 2, 8, 0)]]),
    # 븐: ㅂ 왼 세로가 머리(1획)와 ㄴ자(4획, 가운데 획 뒤)로 나뉨 -> 왼 |, 오른 |, 가운데 ─, 아래 ─
    '븐': ('hw', [[(0, 0, 4, 0), (3, 1, 6, 0)], [(1, 0, 11, 0)], [(2, 0, 5, 0)], [(3, 6, 10, 0)],
                  [(4, 0, 12, 0)], [(5, 0, 14, 0)]]),
    # 슐: ㅅ 첫 획이 위 꼬투리 + (왼아래→위로 거슬러 오른 뒤 ↘) 로 나뉨 -> ↙(위→갈림점→왼아래), ↘(갈림점부터)
    #     ㅠ 오른 다리가 왼 다리보다 먼저, 그 다리가 ㄹ 오른쪽 세로까지 이어짐 -> ─, 왼 |, 오른 |, ㄹ(ㄱ, ─, ㄴ)
    '슐': ('compfix', [[(0, 0, 9, 0), (1, 0, 6, 1)], [(1, 7, 15, 0)], [(2, 0, 12, 0)], [(4, 0, 9, 0)], [(3, 0, 14, 0)],
                       [(5, 2, 11, 0), (3, 15, 19, 0)], [(6, 3, 13, 0)], [(7, 0, 10, 0)]]),
    # 꽃: ㅊ ↘ 획이 가로획에 붙은 머리를 가져감 -> ↙(머리부터), ↘(갈림점부터)
    '꽃': ('hw', [[(0, 0, 13, 0)], [(1, 0, 14, 0)], [(2, 0, 9, 0)], [(3, 0, 13, 0)], [(4, 0, 7, 0)], [(5, 0, 9, 0)],
                  [(7, 0, 2, 0), (6, 0, 8, 0)], [(7, 2, 9, 0)]]),
    # 쁨: 첫 ㅂ 왼 세로의 머리가 가운데 가로획에 붙음 -> 왼 |(머리부터), 오른 |, 가운데 ─, 아래 ─ (되짚은 꼬투리 버림)
    '쁨': ('hwfix', [[(2, 6, 10, 0), (0, 1, 8, 0)], [(1, 1, 12, 0)], [(2, 10, 16, 0)], [(3, 0, 5, 0)]]
          + [[(i, 0, -1, 0)] for i in range(4, 12)]),
    # 솜: 슐과 같은 ㅅ 문제 -> ↙(위→갈림점→왼아래), ↘(갈림점부터)
    # 엽: ㅂ이 머리 꼬투리, 오른 |, (왼 세로 대각선을 되짚는) 가운데 ─, 왼 |+아래 ─ 순 -> 왼 |(머리부터), 오른 |, 가운데 ─, 아래 ─
    '엽': ('hwfix', [[(i, 0, -1, 0)] for i in range(4)] + [[(4, 2, 6, 0), (7, 1, 6, 0)], [(5, 0, 12, 0)], [(6, 8, 13, 0)], [(7, 6, 12, 0)]]),
    '솜': ('composed', [[(0, 0, 10, 0), (1, 0, 7, 1)], [(1, 8, 16, 0)]] + [[(i, 0, -1, 0)] for i in range(2, 7)]),
}


def build(name):
    src, rec = RECIPES[name]
    g = json.load(open(SRC[src], encoding='utf-8'))[name]
    P = [[q[:3] for q in (s['p'] if isinstance(s, dict) else s)] for s in g['s']]
    out = []
    for stroke in rec:
        pts = []
        for i, a, b, rev in stroke:
            b = len(P[i]) - 1 if b == -1 else b
            seg = P[i][a:b + 1]
            pts += seg[::-1] if rev else seg
        out.append(pts)
    used = sorted((i, k) for stroke in rec for i, a, b, _ in stroke for k in range(a, (len(P[i]) - 1 if b == -1 else b) + 1))
    allp = sorted((i, k) for i, p in enumerate(P) for k in range(len(p)))
    missing = sorted(set(allp) - set(used))
    if missing:
        print(name, 'dropped points:', missing)
    return out


json.dump({c: build(c) for c in RECIPES}, open(sys.argv[1], 'w', encoding='utf-8'), ensure_ascii=False)
print('hand:', ''.join(RECIPES))
