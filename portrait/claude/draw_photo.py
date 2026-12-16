"""사진 파일 → 선화 (얼굴이 없어도 됨). 로봇은 움직이지 않는다.

    python draw_photo.py 사진.jpg [사진2 ...] --out outputs/<실행명> [--mode brush|art|ink|lineart] [--fill 1|2|3] [--detail 1|2|3] [--eye 1~5] [--no-face]

brush(기본): 사진 → 신경망 선화 → 긴 붓 획.   art: 이미 그려진 선화(생성 AI 그림 등, 흰 바탕)를 그대로 붓 획으로.
결과: <이름>.png(사진 | 선화), <이름>_line.png(선화만, 크게), <이름>.json(획). 얼굴이 있으면 얼굴을 크게 자르고, 없으면 가운데를 정사각으로 자른다.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import cv2
import numpy as np

import photoline
import portrait_ink
from pipeline import Params, Pipeline, make_strokes
from vectorize import RobotModel, render, stats


def square(im: np.ndarray) -> np.ndarray:
    h, w = im.shape[:2]
    n = min(h, w)
    return im[(h - n) // 2:(h + n) // 2, (w - n) // 2:(w + n) // 2]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("images", nargs="+")
    ap.add_argument("--out", required=True)
    ap.add_argument("--detail", type=int, choices=(1, 2, 3), default=2, help="ink·lineart의 자세함")
    ap.add_argument("--mode", choices=("brush", "art", "ink", "lineart"), default="brush", help="brush는 처음 한 번 bash get_model.sh")
    ap.add_argument("--fill", type=int, choices=(1, 2, 3), default=2, help="brush의 머리: 1 테두리만, 2 결이 보이게, 3 촘촘히")
    ap.add_argument("--eye", type=int, choices=range(1, 6), default=3, help="눈 크기")
    ap.add_argument("--no-face", action="store_true", help="얼굴을 찾지 않고 사진 가운데를 그대로")
    a = ap.parse_args()
    out = Path(a.out)
    if out.exists():
        raise SystemExit(f"{out} 이미 있음 — 새 실행명을 쓰세요")
    out.mkdir(parents=True)
    p = Params(detail=a.detail, fill=a.fill, eye_size=a.eye)
    pipe = None if a.no_face else Pipeline(video=False, params=p)
    run = [f"command: python {' '.join(sys.argv)}", f"params: {p.__dict__}"]
    for i, path in enumerate(a.images):
        im = cv2.imread(path)
        if im is None:
            print("읽지 못함:", path)
            continue
        run.append(f"input: {path} sha256={hashlib.sha256(Path(path).read_bytes()).hexdigest()}")
        if a.mode == "art":                                    # 자르지 않고 흰 여백을 채워 정사각으로
            h, w = im.shape[:2]
            m = max(h, w)
            src = cv2.copyMakeBorder(im, (m - h) // 2, m - h - (m - h) // 2, (m - w) // 2, m - w - (m - w) // 2,
                                     cv2.BORDER_CONSTANT, value=(255, 255, 255))
            big = cv2.resize(src, (1024, 1024), interpolation=cv2.INTER_AREA if m > 1024 else cv2.INTER_CUBIC)
            r = pipe.face.landmarks(big) if pipe else None
            st = portrait_ink.art(src, None if r is None else r * p.size / 1024)
        elif (r := pipe.process(im) if pipe else None) is not None:
            src = r["crop"]
            st = make_strokes(a.mode, r["mask"], r["lm"], person=r["person"], edge=r["edge"], extra=r)
        else:
            src = square(im)
            st = portrait_ink.scene(portrait_ink.shared(), src, a.fill) if a.mode == "brush" else getattr(photoline, a.mode)(src, detail=a.detail)
        x = stats(st, RobotModel(mm_per_px=photoline.MM))
        n = 2 * p.size
        name = f"{i:02d}_{Path(path).stem}"
        cv2.imwrite(str(out / f"{name}.png"), np.hstack([cv2.resize(src, (n, n)), portrait_ink.preview(st, n) if a.mode in ("brush", "art") else render(st, (p.size, p.size), 2, paper=True)]))
        if a.mode in ("brush", "art"):
            cv2.imwrite(str(out / f"{name}_line.png"), portrait_ink.preview(st, 1536))
        (out / f"{name}.json").write_text(json.dumps({"stats": x, "strokes": [
            {"pts": s.pts.round(2).tolist(), "width_px": s.width.round(2).tolist(), "source": s.source} for s in st]},
            ensure_ascii=False), encoding="utf-8")
        print(f"{path}: {'얼굴' if r is not None else '얼굴 없음'}, {x['strokes']}획, 약 {x['est_time_s'] / 60:.1f}분(추정)")
    (out / "RUN.txt").write_text("\n".join(run), encoding="utf-8")


if __name__ == "__main__":
    main()
