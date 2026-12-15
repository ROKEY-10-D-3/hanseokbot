"""웹캠 실시간 초상 선화. 화면의 그림 = 로봇이 그릴 획(굵기 포함)을 그대로 그린 것.

    python live.py [--cam 1] [--paper-mm 150]

키: 1 선화(원본 마스크) 2 획 3 혼합(기본) 4 랜드마크(기존 방식)
    [ ] 선 양(자동 임계값의 목표 선 비율)   - = 선 굵기/단순화   b 배경 제거   space 저장   q/ESC 종료
"""
from __future__ import annotations

import argparse
import json
import threading
import time
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

from pipeline import Params, Pipeline, make_strokes
from vectorize import RobotModel, render, stats

MODES = {ord("1"): "mask", ord("2"): "lines", ord("3"): "hybrid", ord("4"): "landmarks"}
CAPTURES = Path(__file__).parent / "captures"


class StrokeWorker(threading.Thread):
    """획 추출을 별도 스레드에서. 화면은 카메라 속도로 돌고, 획은 준비되는 대로 바뀐다."""

    def __init__(self):
        super().__init__(daemon=True)
        self.cv = threading.Condition()
        self.job = None
        self.result = None  # (strokes, shape, ms)
        self.running = True

    def submit(self, mode, mask, lm, min_len):
        with self.cv:
            self.job = (mode, mask, lm, min_len)
            self.cv.notify()

    def run(self):
        while self.running:
            with self.cv:
                while self.job is None and self.running:
                    self.cv.wait(0.1)
                job, self.job = self.job, None
            if job is None:
                continue
            t = time.perf_counter()
            mode, mask, lm, min_len = job
            s = make_strokes(mode, mask, lm, *min_len)
            self.result = (mode, s, mask.shape, (time.perf_counter() - t) * 1000)


def put(img, text, y, color=(40, 40, 40)):
    cv2.putText(img, text, (10, y), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 3, cv2.LINE_AA)
    cv2.putText(img, text, (10, y), cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 1, cv2.LINE_AA)


def save(strokes, frame, crop, preview, st, params, robot):
    d = CAPTURES / datetime.now().strftime("%Y%m%d_%H%M%S")
    d.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(d / "camera.png"), frame)
    cv2.imwrite(str(d / "crop.png"), crop)
    cv2.imwrite(str(d / "preview.png"), preview)
    data = {
        "size_px": params.size,
        "mm_per_px": robot.mm_per_px,
        "params": params.__dict__,
        "stats": st,
        "strokes": [{"source": s.source,
                     "pts": np.round(s.pts, 2).tolist(),
                     "width_px": None if s.width is None else np.round(s.width, 2).tolist()}
                    for s in strokes],
    }
    (d / "strokes.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return d


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cam", type=int, default=1)
    ap.add_argument("--paper-mm", type=float, default=150.0, help="그림 한 변 길이(mm) — 시간 추정용")
    ap.add_argument("--width", type=int, default=1280)
    args = ap.parse_args()

    cap = cv2.VideoCapture(args.cam, cv2.CAP_DSHOW)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, args.width)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, args.width * 9 // 16)
    if not cap.isOpened():
        raise SystemExit(f"카메라 {args.cam}을 열 수 없습니다")

    params = Params()
    pipe = Pipeline(video=True, params=params)
    robot = RobotModel(mm_per_px=args.paper_mm / params.size)
    worker = StrokeWorker()
    worker.start()
    mode = "hybrid"
    frozen_until, frozen = 0.0, None
    fps, t_prev = 0.0, time.perf_counter()
    win = "HANSEOKBOT portrait (q: quit)"
    cv2.namedWindow(win, cv2.WINDOW_NORMAL)

    while True:
        ok, frame = cap.read()
        if not ok:
            break
        frame = cv2.flip(frame, 1)  # 거울처럼
        out = pipe.process(frame, int(time.monotonic() * 1000))
        S = params.size
        disp_scale = 720 / S

        if out is None:
            right = np.full((720, 720, 3), 255, np.uint8)
            put(right, "no face", 30, (0, 0, 200))
            left = cv2.resize(frame, (int(frame.shape[1] * 720 / frame.shape[0]), 720))
        else:
            left = cv2.resize(out["crop"], (720, 720))
            if mode == "mask":
                right = cv2.cvtColor(255 - cv2.resize(out["mask"], (720, 720), interpolation=cv2.INTER_NEAREST),
                                     cv2.COLOR_GRAY2BGR)
                st, ms = None, 0
            else:
                worker.submit(mode, out["mask"], out["lm"], (params.min_len_px, params.outer_min_len_px, out["person"]))
                res = worker.result
                if res and res[0] == mode:
                    _, strokes, shape, ms = res
                    right = render(strokes, shape, disp_scale)
                    st = stats(strokes, robot)
                else:
                    right, st, ms, strokes = np.full((720, 720, 3), 255, np.uint8), None, 0, []
            if time.time() < frozen_until and frozen is not None:
                right = frozen
            put(right, f"mode {mode}  fps {fps:4.1f}  stroke {ms:4.0f} ms", 20)
            if st:
                put(right, f"strokes {st['strokes']}  short<5mm {st['short_lt5mm']}  "
                           f"est {st['est_time_s'] / 60:.1f} min (est.)", 40)
            put(right, f"ink {params.ink:.2f} (thresh {params.thresh:.2f})  sigma {params.sigma:.2f}  bg-removal {params.remove_bg}", 60)

        h = 720
        view = np.hstack([cv2.resize(left, (int(left.shape[1] * h / left.shape[0]), h)), right])
        cv2.imshow(win, view)

        now = time.perf_counter()
        fps = 0.9 * fps + 0.1 / max(now - t_prev, 1e-3)
        t_prev = now

        k = cv2.waitKey(1) & 0xFF
        if k in (ord("q"), 27):
            break
        if k in MODES:
            mode = MODES[k]
        elif k == ord("["):
            params.ink = max(0.04, params.ink - 0.02)
        elif k == ord("]"):
            params.ink = min(0.30, params.ink + 0.02)
        elif k == ord("-"):
            params.sigma = max(0.4, params.sigma - 0.1)
        elif k == ord("="):
            params.sigma = min(3.0, params.sigma + 0.1)
        elif k == ord("b"):
            params.remove_bg = not params.remove_bg
        elif k == ord(" ") and out is not None and mode != "mask" and worker.result:
            _, strokes, shape, _ = worker.result
            hi = render(strokes, shape, 4.0)  # 저장용 고해상도
            d = save(strokes, frame, out["crop"], hi, stats(strokes, robot), params, robot)
            frozen, frozen_until = right.copy(), time.time() + 2.0
            put(frozen, f"saved: {d.name}", 80, (0, 120, 0))
            print("saved", d)

    worker.running = False
    cap.release()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
