"""Remove the short upward hook at the end of horizontal strokes (ㄹ middle bar running into
the joined right side and back up). Points are only dropped."""
import json
from common import check, iou
def trim(st):
    out = []
    for p in st:
        a = [list(q) for q in p]
        d = (a[-1][0] - a[0][0], a[-1][1] - a[0][1])
        if abs(d[0]) > 2 * abs(d[1]) and len(a) > 3:
            while len(a) > 3 and a[-1][1] < a[-2][1] - 2 and abs(a[-1][1] - a[-2][1]) > 1.5 * abs(a[-1][0] - a[-2][0]):
                a.pop()
        out.append(a)
    return out
if __name__ == "__main__":
    A = json.load(open("rieul_auto.json", encoding="utf-8"))
    out = {}
    for c, v in A.items():
        st = trim(v["s"]); s, e, r = check(c, st)
        out[c] = st
        n0 = sum(len(p) for p in v["s"]); n1 = sum(len(p) for p in st)
        print(c, s, e + r, f"{v['iou']:.4f}->{iou(c, st):.4f}", "dropped", n0 - n1)
    json.dump(out, open("rieul_trim.json", "w", encoding="utf-8"), ensure_ascii=False)
