"""Hand fixes for the demo glyphs that fail the team checker.
Every fix only re-slices / re-orders / reverses Tegaki's own points (no new geometry).
Writes demo_fixed.json (only the fixed glyphs) and prints the team-checker result.
"""
import copy
import json
import sys

sys.path.insert(0, "/home/claude/demo")
sys.argv = ["x", "/mnt/user-data/uploads/unknown/unknown.ttf"]
from fixlib import report, retime, stroke  # noqa: E402

F = json.load(open("/home/claude/check/out/glyphData_final.json", encoding="utf-8"))


def P(ch, i):  # points of stroke i (1-based) in the base data
    return [list(q) for q in F[ch]["s"][i - 1]["p"]]


def dedupe(p):
    out = [p[0]]
    for q in p[1:]:
        if abs(q[0] - out[-1][0]) > 0.5 or abs(q[1] - out[-1][1]) > 0.5:
            out.append(q)
    return out


def build(ch, strokes):
    g = copy.deepcopy(F[ch])
    g["s"] = [stroke(dedupe(s)) for s in strokes]
    g["manual"] = True  # team rule: mark hand-fixed glyphs
    return retime(g)


fixes = {}

# 로·터: the middle bar starts with a small leftward hook and comes back -> start at the hook tip
fixes["로"] = build("로", [P("로", 1), P("로", 2)[4:], P("로", 3), P("로", 4), P("로", 5)])
fixes["터"] = build("터", [P("터", 1), P("터", 2)[4:], P("터", 3), P("터", 4), P("터", 5)])

# 루: ㄹ middle bar was drawn right->left and then retraced into the ㄴ part -> bar left->right, ㄴ separate
s = P("루", 2)
fixes["루"] = build("루", [P("루", 1), s[0:11][::-1], s[13:], P("루", 3), P("루", 4)])

# 리: zero-width wiggles at the ㄴ corner of ㄹ
s = P("리", 3)
fixes["리"] = build("리", [P("리", 1), P("리", 2)[1:], s[0:9] + s[14:17] + s[20:], P("리", 4)])

# 벽: ㅂ left stem was split in two, the lower half ran past the bottom bar and came back up
s4 = P("벽", 4)
s7 = P("벽", 7)
fixes["벽"] = build("벽", [P("벽", 1) + s4[0:4], P("벽", 2), P("벽", 3), s4[4:],
                         P("벽", 5), P("벽", 6), s7[:17], P("벽", 8)])

# 복: ㅂ left stem was drawn upward and retraced into the middle bar
s1, s3, s4 = P("복", 1), P("복", 3), P("복", 4)
left = s3[0:7][::-1] + s1[1:] + s4[1:2]
fixes["복"] = build("복", [left, P("복", 2), s3[11:], s4[2:], P("복", 5), P("복", 6), P("복", 7)])

# 수: 파임 started at the top of 삐침, ran down it and came back -> start 파임 at the junction
# (built from the Studio export, which keeps the wide top of 삐침)
S = json.load(open("/home/claude/check/studio/glyphData_studio.json", encoding="utf-8"))
Q = lambda i: [list(q) for q in S["수"]["s"][i - 1]["p"]]
g = build("수", [Q(1), Q(2), Q(3) + Q(4)[1:5] + Q(5)[1:], Q(4)[5:]])
fixes["수"] = g

# 족: ㅈ bar ran to the right end and retraced back to start 삐침 -> bar, 삐침 as separate strokes
s = P("족", 1)
fixes["족"] = build("족", [s[0:11], s[14:], P("족", 2), P("족", 3), P("족", 4), P("족", 5)])

# 지: ㅈ bar was cut in two -> one bar
fixes["지"] = build("지", [P("지", 1) + P("지", 2)[1:], P("지", 3), P("지", 4), P("지", 5)])

json.dump(fixes, open("/home/claude/demo/demo_fixed.json", "w", encoding="utf-8"), ensure_ascii=False)
for ch, g in fixes.items():
    print("before", report(ch, F[ch]))
    print("after ", report(ch, g))

