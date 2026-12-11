"""Compare Tegaki glyphData variants against the Chosun Gungseo TTF (round-pen sweep IoU).

Same continuous circle-sweep model and grid as scripts/review_check.py (nib stamps ignored,
because a vertically fixed brush pen cannot reproduce elliptic nib stamps).

usage: python3 scripts/compare_variants.py OUT.csv NAME=glyphData.json NAME=glyphData.json ...
"""
import csv, json, sys
from pathlib import Path
import numpy as np
from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from hangeul_audit.geometry import glyph_bounds, make_grid, target_mask, sweep_mask  # noqa: E402


def arrays(g):
    return [np.asarray(s['p'], float) for s in g['s']]


def main():
    out = Path(sys.argv[1])
    variants = [a.split('=', 1) for a in sys.argv[2:]]
    data = {n: json.loads(Path(p).read_text()) for n, p in variants}
    font = TTFont(ROOT / 'data/chosun_gs/chosun.ttf'); gs = font.getGlyphSet(); cmap = font.getBestCmap()
    step = 2.0
    chars = list(next(iter(data.values())))
    rows = []
    for i, c in enumerate(chars):
        paths = {n: arrays(d[c]) for n, d in data.items()}
        allp = [p for v in paths.values() for p in v]
        grid = make_grid(glyph_bounds(gs, cmap[ord(c)]), allp, step)
        t = target_mask(gs, cmap[ord(c)], grid); ta = int(t.sum())
        row = {'char': c}
        for n, ps in paths.items():
            m = np.zeros_like(t)
            for p in ps:
                m |= sweep_mask(p, grid)
            row[f'{n}_iou'] = int((t & m).sum()) / int((t | m).sum())
            row[f'{n}_excess'] = int((m & ~t).sum()) / ta
            row[f'{n}_missing'] = (ta - int((t & m).sum())) / ta
            row[f'{n}_strokes'] = len(ps)
        rows.append(row)
        if i % 100 == 0:
            print(i, c, flush=True)
    with out.open('w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    for n, _ in variants:
        print(n, 'mean IoU %.6f excess %.4f%% missing %.4f%%' % (
            np.mean([r[f'{n}_iou'] for r in rows]), 100 * np.mean([r[f'{n}_excess'] for r in rows]),
            100 * np.mean([r[f'{n}_missing'] for r in rows])))


if __name__ == '__main__':
    main()
