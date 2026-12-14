"""설정 × 사진 비교 그림. python sheet.py --out sheet.png --cfg 'name|preset|strength|steps' ... 사진..."""
from __future__ import annotations

import argparse
import time

import cv2
import numpy as np
import torch

from render_hq import HQRenderer, prep_crop, prep_init


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("images", nargs="+")
    ap.add_argument("--out", required=True)
    ap.add_argument("--cfg", action="append", required=True, help="이름|preset|strength|steps[|prompt]")
    ap.add_argument("--tile", type=int, default=320)
    ap.add_argument("--caricature", type=float, default=1.0)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--init", default="photo", help="photo | art | wash")
    a = ap.parse_args()
    R = HQRenderer()
    if a.init == "photo":
        crops = [prep_crop(cv2.imread(p), a.caricature) for p in a.images]
    else:
        crops = [prep_init(cv2.imread(p), a.caricature, wash=0.85 if a.init == "wash" else 0.0) for p in a.images]
    rows, times = [], []
    for c in crops:
        tiles = [cv2.resize(c, (a.tile, a.tile))]
        for spec in a.cfg:
            parts = spec.split("|")
            name, preset, strength, steps = parts[0], parts[1], float(parts[2]), int(parts[3])
            over = dict(strength=strength, steps=steps)
            if len(parts) > 4:
                over["prompt"] = parts[4]
            t = time.perf_counter()
            art = R(c, preset, seed=a.seed, **over)
            torch.cuda.synchronize()
            dt = time.perf_counter() - t
            times.append(dt)
            tile = cv2.resize(art, (a.tile, a.tile), interpolation=cv2.INTER_AREA)
            cv2.putText(tile, f"{name} {dt:.2f}s", (6, 16), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 0, 220), 1, cv2.LINE_AA)
            tiles.append(tile)
        rows.append(np.hstack(tiles))
    cv2.imwrite(a.out, np.vstack(rows))
    print(f"saved {a.out}  median {np.median(times[1:] or times):.2f}s  "
          f"peak VRAM {torch.cuda.max_memory_allocated() / 2**30:.2f} GiB")


if __name__ == "__main__":
    main()
