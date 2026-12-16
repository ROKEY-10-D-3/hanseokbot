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

# ───────── 종이 배치 (A5 가로, 여백 = robot.yaml paper → static/layout.json, 2026-12-15부터 25 mm) ─────────
def _paper_from_layout():
    """static/layout.json(ros2_ws/tools/export_layout.py가 robot.yaml로 만듦)의 종이·여백. 없으면 A5·25 mm."""
    try:
        import json
        d = json.loads((Path(__file__).resolve().parent / "static" / "layout.json").read_text(encoding="utf-8"))
        (w, h), m = d["paper_mm"], d["margin_mm"]
        return float(w), float(h), float(m)
    except (OSError, ValueError, KeyError):
        return 210.0, 148.0, 25.0


PAPER_W, PAPER_H, MARGIN = _paper_from_layout()
INK_BOTTOM = 1.02            # 글자 먹이 칸 아래로 내려오는 정도 (write_text.py INK_BOTTOM)
PORTRAIT_SIDE = PAPER_H - 2 * MARGIN          # 98 mm (여백 25): 쓰기 영역 세로 전체 (정사각 크롭) = layout()의 box
NAME_GAP = 5.0               # 초상화 칸과 이름 사이 최소 간격 [mm]
NAME_CELL = 20.0             # 글 칸 [mm] (2026-12-15 사용자 결정: 15 mm는 붓펜 2.14 mm 굵기에 비해 작음 → 20 mm 절충, 실기 확인 필요)
NAME_PITCH = 1.05            # 줄 안 글자 간격 = 칸 × 이 값 (먹이 닿지 않게)
NAME_LINE = 1.15             # 줄(세로쓰기면 열) 간격 = 칸 × 이 값 (글씨 write_text line_ratio와 같음)
NAME_SPACE = 0.5             # 줄 안 띄어쓰기 = 반 칸
NAME_MAX_LINES = 2           # 최대 줄(열) 수 (세로 2열이면 초상화 남은 폭 112 mm ≥ 98 mm, 3열은 89 mm라 안 됨)
NAME_MAX = 8                 # 최대 글자 수 (공백 제외) = 세로 98 mm에 20 mm 칸 4자 × 2열
# 이름 방향 (2026-12-15): 'vertical' = 오른쪽 끝에 위→아래 세로쓰기(서예 낙관처럼), 넘치면 왼쪽으로 다음 열, 아래쪽 맞춤 (기본)
#                         'horizontal' = 오른쪽 아래 가로쓰기, 넘치면 다음 줄, 오른쪽·아래쪽 맞춤
NAME_DIR = "vertical"
# 선 굵기: 선화 px 굵기(1~4 px, 384 px 크롭) × 이 값 = 붓 굵기 mm.
# 붓펜 측정표(brush_lut 2026-12-13_v20) 범위 0.52~2.0 mm에 맞춤: 1 px → 0.5 mm, 4 px → 2.0 mm
WIDTH_MM_PER_PX = 0.5
MAX_W_MM = 2.0               # 가장 굵은 선 [mm]
INK_PAD = MAX_W_MM / 2       # 초상화 칸 안쪽 여유: 굵은 선의 반폭도 여백에 닿지 않게
MIN_STROKE_MM = 3.0          # 이보다 짧은 획은 버림 (붓 점만 찍힘)
MAX_SIDE_PX = 1280           # 입력 사진 긴 변 (휴대폰 원본 12 MP → 줄여서 빠르게)
HANGUL_NAME_RE = re.compile(r"[가-힣 ]+")   # 이름: 완성형 한글과 띄어쓰기만 (server.py HANGUL_RE와 같은 규칙)


class PortraitError(Exception):
    """관람객에게 보여 줄 수 있는 변환 실패 (얼굴 없음 등). 메시지는 한글 · 영어."""


_lock = threading.Lock()     # MediaPipe 그래프는 스레드 안전이 아님 → 한 번에 한 장
_mods = None
_pipe = None                 # 켜 둔 변환기: 사진마다 새로 만들면 모델 3개를 닫는 데만 1초 넘게 걸림 (12/15 측정)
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


