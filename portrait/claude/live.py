"""웹캠 실시간 초상 선화. 화면의 그림 = 로봇이 그릴 획(굵기 포함)을 그대로 그린 것.

    python live.py [--cam 1] [--paper-mm 96]

키: 1 2 3 4 5 눈 크기(3 보통·기본, 1 가장 작게, 5 가장 크게)   r 또는 화면 클릭: 5초 녹화(3초 뒤 시작, captures/에 저장)   m 그리기 방식(붓펜 초상화 → 먹 그림 → 선화 → 부위 그림 → 옛 선화 → 랜드마크 → 원본 마스크)
    붓펜 초상화(brush, 기본)는 신경망이라 3~7초마다 바뀜. 처음 한 번 bash get_model.sh
    붓펜 초상화·먹 그림(ink)·선화(lineart)는 얼굴이 없어도 화면 가운데를 그림
    [ ] 붓펜 초상화: 머리 1 테두리 · 2 결이 보이게 · 3 촘촘히   그 밖: 선 양(먹 그림·선화: 자세함 1~3, 나머지: 목표 선 비율)   - = 선 굵기/단순화   b 배경 제거   space 저장   q/ESC 종료
"""
from __future__ import annotations

import argparse
import json
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

import photoline
import portrait_ink
from pipeline import Params, Pipeline, make_strokes
from moles import MIN_FACE_PX
from wrinkles import ON, expression
from vectorize import RobotModel, render, stats

MODES = ["brush", "ink", "lineart", "hybrid", "lines", "landmarks", "mask"]     # m 키로 차례로
REC_WAIT, REC_SEC = 3.0, 5.0      # r 키: 준비 시간, 녹화 시간 [s]
MIN_PERIOD = 1 / 6      # 획 다시 뽑는 최소 간격 [s]
CAPTURES = Path(__file__).parent / "captures"


class StrokeWorker(threading.Thread):
    """획 추출을 별도 스레드에서. 화면은 카메라 속도로 돌고, 획은 준비되는 대로 바뀐다."""

    def __init__(self, pipe):
        super().__init__(daemon=True)
        self.pipe = pipe
        self.cv = threading.Condition()
        self.job = None
        self.result = None  # (strokes, shape, ms)
        self.running = True

    def submit(self, mode, out, params):
        with self.cv:
            self.job = (mode, out, params)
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
            mode, out, p = job
            if "scene" in out:                                 # 얼굴 없음: 화면 가운데를 그대로 선화로
                if mode == "brush":
                    s = portrait_ink.scene(portrait_ink.shared(), out["scene"], p.fill)
                else:
                    s = (photoline.ink if mode == "ink" else photoline.lineart)(out["scene"], detail=p.detail)
                used = time.perf_counter() - t
                self.result = ("scene", s, (p.size, p.size), used * 1000)
                continue
            self.pipe.enrich(out)
            s = make_strokes(mode, out["mask"], out["lm"], p.min_len_px, p.outer_min_len_px, out["person"], out["edge"], out)
            used = time.perf_counter() - t
            self.result = (mode, s, out["mask"].shape, used * 1000)
            time.sleep(max(0.0, MIN_PERIOD - used))         # 눈으로 보기엔 충분한 속도까지만 (PC를 로봇과 같이 씀)


def put(img, text, y, color=(40, 40, 40)):
    cv2.putText(img, text, (10, y), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 3, cv2.LINE_AA)
    cv2.putText(img, text, (10, y), cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 1, cv2.LINE_AA)


