"""Big view of target glyph mask + skeleton with a 50 fu coordinate grid. gridview.py out.png ch [json]"""
import json, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from tgt import Target, STEP
ch = sys.argv[2]; t = Target(ch); g = t.grid
sc = 1.0
W, H = int(t.m.shape[1]*STEP*sc), int(t.m.shape[0]*STEP*sc)
rgb = np.full(t.m.shape + (3,), 255, np.uint8); rgb[t.m] = (210,210,210); rgb[t.sk] = (60,60,60)
img = Image.fromarray(rgb).resize((W, H), Image.NEAREST); d = ImageDraw.Draw(img)
f = ImageFont.truetype("/mnt/user-data/uploads/unknown/unknown.ttf", 13)
def P(x, y): return ((x-g.x0)*sc, (y-g.y0)*sc)
for x in range(-100, 1000, 50):
    d.line([P(x, g.y0), P(x, g.y0+H/sc)], fill=(255,180,180) if x % 100 else (230,90,90), width=1)
    d.text((P(x, 0)[0]+2, 2), str(x), font=f, fill=(200,0,0))
for y in range(-900, 200, 50):
    d.line([P(g.x0, y), P(g.x0+W/sc, y)], fill=(180,180,255) if y % 100 else (90,90,230), width=1)
    d.text((2, P(0, y)[1]+1), str(y), font=f, fill=(0,0,200))
if len(sys.argv) > 3:
    PAL = [(230,25,75),(60,180,75),(0,130,200),(245,130,48),(145,30,180),(0,170,170),(240,50,230),(128,128,0)]
    for i, s in enumerate(json.load(open(sys.argv[3], encoding="utf-8"))[ch]["s"]):
        col = PAL[i % 8]; pts = [P(q[0], q[1]) for q in s["p"]]
        d.line(pts, fill=col, width=4)
        for q in s["p"]:
            r = q[2]/2*sc; c = P(q[0], q[1]); d.ellipse([c[0]-r, c[1]-r, c[0]+r, c[1]+r], outline=col)
        d.ellipse([pts[0][0]-7, pts[0][1]-7, pts[0][0]+7, pts[0][1]+7], fill=col)
        d.text((pts[0][0]-26, pts[0][1]-30), str(i+1), font=ImageFont.truetype("/mnt/user-data/uploads/unknown/unknown.ttf", 26), fill=col)
        a, b = pts[-2], pts[-1]; d.line([a, b], fill=col, width=8)
img.save(sys.argv[1])
