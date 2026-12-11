import json
from common import F, check, iou
A = json.load(open("auto_r3.json", encoding="utf-8")); Hd = json.load(open("hand.json", encoding="utf-8"))
chars = "갖낮몇빛자작잘잡저적절접젝젤져족졸종주준줄중즉즌증지직질집짜착찰창척천철체초출칙칠났맞못및숨존좋죽즘첫쳤추춘츠"
out, rows = {}, []
for c in chars:
    st = Hd[c] if c in Hd else A[c]["s"]
    src = "외곽선 추적" if c in "잡접짜출쳤" else ("수동" if c in Hd else "자동 편집")
    s, e, r = check(c, st); v0 = iou(c, [[q[:3] for q in s_["p"]] for s_ in F[c]["s"]]); v = iou(c, st)
    out[c] = {"w": F[c]["w"], "t": 0, "s": [{"p": p} for p in st], "manual": True}
    rows.append((c, s, len(st), v0, v, src, e + r))
json.dump(out, open("fixed55.json", "w", encoding="utf-8"), ensure_ascii=False)
for r in rows: print(r[0], r[1], r[2], f"{r[3]:.4f}->{r[4]:.4f}", r[5], r[6])
import numpy as np
print("mean IoU before", np.mean([r[3] for r in rows]).round(4), "after", np.mean([r[4] for r in rows]).round(4))
