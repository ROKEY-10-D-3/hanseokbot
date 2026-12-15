"""사진 → 모드별 결과 비교 그림과 통계 (웹캠 없이 시험).

    python snap.py 사진.jpg [사진2 ...] --out outputs/<실행명>
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import sys
import time
from pathlib import Path

import cv2
import numpy as np

from pipeline import Params, Pipeline, make_strokes
from vectorize import RobotModel, render, stats

MODES = ("lines", "hybrid", "landmarks")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("images", nargs="+")
    ap.add_argument("--out", required=True)
    ap.add_argument("--paper-mm", type=float, default=150.0)
    ap.add_argument("--ink", type=float, default=Params.ink)
    ap.add_argument("--sigma", type=float, default=Params.sigma)
    args = ap.parse_args()
    out = Path(args.out)
    if out.exists():
        raise SystemExit(f"{out} 이미 있음 — 새 실행명을 쓰세요")
    out.mkdir(parents=True)
    params = Params(ink=args.ink, sigma=args.sigma)
    robot = RobotModel(mm_per_px=args.paper_mm / params.size)
    rows, run = [], [f"command: python {' '.join(sys.argv)}", f"params: {params.__dict__}",
                     f"robot: {robot.__dict__}"]
    for path in args.images:
        img = cv2.imread(path)
        run.append(f"input: {path} sha256={hashlib.sha256(Path(path).read_bytes()).hexdigest()}")
        pipe = Pipeline(video=False, params=params)
        t = time.perf_counter()
        r = pipe.process(img)
        t_pipe = (time.perf_counter() - t) * 1000
        if r is None:
            print("얼굴 없음:", path)
            continue
        tiles = [r["crop"], cv2.cvtColor(255 - r["mask"], cv2.COLOR_GRAY2BGR)]
        for m in MODES:
            t = time.perf_counter()
            s = make_strokes(m, r["mask"], r["lm"], params.min_len_px, params.outer_min_len_px, r["person"],
                             r["edge"], r)
            ms = (time.perf_counter() - t) * 1000
            st = stats(s, robot)
            rows.append({"image": Path(path).name, "mode": m, **st, "pipe_ms": round(t_pipe), "stroke_ms": round(ms)})
            tile = render(s, r["mask"].shape)
            cv2.putText(tile, f"{m}: {st['strokes']} strokes, {st['est_time_s'] / 60:.1f} min", (6, 18),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 0, 200), 1, cv2.LINE_AA)
            tiles.append(tile)
        cv2.imwrite(str(out / f"{Path(path).stem}_panel.png"), np.hstack(tiles))
    with open(out / "stats.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    (out / "RUN.txt").write_text("\n".join(run) + "\n", encoding="utf-8")
    for r_ in rows:
        print(r_)


if __name__ == "__main__":
    main()
