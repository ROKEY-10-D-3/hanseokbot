"""
portrait.py — 사진 한 장 → 붓펜 초상화 획 + 이름 배치 (붓 초상화 메뉴)

하는 일
  사진(웹캠 촬영 또는 휴대폰 업로드 JPEG/PNG 바이트) → portrait/claude의 로봇용 '혼합' 선화
  (Pipeline(video=False) + make_strokes('hybrid'): 눈·눈썹·입·턱은 랜드마크, 머리·어깨는 XDoG 선화)
  → A5 종이 mm 좌표 획 + 오른쪽 아래 이름 칸 배치 → '초상화 작업(job)' dict.
  화면 미리보기와 로봇(ros2_ws/tools/draw_portrait.py)이 같은 job을 쓴다 = 미리보기에 보인 획을 그대로 그림.

원본 사진은 저장하지 않는다 (얼굴 사진 = 개인정보). 변환이 끝나면 메모리에서 버린다.

준비 (처음 한 번)
  pip install opencv-contrib-python mediapipe          (ximgproc 세선화 때문에 contrib)
  portrait/claude/models/ 에 MediaPipe face_landmarker.task, selfie_segmenter.tflite (portrait/claude/README.md)
  없으면 available()이 이유를 돌려주고 화면은 '초상화 준비 안 됨'으로 막는다.

job 형식 (좌표: 종이 왼쪽 위 원점, x 오른쪽·y 아래 [mm], paper_layout.py·paper.js와 같은 방향)
  {
    "version": 1,
    "paper": {"w": 210, "h": 148, "margin": 20},
    "portrait": {"box": [x, y, side], "strokes": [[[x, y, w_mm], ...], ...]},   # 그리는 순서
    "name": {"text": "홍길동", "dir": "vertical", "cells": [{"ch": "홍", "x": .., "y": .., "size": ..}, ...]},
    "total": 획 수 + 이름 글자 수,       # 진행률(/write_progress)의 끝 값
    "stats": {"strokes": n, "draw_mm": .., "travel_mm": .., "est_time_s": ..}
  }
"""
from __future__ import annotations

import math
import re
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PORTRAIT_DIR = ROOT / "portrait" / "claude"

# ───────── 종이 배치 (A5 가로, 여백 20 mm = robot.yaml paper) ─────────
PAPER_W, PAPER_H, MARGIN = 210.0, 148.0, 20.0
INK_BOTTOM = 1.02            # 글자 먹이 칸 아래로 내려오는 정도 (write_text.py INK_BOTTOM)
PORTRAIT_SIDE = PAPER_H - 2 * MARGIN          # 108 mm: 쓰기 영역 세로 전체 (정사각 크롭)
NAME_GAP = 5.0               # 초상화 칸과 이름 사이 최소 간격 [mm]
NAME_CELL = 15.0             # 이름 글자 칸 기본 [mm] (글씨 25 mm보다 작게: 낙관처럼)
NAME_CELL_MIN = 12.0         # 글이 길면 이 크기까지 줄인다 (붓 굵기 0.5~2 mm에서 획이 뭉개지지 않는 선, 실기 확인 필요)
NAME_PITCH = 1.05            # 세로쓰기 글자 간격 = 칸 × 이 값 (위아래 글자 먹이 닿지 않게)
NAME_MAX = 8                 # 이름·짧은 글 최대 글자 수 (공백 제외). 세로 108 mm에 12.9 mm 칸으로 8자가 들어감
# 이름 방향 (2026-12-15): 'vertical' = 오른쪽 끝에 위→아래 세로쓰기(서예 낙관처럼), 아래쪽 맞춤 (기본)
#                         'horizontal' = 오른쪽 아래 가로 한 줄
NAME_DIR = "vertical"
# 선 굵기: 선화 px 굵기(1~4 px, 384 px 크롭) × 이 값 = 붓 굵기 mm.
# 붓펜 측정표(brush_lut 2026-12-13_v20) 범위 0.52~2.0 mm에 맞춤: 1 px → 0.5 mm, 4 px → 2.0 mm
WIDTH_MM_PER_PX = 0.5
MIN_STROKE_MM = 3.0          # 이보다 짧은 획은 버림 (붓 점만 찍힘)
MAX_SIDE_PX = 1280           # 입력 사진 긴 변 (휴대폰 원본 12 MP → 줄여서 빠르게)
HANGUL_NAME_RE = re.compile(r"[가-힣 ]+")   # 이름: 완성형 한글과 띄어쓰기만 (server.py HANGUL_RE와 같은 규칙)