def _wrap(text: str, per_line: int) -> list[str]:
    """어절(띄어쓰기) 단위로 줄 나누기. 한 줄(per_line칸)보다 긴 어절은 고르게 자름 (7자 → 4+3, paper_layout과 같은 생각).
    줄 길이 = 글자 1칸 + 띄어쓰기 반 칸."""
    pieces = []
    for w in text.split():
        k = -(-len(w) // per_line)                       # 조각 수
        size = -(-len(w) // k)
        pieces += [w[i:i + size] for i in range(0, len(w), size)]
    lines, cur = [], ""
    width = lambda s: sum(NAME_SPACE if c == " " else 1.0 for c in s)
    for p in pieces:
        cand = f"{cur} {p}" if cur else p
        if cur and width(cand) > per_line + 1e-9:
            lines.append(cur)
            cur = p
        else:
            cur = cand
    if cur:
        lines.append(cur)
    return lines


def layout(name: str, direction: str | None = None) -> dict:
    """글 칸과 초상화 칸(정사각) 배치 → {"dir", "lines", "box": [x, y, side], "cells": [{ch, x, y, size}]}
    (종이 왼쪽 위 원점 mm, 칸 = 글자 왼쪽 위). 글 칸은 NAME_CELL(20 mm) 고정, 넘치면 줄(열)을 바꾼다(최대 2줄).
    세로: 첫 열이 쓰기 영역 오른쪽 끝, 다음 열은 왼쪽으로(줄 간격 1.15칸). 열은 위를 맞추고 글 덩어리 아래끝 = 쓰기 영역 아래.
          초상화 칸 = 쓰기 영역 세로(98 mm), 글 덩어리 왼쪽 5 mm까지 남은 폭 가운데.
    가로: 줄마다 오른쪽 맞춤, 덩어리 아래끝 = 쓰기 영역 아래. 초상화는 왼쪽 여백에 붙이고 글 덩어리 위·왼쪽과 겹치면 거절."""
    direction = direction or NAME_DIR
    text = " ".join(name.split())
    n_chars = len(text.replace(" ", ""))
    if n_chars > NAME_MAX:
        raise PortraitError(f"{NAME_MAX}글자까지 쓸 수 있어요 · Up to {NAME_MAX} letters")
    right, bottom = PAPER_W - MARGIN, PAPER_H - MARGIN
    area_w, area_h = PAPER_W - 2 * MARGIN, PAPER_H - 2 * MARGIN
    side = area_h
    size, pitch, line = NAME_CELL, NAME_CELL * NAME_PITCH, NAME_CELL * NAME_LINE
    adv = lambda c: (NAME_SPACE if c == " " else 1.0) * pitch
    if direction == "vertical":
        per = int((area_h - INK_BOTTOM * size) // pitch) + 1            # 한 열 글자 수 (98 mm, 20 mm 칸 → 4)
    elif direction == "horizontal":
        per = int(area_w // size)
    else:
        raise ValueError(f"글 방향은 vertical / horizontal: {direction}")
    lines = _wrap(text, per) if text else []
    if len(lines) > NAME_MAX_LINES:
        raise PortraitError(f"글이 너무 길어요 ({NAME_MAX_LINES}줄까지) · Text is too long")
    cells = []
    if direction == "vertical":
        h = max((sum(adv(c) for c in ln[:-1]) + INK_BOTTOM * size for ln in lines), default=0.0)
        top = bottom - h
        for i, ln in enumerate(lines):
            x, y = right - size - i * line, top
            for c in ln:
                if c != " ":
                    cells.append({"ch": c, "x": round(x, 2), "y": round(y, 2), "size": size})
                y += adv(c)
        left = (right - size - (len(lines) - 1) * line) if lines else right + NAME_GAP
        free = left - NAME_GAP - MARGIN
        if free < side - 1e-6:
            raise PortraitError("글이 너무 길어요 · Text is too long")
        x0 = MARGIN + (free - side) / 2
    else:
        x0 = MARGIN
        y_top = bottom - INK_BOTTOM * size - (len(lines) - 1) * line
        for i, ln in enumerate(lines):
            w = sum(adv(c) for c in ln[:-1]) + size
            x, y = right - w, y_top + i * line
            if x < x0 + side + NAME_GAP - 1e-6:
                raise PortraitError("가로로 쓰기엔 글이 너무 길어요 · Text is too long")
            for c in ln:
                if c != " ":
                    cells.append({"ch": c, "x": round(x, 2), "y": round(y, 2), "size": size})
                x += adv(c)
    return {"dir": direction, "lines": lines, "box": [round(x0, 2), MARGIN, side], "cells": cells}


def name_cells(name: str, direction: str | None = None) -> list[dict]:
    return layout(name, direction)["cells"]


_writer = None
_wlock = threading.Lock()     # 로봇 계획기(Writer) 한 번에 하나


def _robot_writer():
    """로봇 노드와 같은 robot_io.Writer (옵션이 바뀌면 따라감, 글자 데이터는 한 번만 읽음)."""
    global _writer
    tools = Path(__file__).resolve().parent.parent / "ros2_ws" / "tools"
    if str(tools) not in sys.path:
        sys.path.insert(0, str(tools))
    import robot_io as RIO
    cfg, ws = RIO.load_setup()
    _writer = RIO.Writer(cfg, ws, glyphs=_writer.glyphs if _writer is not None else None,
                         opts=RIO.load_opts(lambda m: None))
    return _writer


def robot_preview(job: dict):
    """로봇 노드와 같은 계획(robot_io.Writer.portrait_preview: 붓펜 측정표·시작 경사·이름 획·세로획 끝처리)으로
    종이에 남을 먹. 화면 미리보기가 실제로 그려지는 것과 같게 (12/15). 못 만들면 None (화면은 예전처럼 job 획으로 그림)."""
    try:
        with _wlock:
            return _robot_writer().portrait_preview(job)
    except Exception as e:                       # noqa: BLE001 - 미리보기는 없어도 됨
        print(f"[portrait] 실제 먹 미리보기 못 만듦 (job 획으로 그림): {type(e).__name__}: {e}")
        return None


def text_preview(text: str):
    """글씨 작성 중 화면용: (로봇이 쓸 글자별·획별 먹, 획 시간 어림값)
    (robot_io.Writer.text_preview·stroke_timing). 못 만들면 (None, None) (화면은 글꼴로)."""
    try:
        with _wlock:
            w = _robot_writer()
            return w.text_preview(text), w.stroke_timing()
    except Exception as e:                       # noqa: BLE001
        print(f"[text] 획 미리보기 못 만듦 (글꼴로 그림): {type(e).__name__}: {e}")
        return None, None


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
        global _pipe
        if _pipe is None:
            _pipe = m["Pipeline"](video=False, params=params)
        _pipe.p = params
        try:
            r = _pipe.process(img)
        except Exception:
            _pipe = None                         # 고장 난 채로 다음 손님에게 쓰지 않게 새로 만듦
            raise
        finally:
            if _pipe is not None:
                _pipe.forget()                   # 얼굴 정보는 변환기에 남기지 않음 (개인정보)
    if r is None:
        raise PortraitError("얼굴을 찾지 못했어요. 정면을 보고 다시 찍어 주세요 · No face found, please try again")
    strokes = m["make_strokes"]("hybrid", r["mask"], r["lm"], params.min_len_px, params.outer_min_len_px, r["person"],
                                r.get("edge"), r)
    mm_px = (PORTRAIT_SIDE - 2 * INK_PAD) / params.size
    x0, y0 = lay["box"][0], lay["box"][1]
    ox, oy = x0 + INK_PAD, y0 + INK_PAD
    out = []
    kept = [st for st in strokes if st.source == "img:mole" or st.length() * mm_px >= MIN_STROKE_MM]   # 점은 길이 0 = 눌렀다 들기
    for st in kept:
        wd = st.width if st.width is not None else np.full(len(st.pts), 1.5)
        out.append([[round(ox + float(x) * mm_px, 2), round(oy + float(y) * mm_px, 2),
                     round(float(np.clip(wk * WIDTH_MM_PER_PX, 0.5, MAX_W_MM)), 2)]
                    for (x, y), wk in zip(st.pts, wd)])
    if not out:
        raise PortraitError("선을 찾지 못했어요. 밝은 곳에서 다시 찍어 주세요 · No lines found, please retry")
    s = m["stats"](kept, m["RobotModel"](mm_per_px=mm_px))
    job = {
        "version": 1,
        "paper": {"w": PAPER_W, "h": PAPER_H, "margin": MARGIN},
        "portrait": {"box": [x0, y0, PORTRAIT_SIDE], "strokes": out},
        "name": {"text": " ".join(name.split()), "dir": lay["dir"], "cells": cells},
        "total": len(out) + len(cells),
        "stats": {**s, "strokes": len(out)},
    }
    pv = robot_preview(job)
    if pv is not None and len(pv) == job["total"]:   # 묶음 = 진행률 순서 (초상화 획 → 이름 글자)
        job["preview"] = pv
    return job
