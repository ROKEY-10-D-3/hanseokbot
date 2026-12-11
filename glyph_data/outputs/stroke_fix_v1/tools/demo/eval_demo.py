"""Score demo glyphs with the team's own checker (gungseo_strokes.checker.check_glyph)
and the team's IoU geometry, for several glyphData candidates.
Usage: eval_demo.py FONT NAME=glyphData.json ...   (prints a table, writes demo_scores.json)
"""
import json
import sys

import numpy as np
from fontTools.ttLib import TTFont

sys.path.insert(0, "/home/claude/rokey-10-d-3/hanseokbot/glyph_data/src")
from gungseo_strokes.checker import check_glyph  # noqa: E402
from gungseo_strokes.hangul import standard_strokes  # noqa: E402
from hangeul_audit.geometry import compare, glyph_bounds, make_grid, sweep_mask, target_mask  # noqa: E402

FONT = sys.argv[1]
cands = dict(a.split("=", 1) for a in sys.argv[2:])
DEMO = "가강건국기꿈나내니라랑로루리망미민벽복뷔사새수슈안영우원윈유이인장정제조족지진카터행홉훈희"

tt = TTFont(FONT)
cmap, gs = tt.getBestCmap(), tt.getGlyphSet()


def iou(ch, g):
    name = cmap[ord(ch)]
    paths = [np.array([q[:3] for q in s["p"]], float) for s in g["s"]]
    grid = make_grid(glyph_bounds(gs, name), paths, 2.0)
    t = target_mask(gs, name, grid)
    sw = np.zeros_like(t)
    for p in paths:
        sw |= sweep_mask(p, grid)
    return compare(t, sw, 2.0)["iou"]


def score(ch, g):
    st, e, r, _ = check_glyph(ch, g, standard_strokes(ch), None)
    return st, e, r


if __name__ == "__main__":
    datas = {n: json.load(open(p, encoding="utf-8")) for n, p in cands.items()}
    out = {}
    for ch in DEMO:
        row = {}
        for n, d in datas.items():
            if ch not in d:
                row[n] = None
                continue
            st, e, r = score(ch, d[ch])
            row[n] = {"status": st, "errors": e, "reviews": r, "iou": iou(ch, d[ch]), "n": len(d[ch]["s"])}
        out[ch] = row
        cells = []
        for n in cands:
            v = row[n]
            cells.append(f"{n}:{'-' if v is None else v['status'] + f'({v['iou']:.3f})'}")
        print(ch, standard_strokes(ch), "  ".join(cells))
    json.dump(out, open("/home/claude/demo/demo_scores.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
