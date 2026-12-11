"""Pick, per glyph, the best of several glyphData candidates.

Score per glyph (lower is better), using the same rule checks as check_glyphs.py:
  errors  = reverse + order + merge + retrace findings (stroke order problems)
  then    = |stroke count - standard| (more fragments = more pen lifts)
  then    = -IoU
A candidate is only allowed if its IoU is at least (original IoU - MAX_DROP).
Usage: select_best.py out.json font.ttf iou.csv NAME=path ... (NAME must match the CSV column prefix)
"""
import csv
import json
import sys
from collections import Counter

sys.argv_backup = list(sys.argv)
OUTFILE, FONT, IOU = sys.argv[1:4]
cands = dict(a.split("=", 1) for a in sys.argv[4:])
MAX_DROP = 0.01

# reuse the checks from check_glyphs.py without running its main part
src = open("/home/claude/check/check_glyphs.py", encoding="utf-8").read().split("rows, flagged = [], []")[0]
sys.argv = ["x", "/dev/null", FONT, "/tmp/_sel"]
src = src.replace('data = json.loads(DATA.read_text(encoding="utf-8"))', "data = {}")
exec(src)

datas = {n: json.load(open(p, encoding="utf-8")) for n, p in cands.items()}
iou = {r["char"]: r for r in csv.DictReader(open(IOU, encoding="utf-8-sig"))}
base = next(iter(datas.values()))
out = json.loads(json.dumps(base))
pick = Counter()
for ch in base:
    if not (len(ch) == 1 and 0 <= ord(ch) - 0xAC00 < 11172):
        continue
    best = None
    for n, d in datas.items():
        strokes, issues, _ = check(ch, d[ch])
        kinds = Counter(k for k, _ in issues)
        err = sum(kinds[k] for k in ("reverse", "order", "merge", "retrace"))
        c = ord(ch) - 0xAC00
        expected = CHO[c // 588] + JUNG[(c // 28) % 21] + JONG[c % 28]
        frag = abs(len(d[ch]["s"]) - expected)
        v = float(iou[ch][f"{n}_iou"])
        if v < float(iou[ch]["original_iou"]) - MAX_DROP:
            continue
        key = (err, frag, -v)
        if best is None or key < best[0]:
            best = (key, n)
    n = best[1] if best else "original"
    pick[n] += 1
    out[ch] = datas[n][ch]
json.dump(out, open(OUTFILE, "w", encoding="utf-8"), ensure_ascii=False)
print("picked:", dict(pick))
