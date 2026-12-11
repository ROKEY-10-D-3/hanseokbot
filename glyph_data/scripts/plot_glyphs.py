"""Quick PNG grid: TTF outline + strokes (numbered, arrows, width) for variants.
usage: [PLOT_DPI=150] python3 scripts/plot_glyphs.py OUT.png CHARS NAME=glyphData.json ..."""
import json, sys
from pathlib import Path
import numpy as np
import matplotlib; matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.path import Path as MPath
from matplotlib.patches import PathPatch
from fontTools.ttLib import TTFont
from fontTools.pens.recordingPen import DecomposingRecordingPen
ROOT = Path(__file__).resolve().parents[1]
plt.rcParams['font.family'] = ['Noto Sans CJK KR', 'NanumGothic', 'DejaVu Sans']
font = TTFont(ROOT / 'data/chosun_gs/chosun.ttf'); gs = font.getGlyphSet(); cm = font.getBestCmap()
def outline(c):
    pen = DecomposingRecordingPen(gs); gs[cm[ord(c)]].draw(pen); v, k = [], []
    for op, a in pen.value:
        if op == 'moveTo': v.append(a[0]); k.append(1)
        elif op == 'lineTo': v.append(a[0]); k.append(2)
        elif op == 'qCurveTo':
            pts = list(a)
            if len(pts) > 2:  # implied on-curve points
                for i in range(len(pts) - 2):
                    mid = ((pts[i][0] + pts[i+1][0]) / 2, (pts[i][1] + pts[i+1][1]) / 2)
                    v += [pts[i], mid]; k += [3, 3]
                v += [pts[-2], pts[-1]]; k += [3, 3]
            else: v += pts; k += [3] * len(pts)
        elif op == 'curveTo': v += list(a); k += [4] * len(a)
        elif op == 'closePath': v.append((0, 0)); k.append(79)
    return MPath([(x, -y) for x, y in v], k)
out, chars, variants = sys.argv[1], sys.argv[2], [a.split('=', 1) for a in sys.argv[3:]]
data = [(n, json.loads(Path(p).read_text())) for n, p in variants]
cols = plt.get_cmap('tab10')
fig, axs = plt.subplots(len(chars), len(data), figsize=(3.2 * len(data), 3.2 * len(chars)), squeeze=False)
for r, c in enumerate(chars):
    for k, (n, d) in enumerate(data):
        ax = axs[r][k]; ax.add_patch(PathPatch(outline(c), fc='#ddd', ec='#999', lw=0.5))
        for i, s in enumerate(d[c]['s']):
            p = np.asarray(s['p']); col = cols(i % 10)
            ax.plot(p[:, 0], p[:, 1], '-', color=col, lw=1.2)
            ax.scatter(p[:, 0], p[:, 1], s=(p[:, 2] / 12) ** 2, color=col, alpha=0.18, lw=0)
            ax.plot(*p[0, :2], 'o', color=col, ms=4)
            if len(p) > 1:
                ax.annotate('', xy=p[-1, :2], xytext=p[-2, :2], arrowprops=dict(arrowstyle='->', color=col, lw=1.5))
            ax.text(p[0, 0] + 12, p[0, 1] - 12, str(i + 1), color=col, fontsize=10, weight='bold')
        ax.set_xlim(-30, 940); ax.set_ylim(150, -880); ax.set_aspect('equal'); ax.set_xticks([]); ax.set_yticks([])
        ax.set_title(f'{c}  {n}  ({len(d[c]["s"])}획)', fontsize=9)
plt.tight_layout(); plt.savefig(out, dpi=int(__import__("os").environ.get("PLOT_DPI", 70)))  # PLOT_DPI=150 for close checks
