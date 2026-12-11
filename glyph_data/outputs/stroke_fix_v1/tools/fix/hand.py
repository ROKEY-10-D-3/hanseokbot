"""Index-based hand fixes (1-based stroke numbers in comments, 0-based point slices in code).
Only re-slices / re-orders / reverses existing points."""
import json
from common import F, check, iou

A = json.load(open("auto_r3.json", encoding="utf-8"))
a = lambda c: [list(map(list, p)) for p in A[c]["s"]]
f = lambda c: [[list(q[:3]) for q in s["p"]] for s in F[c]["s"]]
H = {}

s = a("몇")   # ㅁ(2,3,4) -> ㅕ(1 tick, 5 tick, 7 stem) -> ㅊ(6 점, 8 bar, 9 삐침, 10 파임)
H["몇"] = [s[1], s[2], s[3], s[0], s[4], s[6], s[5], s[7], s[8], s[9]]

s = a("집")   # ㅂ: left = head of 6 + 7, right = 5, middle bar = rest of 6, bottom = 8
H["집"] = [s[0], s[1], s[2], s[3], s[5][4:11] + s[6][1:], s[4], s[5][10:], s[7]]

s = a("착")   # 삐침 takes the trunk of 4; stem = 5 top + 6 upper part; tick = 5 tail
H["착"] = [s[0], s[1], s[3][:8] + s[2], s[3][7:], s[4][:8] + s[5][1:], s[4][7:], s[6]]

s = a("천")   # bar = 2 head + 3; 삐침 = 2 tail + tail fragment 7; 파임 = 4
H["천"] = [s[0], s[1][:6] + s[2][1:], s[1][5:] + s[6][::-1][1:], [s[3][0]] + s[3][2:], s[4], s[5], s[7]]

s = a("철")   # 삐침 takes the trunk of 5; ㅓ tick after ㅊ
H["철"] = [s[0], s[1], s[4][:7] + s[2], s[4][6:11], s[3], s[5], s[6], s[7], s[8]]

s = a("났")   # ㄴ stops at the stem; left ㅅ (5,6) before right ㅅ (4,7)
H["났"] = [s[0][:18], s[1], s[2], s[4], s[5], s[3], s[6]]

s = a("낮")
H["낮"] = [s[0][:18]] + s[1:]

s = a("좋")   # ㅗ tick, ㅗ bar, then ㅎ 점, bar, ring
H["좋"] = [s[0], s[1], s[2], s[3], s[5], s[4], s[6], s[7]]

s = a("젝")   # stem = 6 + 8; ㄱ bar 7 ends on the stem
H["젝"] = [s[0], s[1], s[2], s[3], s[4], s[5] + s[7][1:], s[6]]

s = f("숨")   # 삐침 = top of 1 + reversed 2; 파임 = rest of 1
H["숨"] = [s[0][:10] + s[1][::-1][1:], s[0][9:], s[2], s[3], s[4], s[5], s[6]]

s = f("존")   # 삐침 = trunk of 2 + reversed 3; 파임 = rest of 2
H["존"] = [s[0], s[1][:8] + s[2][::-1][1:], s[1][7:], s[3], s[4], s[5]]

H.update(json.load(open("traced.json", encoding="utf-8")))
json.dump(H, open("hand.json", "w", encoding="utf-8"), ensure_ascii=False)
for c, st in H.items():
    print(c, check(c, st)[:2], round(iou(c, st), 4), len(st))