class PortraitError(Exception):
    """관람객에게 보여 줄 수 있는 변환 실패 (얼굴 없음 등). 메시지는 한글 · 영어."""


_lock = threading.Lock()     # MediaPipe 그래프는 스레드 안전이 아님 → 한 번에 한 장
_mods = None
_err = None


def _load():
    """portrait/claude 모듈을 불러온다 (처음 한 번). 실패하면 이유를 기억."""
    global _mods, _err
    if _mods is not None or _err is not None:
        return _mods
    try:
        missing = [m for m in ("face_landmarker.task", "selfie_segmenter.tflite")
                   if not (PORTRAIT_DIR / "models" / m).exists()]
        if missing:
            raise RuntimeError(f"모델 파일 없음: portrait/claude/models/{', '.join(missing)} (portrait/claude/README.md)")
        sys.path.insert(0, str(PORTRAIT_DIR))
        import cv2
        import numpy as np
        if not hasattr(cv2, "ximgproc"):
            raise RuntimeError("opencv-contrib-python이 필요함 (cv2.ximgproc 세선화)")
        from pipeline import Params, Pipeline, make_strokes
        from vectorize import RobotModel, stats
        _mods = dict(cv2=cv2, np=np, Params=Params, Pipeline=Pipeline, make_strokes=make_strokes,
                     RobotModel=RobotModel, stats=stats)
    except Exception as e:                       # ImportError, 모델 없음 등
        _err = f"{type(e).__name__}: {e}"
    return _mods


def available() -> tuple[bool, str]:
    """(쓸 수 있음, 이유). 서버 시작 때 한 번 확인하고 화면에 알려 준다."""
    _load()
    return (_mods is not None, _err or "")


def layout(name: str, direction: str | None = None) -> dict:
    """이름 칸과 초상화 칸(정사각) 배치. 이름은 쓰기 영역 오른쪽 아래 끝에 맞추고, 초상화는 남은 왼쪽 영역 가운데.
    → {"dir", "box": [x, y, side], "cells": [{ch, x, y, size}]}  (종이 왼쪽 위 원점 mm, 칸 = 글자 왼쪽 위)
    세로: 칸 15 mm × 글자 수가 쓰기 영역 세로(108 mm)를 넘으면 칸을 줄임. 초상화 칸 = 108 mm, 이름 열 왼쪽에 5 mm 띄우고 가운데.
    가로: 이름 한 줄(오른쪽 아래). 초상화는 왼쪽 여백에 붙이고, 이름 줄 폭이 남은 폭을 넘으면 칸을 줄임."""
    direction = direction or NAME_DIR
    chars = [c for c in name if not c.isspace()]
    if len(chars) > NAME_MAX:
        raise PortraitError(f"{NAME_MAX}글자까지 쓸 수 있어요 · Up to {NAME_MAX} letters")
    right, bottom = PAPER_W - MARGIN, PAPER_H - MARGIN
    area_w, area_h = PAPER_W - 2 * MARGIN, PAPER_H - 2 * MARGIN
    side = PORTRAIT_SIDE
    cells = []
    if direction == "vertical":
        text = " ".join(name.split())
        # 글자 = 한 칸, 띄어쓰기 = 반 칸 (가로 가운데 정렬 글씨와 같은 비율). 마지막 글자 먹 아래끝 = 쓰기 영역 아래
        adv = [0.5 if c == " " else 1.0 for c in text]
        units = sum(adv[:-1]) * NAME_PITCH + INK_BOTTOM if text else INK_BOTTOM
        size = math.floor(min(NAME_CELL, area_h / units) * 100) / 100   # 0.01 mm 내림: 반올림으로 영역을 넘지 않게
        if chars and size < NAME_CELL_MIN:
            raise PortraitError("글이 너무 길어요 · Text is too long")
        x = right - size
        y = bottom - units * size
        for c, a in zip(text, adv):
            if c != " ":
                cells.append({"ch": c, "x": round(x, 2), "y": round(y, 2), "size": round(size, 2)})
            y += a * NAME_PITCH * size
        free = (x - NAME_GAP if chars else right) - MARGIN             # 초상화가 쓸 수 있는 폭
        x0 = MARGIN + max(0.0, (free - side) / 2)
    elif direction == "horizontal":
        x0 = MARGIN
        room = right - (x0 + side + NAME_GAP)
        size = min(NAME_CELL, room / max(1, len(chars)))
        if chars and size < NAME_CELL_MIN:
            raise PortraitError("가로로 쓰기엔 글이 너무 길어요 · Text is too long")
        y = bottom - INK_BOTTOM * size
        x1 = right - size * len(chars)
        cells = [{"ch": c, "x": round(x1 + i * size, 2), "y": round(y, 2), "size": round(size, 2)} for i, c in enumerate(chars)]
    else:
        raise ValueError(f"이름 방향은 vertical / horizontal: {direction}")
    return {"dir": direction, "box": [round(x0, 2), MARGIN, side], "cells": cells}


