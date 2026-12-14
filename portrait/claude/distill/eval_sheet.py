"""비교 그림: 사진 크롭 | BrushSD(교사) | 우리 모델 | QMUPD. 사용자 웹캠 사진은 평가에만 쓴다."""
import argparse
import glob
import sys
import time
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "commercial"))
sys.path.insert(0, str(ROOT / "distill"))
from engine import Engine, Settings, paper_texture  # noqa: E402
from brushpen import ink_on_paper  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--synthetic", default="")
    ap.add_argument("--tile", type=int, default=300)
    a = ap.parse_args()
    from brush_sd import BrushSD
    from own_model import OwnBrush
    from qmupd import QMUPD
    sd, own, q = BrushSD(), OwnBrush(), QMUPD()
    eng = Engine(video=False, net=lambda src, style: np.ones(src.shape[:2], np.float32))
    st = Settings(size=512, style="contour_style", wash=0.0, caricature=0.0, zoom=2.0)
    paper = paper_texture(512, 512)
    cams = sorted(glob.glob(str(ROOT / "captures" / "*_camera.png")))
    pick = cams[::max(1, len(cams) // 5)][:5]
    syn = sorted(glob.glob(str(Path(a.synthetic) / "src" / "*.png")))[-2:] if a.synthetic else []
    T, rows, ms = a.tile, [], []
    for f in pick + syn:
        img = cv2.imread(f)
        src = img if "distill" in f else None
        if src is None:
            r = eng.render(img, st)
            if r is None:
                continue
            src = r["src"]
        teach, _ = sd(src, strength=0.7, cn_scale=1.0, guidance=1.5)
        t = time.perf_counter()
        mine = own(src)
        ms.append((time.perf_counter() - t) * 1000)
        qm = q(src, (0, 1, 0))
        tiles = [cv2.resize(src, (T, T))] + [cv2.resize(ink_on_paper(x, paper), (T, T), interpolation=cv2.INTER_AREA)
                                             for x in (teach, mine, qm)]
        for tl, name in zip(tiles[1:], ("teacher (SD)", "own model", "QMUPD")):
            cv2.putText(tl, name, (6, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 200), 1, cv2.LINE_AA)
        rows.append(np.hstack(tiles))
    cv2.imwrite(a.out, np.vstack(rows))
    print("own model ms (median, incl. first):", round(float(np.median(ms)), 1), "saved", a.out)


if __name__ == "__main__":
    main()
