"""Check a Tegaki glyphData.json (Hangul) for robot-writing problems.

Checks per syllable:
  count   : stroke count vs standard handwriting stroke count of its jamo
  reverse : horizontal stroke drawn right->left, or vertical/diagonal drawn bottom->top
  order   : a final-consonant (bottom) stroke drawn before an upper stroke
  retrace : a stroke that doubles back on itself (pen passes the same ink twice)
  short   : a tiny fragment stroke
Outputs a CSV report and contact-sheet PNGs of flagged glyphs.
"""
import csv
import json
import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

DATA, FONT, OUT = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3])
OUT.mkdir(parents=True, exist_ok=True)

CHO = [1, 2, 1, 2, 4, 3, 3, 4, 8, 2, 4, 1, 2, 4, 3, 2, 3, 4, 3]
JUNG = [2, 3, 3, 4, 2, 3, 3, 4, 2, 4, 5, 3, 3, 2, 4, 5, 3, 3, 1, 2, 1]
JONG = [0, 1, 2, 3, 1, 3, 4, 2, 3, 4, 6, 7, 5, 6, 7, 6, 3, 4, 6, 2, 4, 1, 2, 3, 2, 3, 4, 3]
CHO_N = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ"
JUNG_N = "ㅏㅐㅑㅒㅓㅔㅕㅖㅗㅘㅙㅚㅛㅜㅝㅞㅟㅠㅡㅢㅣ"
JONG_N = ["", "ㄱ", "ㄲ", "ㄳ", "ㄴ", "ㄵ", "ㄶ", "ㄷ", "ㄹ", "ㄺ", "ㄻ", "ㄼ", "ㄽ", "ㄾ", "ㄿ", "ㅀ",
          "ㅁ", "ㅂ", "ㅄ", "ㅅ", "ㅆ", "ㅇ", "ㅈ", "ㅊ", "ㅋ", "ㅌ", "ㅍ", "ㅎ"]

data = json.loads(DATA.read_text(encoding="utf-8"))


def decompose(ch):
    c = ord(ch) - 0xAC00
    if not 0 <= c < 11172:
        return None
    return c // 588, (c // 28) % 21, c % 28


def length(p):
    return sum(math.dist(p[i][:2], p[i + 1][:2]) for i in range(len(p) - 1))


def remove_spurs(s, max_len=150.0):
    """Cut small out-and-back excursions (serif/spur nubs the generator leaves at
    corners, usually with ~0 width). Returns (clean_points, n_removed)."""
    pts, removed, i = list(s), 0, 0
    while i < len(pts) - 2:
        run, cut = 0.0, None
        for j in range(i + 1, len(pts)):
            run += math.dist(pts[j - 1][:2], pts[j][:2])
            if run > max_len:
                break
            if j >= i + 2 and math.dist(pts[i][:2], pts[j][:2]) < max(12.0, 0.25 * pts[i][2]) and run > 20:
                cut = j
        if cut is not None:
            del pts[i + 1:cut + 1]
            removed += 1
        else:
            i += 1
    return pts, removed


def check(ch, g):
    raw = [s["p"] for s in g["s"]]
    cleaned = [remove_spurs(s) for s in raw]
    strokes = [c[0] for c in cleaned]
    issues = []
    nspur = sum(c[1] for c in cleaned)
    if nspur:
        issues.append(("spur", f"작은 돌출 {nspur}곳 (자동 제거 가능)"))
    dec = decompose(ch)
    if dec is None:
        return strokes, issues, None
    cho, jung, jong = dec
    expected = CHO[cho] + JUNG[jung] + JONG[jong]
    n = len(strokes)
    if n != expected:
        issues.append(("count", f"{n}획 (표준 {expected}획)"))

    allp = np.array([q[:2] for s in strokes for q in s])
    x0, y0 = allp.min(0)
    x1, y1 = allp.max(0)
    hgt = max(y1 - y0, 1)

    rev = []
    for i, s in enumerate(strokes):
        if len(s) < 2:
            continue
        L = length(s)
        if L < 0.04 * hgt:
            issues.append(("short", f"{i + 1}번 획이 매우 짧음"))
            continue
        dx, dy = s[-1][0] - s[0][0], s[-1][1] - s[0][1]
        if math.hypot(dx, dy) < 0.25 * L:  # loop-like (ㅇ etc.)
            continue
        if abs(dx) > 2 * abs(dy):
            if dx < 0:
                rev.append(i + 1)
        elif dy < 0:
            rev.append(i + 1)
    if rev:
        issues.append(("reverse", "방향 반대: " + ",".join(map(str, rev)) + "번"))

    # retrace: the pen goes back over ink it already laid in the same stroke
    # (a sharp corner like ㄱ is fine; it only counts if the path after the
    # turn runs on top of the path before it)
    def seg_dist(p, a, b):
        p, a, b = map(np.asarray, (p, a, b))
        ab = b - a
        t = np.clip(np.dot(p - a, ab) / (np.dot(ab, ab) + 1e-9), 0, 1)
        return np.linalg.norm(p - (a + t * ab))

    ret = []
    for i, s in enumerate(strokes):
        pts = [q[:2] for q in s]
        wmax = max(q[2] for q in s) if len(s[0]) > 2 else 40
        found = False
        for k in range(1, len(pts) - 1):
            a = np.subtract(pts[k], pts[k - 1])
            b = np.subtract(pts[k + 1], pts[k])
            na, nb = np.linalg.norm(a), np.linalg.norm(b)
            if na < 1e-6 or nb < 1e-6 or np.dot(a, b) / (na * nb) > math.cos(math.radians(120)):
                continue
            # walk forward ~40 units and see if it stays on the earlier path
            after, run = [], 0.0
            for m in range(k + 1, len(pts)):
                run += math.dist(pts[m - 1], pts[m])
                after.append(pts[m])
                if run > 90:
                    break
            before = pts[:k + 1]
            if run > 70 and all(
                min(seg_dist(p, before[j], before[j + 1]) for j in range(len(before) - 1)) < 0.35 * wmax
                for p in after
            ):
                found = True
                break
        if found:
            ret.append(i + 1)
    # wrong merge: a long vertical-down run followed by a long right-to-left
    # horizontal run in the same stroke (e.g. ㅏ's stem joined to a final ㄱ)
    mer = []
    for i, s in enumerate(strokes):
        pts = [q[:2] for q in s]
        for k in range(1, len(pts) - 1):
            # look back for a vertical run ending at k, forward for a leftward run starting at k
            bx = [pts[j] for j in range(k, -1, -1)]
            back = next((q for q in bx if math.dist(q, pts[k]) >= 150), None)
            fwd = next((q for q in pts[k:] if math.dist(q, pts[k]) >= 120), None)
            if back is None or fwd is None:
                continue
            vdx, vdy = pts[k][0] - back[0], pts[k][1] - back[1]
            hdx, hdy = fwd[0] - pts[k][0], fwd[1] - pts[k][1]
            if vdy > 0 and abs(vdx) < 0.35 * vdy and hdx < 0 and abs(hdy) < 0.45 * abs(hdx):
                mer.append(i + 1)
                break
    if mer:
        issues.append(("merge", "다른 자모와 잘못 이어짐: " + ",".join(map(str, mer)) + "번"))
    if ret:
        issues.append(("retrace", "되돌아감: " + ",".join(map(str, ret)) + "번"))

    if jong:
        cut = y0 + 0.62 * hgt
        cys = [np.mean([q[1] for q in s]) for s in strokes]
        final = [cy > cut for cy in cys]
        if any(final):
            first_final = final.index(True)
            late_upper = [i + 1 for i in range(first_final + 1, n) if not final[i]]
            if late_upper:
                issues.append(("order", "받침을 먼저 씀 (" + ",".join(map(str, late_upper)) + "번이 받침 뒤)"))
    return strokes, issues, (CHO_N[cho] + JUNG_N[jung] + JONG_N[jong])


