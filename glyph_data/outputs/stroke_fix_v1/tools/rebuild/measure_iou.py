"""Shape IoU of Tegaki glyphData files against the font, using the team repo's own
geometry code (hanseokbot/glyph_data/src/hangeul_audit/geometry.py): round-pen
sweep of each stroke (width = point width) vs the TTF outline, 2 fu grid.

Usage: measure_iou.py FONT.ttf out.csv NAME=glyphData.json [NAME=glyphData.json ...]
"""
import csv
import json
import sys
from pathlib import Path

import numpy as np
from fontTools.ttLib import TTFont

sys.path.insert(0, "/home/claude/rokey-10-d-3/hanseokbot/glyph_data/src")
from hangeul_audit.geometry import compare, glyph_bounds, make_grid, sweep_mask, target_mask  # noqa: E402

FONT, OUT = sys.argv[1], Path(sys.argv[2])
variants = dict(a.split("=", 1) for a in sys.argv[3:])
STEP = 2.0

tt = TTFont(FONT)
cmap = tt.getBestCmap()
gs = tt.getGlyphSet()
data = {n: json.load(open(p, encoding="utf-8")) for n, p in variants.items()}
chars = sorted(c for c in data[next(iter(data))] if len(c) == 1 and 0 <= ord(c) - 0xAC00 < 11172)

rows = []
for ch in chars:
    name = cmap[ord(ch)]
    bounds = glyph_bounds(gs, name)
    paths = {n: [np.array([q[:3] for q in s["p"]], dtype=float) for s in d[ch]["s"]] for n, d in data.items()}
    allp = [p for ps in paths.values() for p in ps]
    grid = make_grid(bounds, allp, STEP)
    target = target_mask(gs, name, grid)
    row = {"char": ch}
    for n, ps in paths.items():
        swept = np.zeros_like(target)
        for p in ps:
            swept |= sweep_mask(p, grid)
        m = compare(target, swept, STEP)
        row[f"{n}_iou"] = m["iou"]
        row[f"{n}_excess"] = m["excess_ratio"]
        row[f"{n}_missing"] = m["missing_ratio"]
    rows.append(row)

with open(OUT, "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0]))
    w.writeheader()
    w.writerows(rows)

for n in variants:
    iou = np.array([r[f"{n}_iou"] for r in rows])
    ex = np.mean([r[f"{n}_excess"] for r in rows])
    mi = np.mean([r[f"{n}_missing"] for r in rows])
    print(f"{n:10s} mean IoU {iou.mean():.4f}  median {np.median(iou):.4f}  min {iou.min():.4f}  "
          f"excess {ex:.2%}  missing {mi:.2%}  (<0.90: {(iou < 0.90).sum()}자)")
