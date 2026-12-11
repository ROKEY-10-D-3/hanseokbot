"""Per glyph, pick among candidates: Tegaki 원본(O), Studio(S), 작업 후보(F), 수정 패치(P).
Rule A (pure IoU): highest IoU.  Rule B (adopted): fewest errors -> fewest reviews -> highest IoU."""
import json
import numpy as np
from collections import Counter
from common import F, S, O, check, iou
P = json.load(open("glyphData_patch.json", encoding="utf-8"))
H = [c for c in F if "가" <= c <= "힣"] + [c for c in P if c not in F]
pp = lambda g: [[q[:3] for q in s["p"]] for s in g["s"]]
rank = {"통과": 0, "검토": 1, "오류": 2}
A, B, rowsA, rowsB = {}, {}, [], []
for c in H:
    cands = []
    for nm, d in (("O", O), ("S", S), ("F", F), ("P", P)):
        if c in d:
            st, e, r = check(c, pp(d[c])); cands.append((nm, st, len(e), len(r), iou(c, pp(d[c])), d[c]))
    a = max(cands, key=lambda x: x[4])
    b = min(cands, key=lambda x: (x[2], x[3], -x[4]))
    A[c], B[c] = a, b
for name, R in (("A 순수 IoU 최고", A), ("B 오류 적은 것 우선, 같으면 IoU", B)):
    print(name, "| mean IoU", round(float(np.mean([v[4] for v in R.values()])), 4),
          "|", dict(Counter(v[1] for v in R.values())), "| 출처", dict(Counter(v[0] for v in R.values())))
out = dict(F)  # keep digits / jamo entries
for c, v in B.items():
    g = v[5]; out[c] = g
json.dump(out, open("glyphData_best.json", "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
ref = {"format": "tegaki-stroke-order", "version": 1, "name": "hanseokbot-best-2026-12-11",
       "description": "글자마다 Tegaki 원본·Studio·작업 후보·수정 패치 중 오류가 가장 적고(같으면 IoU 최고) 고른 획. 수정 137자 포함, ㅈ3·ㅊ4.",
       "glyphs": {c: [[[round(q[0], 1), round(q[1], 1)] for q in s["p"]] for s in v[5]["s"]] for c, v in sorted(B.items())}}
json.dump(ref, open("hanseokbot-best.strokes.json", "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
demo = "가강건국기꿈나내니라랑로루리망미민벽복뷔사새수슈안영우원윈유이인장정제조족지진카터행홉훈희"
print("demo B", dict(Counter(B[c][1] for c in demo)))