rows, flagged = [], []
for ch, g in data.items():
    strokes, issues, jamo = check(ch, g)
    if jamo is None:
        continue
    kinds = sorted({k for k, _ in issues})
    rows.append({"글자": ch, "자모": jamo, "획수": len(strokes), "문제": " / ".join(m for _, m in issues),
                 "유형": ",".join(kinds)})
    if {k for k, _ in issues} - {"spur"}:
        flagged.append((ch, strokes, [x for x in issues if x[0] != "spur"]))

with open(OUT / "report.csv", "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=["글자", "자모", "획수", "유형", "문제"])
    w.writeheader()
    w.writerows(rows)

total = len(rows)
summary = {k: sum(1 for r in rows if k in r["유형"].split(",")) for k in ["spur", "count", "reverse", "order", "merge", "retrace", "short"]}
print("hangul glyphs:", total, "flagged:", len(flagged))
print(summary)

# ---- contact sheets -------------------------------------------------------
CELL, COLS, ROWS = 220, 8, 6
PALETTE = [(230, 25, 75), (60, 180, 75), (0, 130, 200), (245, 130, 48), (145, 30, 180), (70, 200, 200),
           (240, 50, 230), (128, 128, 0), (0, 0, 128), (170, 110, 40), (128, 0, 0), (0, 128, 128)]
font_big = ImageFont.truetype(FONT, int(CELL * 0.62))
label_font = ImageFont.truetype(FONT, 16)
num_font = ImageFont.truetype(FONT, 13)
scale = CELL * 0.62 / 1000


def draw_cell(img, ox, oy, ch, strokes, issues):
    d = ImageDraw.Draw(img)
    base_x, base_y = ox + 20, oy + CELL * 0.80
    d.text((base_x, base_y), ch, font=font_big, fill=(222, 222, 222), anchor="ls")
    for i, s in enumerate(strokes):
        col = PALETTE[i % len(PALETTE)]
        pts = [(base_x + p[0] * scale, base_y + p[1] * scale) for p in s]
        if len(pts) > 1:
            d.line(pts, fill=col, width=2)
            # arrow head at end
            (ax, ay), (bx, by) = pts[-2], pts[-1]
            ang = math.atan2(by - ay, bx - ax)
            for da in (2.6, -2.6):
                d.line([(bx, by), (bx + 7 * math.cos(ang + da), by + 7 * math.sin(ang + da))], fill=col, width=2)
        sx, sy = pts[0]
        d.ellipse([sx - 3, sy - 3, sx + 3, sy + 3], fill=col)
        d.text((sx - 12, sy - 14), str(i + 1), font=num_font, fill=col)
    kinds = sorted({k for k, _ in issues})
    d.text((ox + 6, oy + CELL - 22), f"{ch}  " + ",".join(kinds), font=label_font, fill=(200, 0, 0))
    d.rectangle([ox, oy, ox + CELL - 1, oy + CELL - 1], outline=(200, 200, 200))


per = COLS * ROWS
for page in range(math.ceil(len(flagged) / per)):
    img = Image.new("RGB", (COLS * CELL, ROWS * CELL), "white")
    for j, (ch, strokes, issues) in enumerate(flagged[page * per:(page + 1) * per]):
        draw_cell(img, (j % COLS) * CELL, (j // COLS) * CELL, ch, strokes, issues)
    img.save(OUT / f"flagged_{page + 1:02d}.png")
print("pages:", math.ceil(len(flagged) / per))
