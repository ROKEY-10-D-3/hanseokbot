"""Vertical vowel + ㄹ final: the vowel stem often runs on down through ㄹ's right side.
Cut the stem where ㄹ's top bar meets it and give the cut-off part to ㄹ's first stroke (-> ㄱ shape).
Only points are reassigned; nothing new is drawn."""
import json, sys
import numpy as np
from common import F, check, iou, HG
P = json.load(open("glyphData_patch.json", encoding="utf-8"))
full = {c: [[list(q[:3]) for q in s["p"]] for s in (P[c] if c in P else F[c])["s"]] for c in set(F) | set(P)}
VERT = set("ㅏㅐㅑㅒㅓㅔㅕㅖㅣ")


def fix(c, st):
    i, v, f = HG.decompose(c)
    if f != "ㄹ" or v not in VERT: return None
    A = [np.array(p) for p in st]
    def vert(a): d = a[-1, :2] - a[0, :2]; return abs(d[1]) > 2 * abs(d[0])
    cand = [k for k, a in enumerate(A) if vert(a) and np.ptp(a[:, 1]) > 400]
    if not cand: return None
    s = max(cand, key=lambda k: A[k][:, 0].mean())          # rightmost long vertical = vowel stem
    sx = float(np.median(A[s][:, 0]))
    # ㄹ top bar: first stroke after the stem that is horizontal, lies below -380, and ends at the stem
    T = None
    for k in range(s + 1, len(A)):
        a = A[k]; d = a[-1, :2] - a[0, :2]
        if abs(d[0]) > 2 * abs(d[1]) and a[:, 1].mean() > -380 and abs(a[-1, 0] - sx) < 70:
            T = k; break
    if T is None: return None
    ty = float(A[T][-1, 1])
    stem = A[s]
    if stem[-1, 1] < ty + 40: return None                    # stem already stops at the bar
    k = int(np.argmax(stem[:, 1] >= ty - 5))
    if k < 2: return None
    new = [list(map(list, a)) for a in A]
    new[s] = [list(q) for q in stem[:k + 1]]
    new[T] = [list(q) for q in A[T]] + [list(q) for q in stem[k:]]
    return new


out, rows = {}, []
for c in sorted(full):
    if not ("가" <= c <= "힣"): continue
    nst = fix(c, full[c])
    if nst is None: continue
    b = check(c, full[c]); a = check(c, nst)
    vb, va = iou(c, full[c]), iou(c, nst)
    out[c] = nst; rows.append((c, b[0], a[0], vb, va, a[1]))
    print(c, b[0], "->", a[0], f"{vb:.4f}->{va:.4f}", a[1])
json.dump(out, open("rieul.json", "w", encoding="utf-8"), ensure_ascii=False)
print(len(out), "glyphs changed")
