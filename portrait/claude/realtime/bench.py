"""비교 그림 + 속도/깜빡임 측정.
    .venv\\Scripts\\python realtime\\bench.py 사진... --out 결과폴더 [--configs ink:0.5:0.35 ...]
config = 프리셋:강도:선화섞기
"""
import argparse
import sys
from pathlib import Path

import cv2
import numpy as np
import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engine import Engine, Settings  # noqa: E402
from stylizer import PRESETS, Stylizer, bench  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("images", nargs="+")
    ap.add_argument("--out", required=True)
    ap.add_argument("--configs", nargs="+", default=["ink:0.5:0.35", "watercolor:0.5:0.35", "korean:0.55:0.35"])
    ap.add_argument("--compile", action="store_true")
    ap.add_argument("--tile", type=int, default=300)
    a = ap.parse_args()
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    eng = Engine(video=False)
    inputs = []
    for p in a.images:
        r = eng.render(cv2.imread(p), Settings(caricature=1.0))
        if r is not None:
            inputs.append((Path(p).stem, r["crop"], r["art"]))
    st = Stylizer(compile=a.compile)
    rows, log = [], []
    T = a.tile
    for name, crop, art in inputs:
        tiles = [cv2.resize(crop, (T, T)), cv2.resize(art, (T, T))]
        for c in a.configs:
            pre, s, mix = c.split(":")
            st.set_prompt(PRESETS.get(pre, pre)); st.set_strength(float(s)); st.art_mix = float(mix)
            ms, fl, img = bench(st, crop, art, n=20)
            log.append(f"{name} {c}: {ms:.1f} ms ({1000 / ms:.1f} fps), flicker {fl:.2f}")
            t = cv2.resize(img, (T, T), interpolation=cv2.INTER_AREA)
            cv2.putText(t, f"{c} {ms:.0f}ms", (5, 15), 0, 0.42, (0, 0, 255), 1, cv2.LINE_AA)
            tiles.append(t)
        rows.append(np.hstack(tiles))
    cv2.imwrite(str(out / "sheet.png"), np.vstack(rows))
    log.append(f"VRAM peak {torch.cuda.max_memory_allocated() / 2**30:.2f} GiB")
    (out / "log.txt").write_text("\n".join(log), encoding="utf-8")
    print("\n".join(log))


if __name__ == "__main__":
    main()
