"""Vertical vowel + ㄹ final glyphs still failing: start from the ㄹ-stem fix (rieul.fix) on each
candidate (작업 후보 F, Studio S, Tegaki 원본 O), then the same edit search as autofix.py."""
import json, sys
sys.argv_saved = list(sys.argv)
from common import F, S, O, check, iou
import autofix
import rieul_fix
chars = sys.argv_saved[1]
out = {}
for ch in chars:
    res = []
    ref = iou(ch, [[list(q[:3]) for q in s["p"]] for s in F[ch]["s"]])
    for nm, d in (("F", F), ("S", S), ("O", O)):
        st = [[list(q[:3]) for q in s["p"]] for s in d[ch]["s"]]
        st = rieul_fix.fix(ch, st) or st
        (k, ni, hist, nst, inf), _ = autofix.search(ch, st, min_iou=ref - 0.012)
        res.append((k, ni, nm, hist, nst, inf))
    res.sort(key=lambda r: (r[0], r[1]))
    k, ni, nm, hist, nst, inf = res[0]
    # the search can re-merge the stem; apply the ㄹ fix again if needed
    nst = rieul_fix.fix(ch, nst) or nst
    inf = check(ch, nst)
    out[ch] = {"from": nm, "ops": hist, "status": inf[0], "err": inf[1], "rev": inf[2], "iou": iou(ch, nst), "s": nst}
    print(ch, inf[0], f"{ref:.4f}->{out[ch]['iou']:.4f}", nm, hist, inf[1], inf[2], flush=True)
json.dump(out, open(f"rieul_auto_{sys.argv_saved[2]}.json", "w", encoding="utf-8"), ensure_ascii=False)
