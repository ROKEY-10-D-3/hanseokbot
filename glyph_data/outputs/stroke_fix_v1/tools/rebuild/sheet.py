"""Contact sheets of all Hangul glyphs in a glyphData.json: numbered strokes with
start dots and end arrows over the font outline.
Usage: sheet.py glyphData.json font.ttf outdir [chars]"""
import json
import math
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

SRC, FONT, OUT = sys.argv[1], sys.argv[2], Path(sys.argv[3])
ONLY = sys.argv[4] if len(sys.argv) > 4 else None
OUT.mkdir(parents=True, exist_ok=True)
data = json.load(open(SRC, encoding="utf-8"))
chars = [c for c in data if len(c) == 1 and 0 <= ord(c) - 0xAC00 < 11172 and (ONLY is None or c in ONLY)]

CELL, COLS, ROWS = 200, 10, 7
PAL = [(230, 25, 75), (60, 180, 75), (0, 130, 200), (245, 130, 48), (145, 30, 180), (70, 190, 190),
       (240, 50, 230), (128, 128, 0), (0, 0, 128), (170, 110, 40), (128, 0, 0), (0, 128, 128)]
fb = ImageFont.truetype(FONT, int(CELL * 0.62))
nf = ImageFont.truetype(FONT, 13)
lf = ImageFont.truetype(FONT, 15)
sc = CELL * 0.62 / 1000

per = COLS * ROWS
for page in range(math.ceil(len(chars) / per)):
    img = Image.new("RGB", (COLS * CELL, ROWS * CELL), "white")
    d = ImageDraw.Draw(img)
    for j, ch in enumerate(chars[page * per:(page + 1) * per]):
        ox, oy = (j % COLS) * CELL, (j // COLS) * CELL
        bx, by = ox + 22, oy + CELL * 0.80
        d.text((bx, by), ch, font=fb, fill=(222, 222, 222), anchor="ls")
        for i, s in enumerate(data[ch]["s"]):
            col = PAL[i % len(PAL)]
            pts = [(bx + p[0] * sc, by + p[1] * sc) for p in s["p"]]
            if len(pts) < 2:
                continue
            d.line(pts, fill=col, width=2)
            (ax, ay), (qx, qy) = pts[-2], pts[-1]
            an = math.atan2(qy - ay, qx - ax)
            for da in (2.6, -2.6):
                d.line([(qx, qy), (qx + 7 * math.cos(an + da), qy + 7 * math.sin(an + da))], fill=col, width=2)
            d.ellipse([pts[0][0] - 3, pts[0][1] - 3, pts[0][0] + 3, pts[0][1] + 3], fill=col)
            d.text((pts[0][0] - 11, pts[0][1] - 13), str(i + 1), font=nf, fill=col)
        d.text((ox + 5, oy + CELL - 20), f"{ch} {len(data[ch]['s'])}", font=lf, fill=(0, 0, 0))
        d.rectangle([ox, oy, ox + CELL - 1, oy + CELL - 1], outline=(200, 200, 200))
    img.save(OUT / f"sheet_{page + 1:02d}.png")
print(len(chars), "glyphs,", math.ceil(len(chars) / per), "pages")
