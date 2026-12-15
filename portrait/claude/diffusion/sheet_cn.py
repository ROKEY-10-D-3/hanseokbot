"""ControlNet 설정 × 사진 비교. --cfg '이름|preset|strength|cn_scale|steps|guidance'"""
import argparse
import time

import cv2
import numpy as np
import torch

from render_hq import PRESETS, CNRenderer, LineartAnnotator, flatten, keep_colors, prep_both, prep_crop


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("images", nargs="+")
    ap.add_argument("--out", required=True)
    ap.add_argument("--cfg", action="append", required=True)
    ap.add_argument("--tile", type=int, default=320)
    ap.add_argument("--wash", type=float, default=0.85)
    ap.add_argument("--caricature", type=float, default=1.0)
    ap.add_argument("--init", default="photo", help="photo(캐리커처 크롭) | wash(엔진 담채)")
    ap.add_argument("--ctl", default="annot", help="annot(사진 선화) | engine")
    a = ap.parse_args()
    R = CNRenderer()
    A = LineartAnnotator() if a.ctl == "annot" else None
    rows, times = [], []
    for p in a.images:
        img = cv2.imread(p)
        init, line = prep_both(img, a.caricature, wash=a.wash)
        if a.init == "photo" or A is not None:
            crop = prep_crop(img, a.caricature)
            if a.init == "photo":
                init = crop
            elif a.init == "flat":
                init = flatten(crop)
            if A is not None:
                line = A(crop)
        tiles = [cv2.resize(init, (a.tile, a.tile))]
        for spec in a.cfg:
            n, preset, stg, cs, steps, gd, *rest = spec.split("|")
            colorfix = float(rest[0]) if rest else 0.0
            t = time.perf_counter()
            art = R(init, line, PRESETS[preset]["prompt"], float(stg), int(steps), float(cs), float(gd))
            if colorfix > 0:
                art = keep_colors(art, crop, colorfix)
            torch.cuda.synchronize()
            dt = time.perf_counter() - t
            times.append(dt)
            tile = cv2.resize(art, (a.tile, a.tile), interpolation=cv2.INTER_AREA)
            cv2.putText(tile, f"{n} {dt:.2f}s", (6, 16), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 0, 220), 1, cv2.LINE_AA)
            tiles.append(tile)
        rows.append(np.hstack(tiles))
    cv2.imwrite(a.out, np.vstack(rows))
    print(f"saved {a.out} median {np.median(times[1:]):.2f}s peak VRAM {torch.cuda.max_memory_allocated() / 2**30:.2f} GiB")


if __name__ == "__main__":
    main()
