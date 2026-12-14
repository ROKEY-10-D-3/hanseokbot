"""Draw glyphs big, with stroke numbers, directions and point indices.
Usage: show.py glyphData.json out.png chars"""
import json
import math
import sys

from PIL import Image, ImageDraw, ImageFont

FONT = "/mnt/user-data/uploads/unknown/unknown.ttf"
data = json.load(open(sys.argv[1], encoding="utf-8"))
chars = sys.argv[3]
C = 520
sc = C * 0.72 / 1000
PAL = [(230, 25, 75), (60, 180, 75), (0, 130, 200), (245, 130, 48), (145, 30, 180), (0, 170, 170),
       (240, 50, 230), (128, 128, 0), (0, 0, 128), (170, 110, 40), (128, 0, 0)]
fb = ImageFont.truetype(FONT, int(C * 0.72))
nf = ImageFont.truetype(FONT, 22)
pf = ImageFont.truetype(FONT, 12)
cols = min(4, len(chars))
rows = math.ceil(len(chars) / cols)
img = Image.new("RGB", (cols * C, rows * C), "white")
d = ImageDraw.Draw(img)
for j, ch in enumerate(chars):
    ox, oy = (j % cols) * C, (j // cols) * C
    bx, by = ox + 25, oy + C * 0.83
    d.text((bx, by), ch, font=fb, fill=(225, 225, 225), anchor="ls")
    for i, s in enumerate(data[ch]["s"]):
        col = PAL[i % len(PAL)]
        pts = [(bx + p[0] * sc, by + p[1] * sc) for p in s["p"]]
        d.line(pts, fill=col, width=3)
        for k, (x, y) in enumerate(pts):
            d.text((x + 3, y + 2), str(k), font=pf, fill=col)
        (ax, ay), (qx, qy) = pts[-2], pts[-1]
        an = math.atan2(qy - ay, qx - ax)
        for da in (2.6, -2.6):
            d.line([(qx, qy), (qx + 14 * math.cos(an + da), qy + 14 * math.sin(an + da))], fill=col, width=3)
        d.ellipse([pts[0][0] - 6, pts[0][1] - 6, pts[0][0] + 6, pts[0][1] + 6], fill=col)
        d.text((pts[0][0] - 26, pts[0][1] - 26), str(i + 1), font=nf, fill=col)
    d.text((ox + 8, oy + 6), ch, font=nf, fill=(0, 0, 0))
    d.rectangle([ox, oy, ox + C - 1, oy + C - 1], outline=(190, 190, 190))
img.save(sys.argv[2])
