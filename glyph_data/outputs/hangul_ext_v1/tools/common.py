"""Stand-in for stroke_fix_v1/tools/fix/common.py with paths for this run (same API: F, S, O, HG, check, iou, _cls).
F = S = O = this run's postprocessed Tegaki output; checker = current team checker (ㅈ3·ㅊ4, X1·X2 included)."""
import json
import os
import sys
from pathlib import Path

import numpy as np

GD = Path(__file__).resolve().parents[3]          # glyph_data/
sys.path.insert(0, str(GD / 'src'))
import gungseo_strokes.hangul as HG  # noqa: E402
from gungseo_strokes.checker import check_glyph, _sweep_class  # noqa: E402,F401
from fontTools.ttLib import TTFont  # noqa: E402
from hangeul_audit.geometry import glyph_bounds, make_grid, target_mask, sweep_mask  # noqa: E402

FONT = GD / 'data' / 'chosun_gs' / 'chosun.ttf'
SRC = os.environ.get('EXT_GLYPHS', str(GD / 'outputs' / 'hangul_ext_v1' / 'glyphData.post.json'))
_tt = TTFont(FONT); _gs = _tt.getGlyphSet(); _cm = _tt.getBestCmap()
F = json.load(open(SRC, encoding='utf-8'))
S = O = F


def iou(ch, strokes):
    """Same measure as checker.iou_metrics (2 fu grid), for a list of [x, y, w] point lists."""
    ps = [np.asarray([q[:3] for q in p], float) for p in strokes if len(p)]
    grid = make_grid(glyph_bounds(_gs, _cm[ord(ch)]), ps, 2.0)
    t = target_mask(_gs, _cm[ord(ch)], grid); m = np.zeros_like(t)
    for p in ps:
        m |= sweep_mask(p, grid)
    return int((t & m).sum()) / int((t | m).sum())


def check(ch, strokes):
    st, e, r, _ = check_glyph(ch, {'s': [{'p': p} for p in strokes]}, HG.standard_strokes(ch), None)
    return st, e, r


def _cls(p):
    """(class, inked points) as autofix.py expects; classes from the team checker's X1/X2 classifier."""
    return _sweep_class(p)
