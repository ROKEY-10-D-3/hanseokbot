"""사진들 → 스타일 조합 비교 그림. python gallery.py 사진... --out 결과.png"""
import argparse
import time

import cv2
import numpy as np

from engine import Engine, LineNet, Settings

COMBOS = [
    ("line", dict(style="mix", caricature=0.8)),
    ("line+color", dict(style="mix", caricature=0.8, wash=1.0)),
    ("anime+color", dict(style="anime_style", caricature=0.8, wash=1.0)),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("images", nargs="+")
    ap.add_argument("--out", required=True)
    ap.add_argument("--tile", type=int, default=320)
    ap.add_argument("--size", type=int, default=512)
    a = ap.parse_args()
    net = LineNet()
    rows = []
    for p in a.images:
        img = cv2.imread(p)
        tiles = []
        for name, kw in COMBOS:
            eng = Engine(video=False, net=net)
            t = time.perf_counter()
            r = eng.render(img, Settings(size=a.size, **kw))
            ms = (time.perf_counter() - t) * 1000
            if r is None:
                break
            if not tiles:
                tiles.append(cv2.resize(r["crop"] if kw["caricature"] == 0 else r["crop"], (a.tile, a.tile)))
            t_ = cv2.resize(r["art"], (a.tile, a.tile), interpolation=cv2.INTER_AREA)
            cv2.putText(t_, f"{name} {ms:.0f}ms", (6, 16), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 0, 200), 1, cv2.LINE_AA)
            tiles.append(t_)
        if tiles:
            rows.append(np.hstack(tiles))
    cv2.imwrite(a.out, np.vstack(rows))
    print("saved", a.out)


if __name__ == "__main__":
    main()
