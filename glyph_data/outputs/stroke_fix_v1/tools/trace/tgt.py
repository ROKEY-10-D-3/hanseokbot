"""Target outline helpers: mask, distance transform, skeleton for a font glyph."""
import sys
import numpy as np
from fontTools.ttLib import TTFont
from scipy import ndimage as ndi
from skimage.morphology import skeletonize
sys.path.insert(0, "/home/claude/rokey-10-d-3/hanseokbot/glyph_data/src")
from hangeul_audit.geometry import glyph_bounds, make_grid, target_mask  # noqa: E402

FONT = "/mnt/user-data/uploads/unknown/unknown.ttf"
tt = TTFont(FONT)
cmap, gs = tt.getBestCmap(), tt.getGlyphSet()
STEP = 2.0


class Target:
    def __init__(self, ch):
        name = cmap[ord(ch)]
        self.grid = make_grid(glyph_bounds(gs, name), [], STEP, margin=60)
        self.m = target_mask(gs, name, self.grid)
        self.dt = ndi.distance_transform_edt(self.m) * STEP  # radius in fu
        self.sk = skeletonize(self.m)
        lab, n = ndi.label(self.m, structure=np.ones((3, 3)))
        self.lab, self.n = lab, n
        ys, xs = np.nonzero(self.sk)
        self.skpts = np.c_[self.grid.x0 + (xs + .5) * STEP, self.grid.y0 + (ys + .5) * STEP]
        self.skr = self.dt[ys, xs]

    def ij(self, x, y):
        g = self.grid
        return int((y - g.y0) / STEP), int((x - g.x0) / STEP)

    def comps(self):
        out = []
        for k in range(1, self.n + 1):
            ys, xs = np.nonzero(self.lab == k)
            g = self.grid
            out.append((k, len(xs) * STEP * STEP, g.x0 + xs.min() * STEP, g.y0 + ys.min() * STEP,
                        g.x0 + xs.max() * STEP, g.y0 + ys.max() * STEP))
        return out