def save_rec(rec):
    d = CAPTURES / datetime.now().strftime("rec_%Y%m%d_%H%M%S")
    d.mkdir(parents=True, exist_ok=True)
    for i, j in enumerate(rec):
        (d / f"{i:03d}.jpg").write_bytes(j.tobytes())
    print(f"녹화 저장 {len(rec)}장: {d}", flush=True)
    return d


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
    ap.add_argument("--cam", type=int, default=1 if sys.platform == "win32" else 0)
    ap.add_argument("--paper-mm", type=float, default=96.0, help="그림 한 변 길이(mm) — 시간 추정용")
    ap.add_argument("--width", type=int, default=1280)
    ap.add_argument("--mode", choices=MODES, default="brush")
    args = ap.parse_args()
    try:
        portrait_ink.shared()
    except (RuntimeError, FileNotFoundError) as e:
        print(e, flush=True)
        MODES.remove("brush")
        args.mode = "ink" if args.mode == "brush" else args.mode

    # Windows는 DirectShow, 리눅스는 V4L2 (Ubuntu OpenCV 기본 GStreamer로는 웹캠이 안 열림, 12/15 확인)
    cap = cv2.VideoCapture(args.cam, cv2.CAP_DSHOW if sys.platform == "win32" else cv2.CAP_V4L2)
    # MJPG로 받아야 720p가 나옴: 기본(YUYV)이면 이 PC 웹캠은 640×480만 줌 (12/15 확인)
    cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, args.width)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, args.width * 9 // 16)
    if not cap.isOpened():
        raise SystemExit(f"카메라 {args.cam}을 열 수 없습니다")

    params = Params()
    pipe = Pipeline(video=True, params=params)
    robot = RobotModel(mm_per_px=args.paper_mm / params.size)
    worker = StrokeWorker(pipe)
    worker.start()
    mode = args.mode
    frozen_until, frozen = 0.0, None
    fps, t_prev = 0.0, time.perf_counter()
    win = "HANSEOKBOT portrait (q: quit)"
    cv2.namedWindow(win, cv2.WINDOW_NORMAL)

    rec, rec_at, rec_msg = [], None, ("", 0.0)
    drawn = None, None
    clicked = []                                               # 한글 입력 상태면 r 키가 안 먹으므로 화면 클릭으로도 녹화 시작
    cv2.setMouseCallback(win, lambda ev, *_: clicked.append(1) if ev == cv2.EVENT_LBUTTONDOWN else None)
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        frame = cv2.flip(frame, 1)  # 거울처럼
        t_rec = time.time() - rec_at if rec_at else None       # 녹화: 원본 프레임만 메모리에 모았다가 끝나면 저장
        if t_rec is not None and t_rec >= 0:
            if t_rec <= REC_SEC:
                rec.append(cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 95])[1])
            else:
                d = save_rec(rec)
                rec, rec_at, rec_msg = [], None, (f"saved {d.name}", time.time() + 4)
        out = pipe.process(frame, int(time.monotonic() * 1000), full=False)
        S = params.size
        disp_scale = 720 / S

        if out is None and mode in ("brush", "ink", "lineart"):
            side = min(frame.shape[:2])
            y0, x0 = (frame.shape[0] - side) // 2, (frame.shape[1] - side) // 2
            scene = frame[y0:y0 + side, x0:x0 + side].copy()
            out = {"crop": cv2.resize(scene, (S, S), interpolation=cv2.INTER_AREA), "scene": scene, "mask": np.zeros((S, S), np.uint8)}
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
                worker.submit(mode, out, params)
                res = worker.result
                if res and res[0] == ("scene" if "scene" in out else mode):
                    _, strokes, shape, ms = res
                    if drawn[0] is not strokes:                # 획이 바뀔 때만 다시 그림
                        drawn = strokes, (portrait_ink.preview(strokes, 720) if res[0] == "brush" or (res[0] == "scene" and mode == "brush")
                                          else render(strokes, shape, disp_scale, paper=True))
                    right = drawn[1].copy()
                    st = stats(strokes, robot)
                else:
                    right, st, ms, strokes = np.full((720, 720, 3), 255, np.uint8), None, 0, []
            if time.time() < frozen_until and frozen is not None:
                right = frozen
            put(left, f"mode {mode}  fps {fps:4.1f}  stroke {ms:4.0f} ms", 20)
            if st:
                put(left, f"strokes {st['strokes']}  short<5mm {st['short_lt5mm']}  "
                           f"est {st['est_time_s'] / 60:.1f} min (est.)", 40)
            put(left, f"hair {params.fill} detail {params.detail} [ ]  ink {params.ink:.2f} (thresh {params.thresh:.2f})  sigma {params.sigma:.2f}  bg-removal {params.remove_bg}  eye {params.eye_size} [1-5]", 60)
            if out is not None and out.get("shapes"):
                ex = expression(out["shapes"])         # 이 값이 wrinkles.ON을 넘고 주름이 보이면 주름 선을 그림
                put(left, "  ".join(f"{k} {v:.2f}{'*' if v >= ON[k] else ''}" for k, v in ex.items())
                    + f"  face {out['face_px']:.0f}px (mole/wrinkle >= {MIN_FACE_PX})", 80)

        h = 720
        msg = None
        if t_rec is not None and rec_at:
            msg = f"{-t_rec:.0f}" if t_rec < -0.5 else ("GO" if t_rec < 0.5 else f"REC {max(0, REC_SEC - t_rec):.0f}")
        elif time.time() < rec_msg[1]:
            msg = rec_msg[0]
        if msg:
            cv2.putText(left, msg, (30, 110), cv2.FONT_HERSHEY_SIMPLEX, 1.2 if "saved" in msg else 3.0, (0, 0, 230), 5, cv2.LINE_AA)
        view = np.hstack([cv2.resize(left, (int(left.shape[1] * h / left.shape[0]), h)), right])
        cv2.imshow(win, view)

        now = time.perf_counter()
        fps = 0.9 * fps + 0.1 / max(now - t_prev, 1e-3)
        t_prev = now

        k = cv2.waitKey(1) & 0xFF
        if k in (ord("q"), 27):
            break
        if (k == ord("r") or clicked) and rec_at is None:
            rec, rec_at = [], time.time() + REC_WAIT
            print("녹화 준비", flush=True)
        clicked.clear()
        if ord("1") <= k <= ord("5"):
            params.eye_size = k - ord("0")
        elif k == ord("m"):
            mode = MODES[(MODES.index(mode) + 1) % len(MODES)]
        elif k in (ord("["), ord("]")) and mode == "brush":
            params.fill = int(np.clip(params.fill + (1 if k == ord("]") else -1), 1, 3))
        elif k in (ord("["), ord("]")) and mode in ("ink", "lineart"):
            params.detail = int(np.clip(params.detail + (1 if k == ord("]") else -1), 1, 3))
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
            hi = portrait_ink.preview(strokes, 1536) if mode == "brush" else render(strokes, shape, 4.0, paper=True)  # 저장용 고해상도
            d = save(strokes, frame, out["crop"], hi, stats(strokes, robot), params, robot)
            frozen, frozen_until = right.copy(), time.time() + 2.0
            put(frozen, f"saved: {d.name}", 80, (0, 120, 0))
            print("saved", d)

    if rec:
        save_rec(rec)                                          # 녹화 중에 닫아도 찍은 데까지는 남김
    worker.running = False
    cap.release()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