def name_cells(name: str, direction: str | None = None) -> list[dict]:
    return layout(name, direction)["cells"]


def convert(data: bytes, name: str, direction: str | None = None) -> dict:
    """사진 바이트 → job dict. 얼굴이 없거나 사진을 못 읽으면 PortraitError."""
    m = _load()
    if m is None:
        raise RuntimeError(f"초상화 변환을 쓸 수 없음: {_err}")
    cv2, np = m["cv2"], m["np"]
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)   # EXIF 회전 반영 (OpenCV 기본)
    if img is None:
        raise PortraitError("사진을 읽지 못했어요 · Could not read the photo")
    h, w = img.shape[:2]
    if max(h, w) > MAX_SIDE_PX:
        s = MAX_SIDE_PX / max(h, w)
        img = cv2.resize(img, (round(w * s), round(h * s)), interpolation=cv2.INTER_AREA)
    lay = layout(name, direction)
    cells = lay["cells"]
    params = m["Params"]()
    with _lock:
        pipe = m["Pipeline"](video=False, params=params)
        r = pipe.process(img)
    if r is None:
        raise PortraitError("얼굴을 찾지 못했어요. 정면을 보고 다시 찍어 주세요 · No face found, please try again")
    strokes = m["make_strokes"]("hybrid", r["mask"], r["lm"], params.min_len_px, params.outer_min_len_px, r["person"])
    mm_px = PORTRAIT_SIDE / params.size
    x0, y0 = lay["box"][0], lay["box"][1]
    out = []
    for st in strokes:
        if st.length() * mm_px < MIN_STROKE_MM:
            continue
        wd = st.width if st.width is not None else np.full(len(st.pts), 1.5)
        out.append([[round(x0 + float(x) * mm_px, 2), round(y0 + float(y) * mm_px, 2),
                     round(float(np.clip(wk * WIDTH_MM_PER_PX, 0.5, 2.0)), 2)]
                    for (x, y), wk in zip(st.pts, wd)])
    if not out:
        raise PortraitError("선을 찾지 못했어요. 밝은 곳에서 다시 찍어 주세요 · No lines found, please retry")
    kept = [st for st in strokes if st.length() * mm_px >= MIN_STROKE_MM]
    s = m["stats"](kept, m["RobotModel"](mm_per_px=mm_px))
    return {
        "version": 1,
        "paper": {"w": PAPER_W, "h": PAPER_H, "margin": MARGIN},
        "portrait": {"box": [x0, y0, PORTRAIT_SIDE], "strokes": out},
        "name": {"text": " ".join(name.split()), "dir": lay["dir"], "cells": cells},
        "total": len(out) + len(cells),
        "stats": {**s, "strokes": len(out)},
    }
