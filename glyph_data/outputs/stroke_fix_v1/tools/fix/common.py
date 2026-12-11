"""Shared: team checker under ㅈ3/ㅊ4, cached IoU, candidate data."""
import json, math, sys
import numpy as np
from fontTools.ttLib import TTFont
sys.path.insert(0, "/home/claude/patch/src")  # team src + ㅈ3/ㅊ4 + R4 double-consonant patch
import gungseo_strokes.hangul as HG  # noqa: E402
from gungseo_strokes.checker import check_glyph  # noqa: E402
from hangeul_audit.geometry import Grid, glyph_bounds, target_mask, sweep_mask, compare  # noqa: E402
HG.CONSONANT_STROKES.update({"ㅈ": 3, "ㅊ": 4})

FONT = "/mnt/user-data/uploads/unknown/unknown.ttf"
tt = TTFont(FONT); cmap, gs = tt.getBestCmap(), tt.getGlyphSet()
F = json.load(open("/home/claude/check/out/glyphData_final.json", encoding="utf-8"))
S = json.load(open("/home/claude/check/studio/glyphData_studio.json", encoding="utf-8"))
O = json.load(open("/mnt/user-data/uploads/unknown/glyphData.json", encoding="utf-8"))
_T = {}


def target(ch):
    if ch not in _T:
        x1, y1, x2, y2 = glyph_bounds(gs, cmap[ord(ch)])
        st = 2.0; pad = 160
        left = math.floor((x1 - pad) / st) * st; top = math.floor((y1 - pad) / st) * st
        g = Grid(left, top, st, math.ceil((x2 + pad - left) / st), math.ceil((y2 + pad - top) / st))
        _T[ch] = (g, target_mask(gs, cmap[ord(ch)], g))
    return _T[ch]


def iou(ch, strokes):
    g, t = target(ch)
    sw = np.zeros_like(t)
    for p in strokes:
        if len(p):
            sw |= sweep_mask(np.array([q[:3] for q in p], float), g)
    return compare(t, sw, 2.0)["iou"]


def check(ch, strokes):
    st, e, r, _ = check_glyph(ch, {"s": [{"p": p} for p in strokes]}, HG.standard_strokes(ch), None)
    return st, e, r


# --- extra rules the team checker does not have (found by eye on the autofix results) ---
def _cls(p):
    a = np.array(p, float); w = np.median(a[:, 2]); a = a[a[:, 2] >= 0.2 * w] if (a[:, 2] >= 0.2 * w).sum() >= 2 else a
    d = a[-1, :2] - a[0, :2]; c = float(np.hypot(*d)) or 1.0
    closed = len(a) > 2 and c < 0.25 * float(np.linalg.norm(np.diff(a[:, :2], axis=0), axis=1).sum())
    if closed: return "ring", a
    if d[0] < -0.35 * c and d[1] > 0.35 * c: return "ppi", a      # 삐침 ↙
    if d[0] > 0.3 * c and d[1] > 0.3 * c: return "pa", a          # 파임 ↘ (or ㄴ-like)
    if d[0] > 0.35 * c and d[1] < -0.35 * c and c > 60: return "up", a  # ↗ : nothing in 한글 goes this way
    return "other", a


def extra(strokes):
    C = [_cls(p) for p in strokes]; e = []
    for i, (k, a) in enumerate(C):
        if k == "up": e.append(f"X1 {i+1}획 ↗ 거꾸로 삐침")
    for i, (ki, ai) in enumerate(C):
        if ki != "pa": continue
        for j, (kj, aj) in enumerate(C):
            if kj != "ppi" or j < i: continue
            # 파임 i drawn before 삐침 j although they touch (start of one lies on the other)
            dmin = min(np.min(np.linalg.norm(aj[:, :2] - ai[0, :2], axis=1)), np.min(np.linalg.norm(ai[:, :2] - aj[0, :2], axis=1)))
            if dmin <= 45:
                e.append(f"X2 {i+1}획 파임이 {j+1}획 삐침보다 먼저"); break
    return e


_check_team = check


def check(ch, strokes):
    st, e, r = _check_team(ch, strokes)
    x = extra(strokes)
    if x:
        st = "오류"; e = e + x
    return st, e, r
