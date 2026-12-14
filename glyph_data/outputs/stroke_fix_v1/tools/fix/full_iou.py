import json
import numpy as np
from collections import Counter
from common import F, O, check, iou
P = json.load(open("glyphData_patch.json", encoding="utf-8"))
P.update(json.load(open("rieul37.json", encoding="utf-8")))
json.dump(P, open("glyphData_patch.json", "w", encoding="utf-8"), ensure_ascii=False)
H = [c for c in F if "가" <= c <= "힣"]
pp = lambda g: [[q[:3] for q in s["p"]] for s in g["s"]]
vO = {c: iou(c, pp(O[c])) for c in H}
vF = {c: iou(c, pp(F[c])) for c in H}
vP = {c: iou(c, pp(P[c] if c in P else F[c])) for c in H}
sF = Counter(check(c, pp(F[c]))[0] for c in H)
sP = Counter(check(c, pp(P[c] if c in P else F[c]))[0] for c in H)
ch = [c for c in H if c in P]
print("650 mean IoU  Tegaki 원본", round(np.mean(list(vO.values())), 4), "| 작업 후보", round(np.mean(list(vF.values())), 4), "| 패치 적용", round(np.mean(list(vP.values())), 4))
print("patched glyphs in 650:", len(ch), "mean", round(np.mean([vF[c] for c in ch]), 4), "->", round(np.mean([vP[c] for c in ch]), 4),
      "| worse by >0.005:", [(c, round(vF[c], 4), round(vP[c], 4)) for c in ch if vP[c] < vF[c] - 0.005])
print("min IoU patched", min((round(vP[c], 4), c) for c in ch))
print("status 작업 후보", dict(sF), "| 패치 적용", dict(sP))
