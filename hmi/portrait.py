"""
portrait.py — 사진 한 장 → 붓펜 초상화 획 + 이름 배치 (붓 초상화 메뉴)

하는 일
  사진(웹캠 촬영 또는 휴대폰 업로드 JPEG/PNG 바이트) → portrait/의 선화
  기본 'ink' = xdog_v22_10.py (12/17 사용자: v22.9 + 눈동자는 사진에 보이는 영역만큼, 안광은 사진의 실제 밝은 점만)
  이전 'v22.9' = xdog_v22_9.py (v22.8 + 눈만 큰 사진에서 다시 계산·0.7 mm·안광)
  이전 'v22.8' = xdog_default.py (v22 + 앞머리·이마선·턱선·머릿결 정리)
  이전 'v22' = xdog_portrait.py (12/16: 얼굴 선은 모두 사진에서 딴 먹 모양 그대로)
  되돌리기: HANSEOK_PORTRAIT=v22.9 (또는 v22.8, v22) 로 서버를 켠다. (12/16 이전 hybrid는 12/18 지움)
  → A5 종이 mm 좌표 획 + 오른쪽 아래 이름 칸 배치 → '초상화 작업(job)' dict.
  화면 미리보기와 로봇(ros2_ws/tools/draw_portrait.py)이 같은 job을 쓴다 = 미리보기에 보인 획을 그대로 그림.

원본 사진은 저장하지 않는다 (얼굴 사진 = 개인정보). 변환이 끝나면 메모리에서 버린다.

준비 (처음 한 번)
  pip install opencv-contrib-python mediapipe          (+ apt python3-scipy, ximgproc 세선화 때문에 contrib)
  portrait/models/ 에 MediaPipe face_landmarker.task, selfie_multiclass_256x256.tflite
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

import hashlib
import os
import re
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PORTRAIT_DIR = ROOT / "portrait"
STYLE = os.environ.get("HANSEOK_PORTRAIT", "ink")     # 선화 방식: ink (기본 v22.10) / v22.9 / v22.8 / v22 (12/17 이전)
MODELS = {"ink": ("face_landmarker.task", "selfie_multiclass_256x256.tflite"),
          "v22.9": ("face_landmarker.task", "selfie_multiclass_256x256.tflite"),
          "v22.8": ("face_landmarker.task", "selfie_multiclass_256x256.tflite"),
          "v22": ("face_landmarker.task", "selfie_multiclass_256x256.tflite")}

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
# 이름 방향 (2026-12-15): 'vertical' = 오른쪽 끝에 위→아래 세로쓰기(서예 낙관처럼), 넘치면 왼쪽으로 다음 열(전통 세로쓰기: 오른쪽 열부터 읽음, 12/17 사용자 확인), 아래쪽 맞춤 (기본)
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


THIN_MM = .3                 # 「붓보다 가는 선도 그리기」를 켰을 때 남기는 가장 가는 폭 [mm]. 더 낮추면 2 mm 안 되는 토막만 늘어남 (12/17 사진 3장)


def _draw_opts() -> tuple[float, float, float | None, bool]:
    """그림 전용 옵션 (가장 가는 획 mm, 그림 획 속도 mm/s, 한 장 목표 시간 s, 붓보다 가는 선도 그릴지): ros2_ws/config/options.json portrait_min_mm·portrait_speed·portrait_limit_s·portrait_thin (관리자 앱에서 고침)."""
    tools = str(ROOT / "ros2_ws" / "tools")
    if tools not in sys.path:
        sys.path.insert(0, tools)
    import options_lib
    o = options_lib.load_options()
    thin = o["portrait_thin"]
    return THIN_MM if thin else o["portrait_min_mm"], o["portrait_speed"] or o["speed"], o["portrait_limit_s"], thin


def _set_outline(ink):
    """맨 바깥선을 한 번에 두껍게 그릴지(options.json portrait_outline)를 변환기에 알려 준다. 미리보기·변환이 같은 값을 씀."""
    _draw_opts()                                                 # options_lib 경로
    import options_lib
    getattr(ink, "X", ink).ONE_OUTLINE = options_lib.load_options(warn=lambda m: None)["portrait_outline"]


class PortraitError(Exception):
    """관람객에게 보여 줄 수 있는 변환 실패 (얼굴 없음 등). 메시지는 한글 · 영어."""


class Busy(Exception):
    """변환기가 다른 사진을 바꾸는 중 (미리보기는 다음 장에)."""


_lock = threading.Lock()     # MediaPipe 그래프는 스레드 안전이 아님 → 한 번에 한 장
_mods = None
_err = None


def _load():
    """portrait/ 모듈을 불러온다 (처음 한 번). 실패하면 이유를 기억."""
    global _mods, _err
    if _mods is not None or _err is not None:
        return _mods
    try:
        if STYLE not in MODELS:
            raise RuntimeError(f"HANSEOK_PORTRAIT는 ink / v22.9 / v22.8 / v22: {STYLE}")
        missing = [m for m in MODELS[STYLE]
                   if not (PORTRAIT_DIR / "models" / m).exists()]
        if missing:
            raise RuntimeError(f"모델 파일 없음: portrait/models/{', '.join(missing)} (portrait/README.md)")
        sys.path.insert(0, str(PORTRAIT_DIR))
        import cv2
        import numpy as np
        if not hasattr(cv2, "ximgproc"):
            raise RuntimeError("opencv-contrib-python이 필요함 (cv2.ximgproc 세선화)")
        from vectorize import RobotModel, Stroke, stats
        _mods = dict(cv2=cv2, np=np, RobotModel=RobotModel, Stroke=Stroke, stats=stats)
        if STYLE == "ink":
            import xdog_v22_10
            _mods["ink"] = xdog_v22_10
        elif STYLE == "v22.9":
            import xdog_v22_9
            _mods["ink"] = xdog_v22_9
        elif STYLE == "v22.8":
            import xdog_default
            _mods["ink"] = xdog_default
        else:                                    # v22
            import xdog_portrait
            _mods["ink"] = xdog_portrait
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
    """글 칸과 초상화 칸(정사각) 배치 → {"dir", "lines", "box": [x, y, side], "pad": 칸 안쪽 여유, "paper": [가로, 세로], "cells": [{ch, x, y, size}]}
    (종이 왼쪽 위 원점 mm, 칸 = 글자 왼쪽 위). 글 칸은 NAME_CELL(20 mm) 고정, 넘치면 줄(열)을 바꾼다(최대 2줄).
    세로: 첫 열이 쓰기 영역 오른쪽 끝, 다음 열은 왼쪽으로(줄 간격 1.15칸). 열은 위를 맞추고 글 덩어리 아래끝 = 쓰기 영역 아래.
          초상화 칸 = 쓰기 영역 세로(98 mm), 종이 가운데(글과 5 mm 안에서 겹치면 글 왼쪽에 붙임).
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
        x0 = min((PAPER_W - side) / 2, MARGIN + free - side)       # 종이 가운데 (12/17 사용자). 글이 2열이라 겹치면 글 왼쪽에 붙임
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
    return {"paper": [PAPER_W, PAPER_H], "pad": INK_PAD, "dir": direction, "lines": lines, "box": [round(x0, 2), MARGIN, side], "cells": cells}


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
    _writer.advance_pad = False                              # 화면용 계산은 연습지 줄을 쓰지 않음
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


def _robot_seconds(job: dict, part: str = "all"):
    """로봇 노드와 같은 계획으로 예상 시간 [s] (time_model, 어림). part="name" = 이름 글자만. 계산 못 하면 None."""
    try:
        with _wlock:
            w = _robot_writer()
            import time_model as TM
            chars = w.plan_portrait(job).chars[len(job["portrait"]["strokes"]) if part == "name" else 0:]
            return TM.portrait_seconds([s for _, g in chars for s in g], w)
    except Exception as e:                       # noqa: BLE001 - 시간 표시는 없어도 됨
        print(f"[portrait] 예상 시간 계산 못 함: {type(e).__name__}: {e}")
        return None


def _draw_limit(limit_s, speed, lay, name):
    """한 장 목표 시간 → (그림에 쓸 시간, 획 하나 들고 옮기는 시간, 긋는 속도): 이름·시작 이동 시간을 먼저 뺀다."""
    bx = lay["box"]
    dots = [[[bx[0] + 10 + 8 * i, bx[1] + y, 1.0] for y in (10, 20)] for i in range(5)]      # 10 mm 획 5개, 옆으로 8 mm: 획 하나 값 재기
    job = {"paper": {"w": PAPER_W, "h": PAPER_H, "margin": MARGIN}, "portrait": {"box": [*bx[:2], PORTRAIT_SIDE], "strokes": dots},
           "name": {"text": " ".join(name.split()), "dir": lay["dir"], "cells": lay["cells"]}, "total": 5 + len(lay["cells"])}
    whole, rest = _robot_seconds(job), _robot_seconds(job, "name")
    if not (whole and rest):
        return None
    return max(20.0, limit_s - rest), max(.3, (whole - rest) / 5 - 10 / speed), speed


# 그리는 범위 (xdog_portrait.REACH) + 캐릭터·그림(얼굴 인식 없음). 화면 단추(static/js/screens/portrait.js)와 같은 이름
FULL_PAGE = ("group", "sheet")
PRECISION = ("detail", "lineart", *FULL_PAGE)
SCOPES = ("face", "shoulder", "collar", "picture", *PRECISION)
NO_LINE = "선을 찾지 못했어요. 검은 선이 또렷한 그림으로 해 주세요 · No lines found, try a picture with clear dark lines"
NO_FACE = "얼굴을 찾지 못했어요. 정면을 보고 다시 찍어 주세요 · No face found, please try again"


_seen = {}                   # 최근 미리보기 몇 장의 계산 결과 {사진 해시: 먹 마스크·머릿결}. 메모리에만, 사진은 안 둠. 찍으면 비움
SEEN_MAX = 4
LIVE_PX = 720                # 미리보기 그림 한 변 [px]


def _key(data: bytes, scope: str = "face") -> str:
    return scope + hashlib.sha256(data).hexdigest()


def _pen_range(min_w):
    """Use the same measured horizontal LUT and portrait depth bounds as draw_portrait.plan."""
    with _wlock:
        w = _robot_writer()
        if not w.lut_rows:
            raise PortraitError("그림용 붓펜 측정표를 확인해 주세요")
        depth = w.ws["pen_zero"].get("max_depth_mm", w.cfg["zero"]["max_depth_mm"])
        lo, hi = w.WT.lut_press(w.lut_rows, w.offset, min(w.LINE_DEPTH, depth), depth, mm_per_unit=1.).range
    if max(lo, min_w) > min(MAX_W_MM, hi):
        raise PortraitError("붓펜 측정표와 최소 굵기를 확인해 주세요")
    return max(lo, min_w), min(MAX_W_MM, hi)


def _ink_strokes(m, img, min_w, shown=False, limit=None, scope="face"):
    """먹 그대로 (v22 계열): → ([Stroke: 칸 안 mm 좌표·mm 굵기], 1.0). 자른 사진이 정사각이 아니면 칸 가운데에."""
    np = m["np"]
    side = PORTRAIT_SIDE - 2 * INK_PAD
    widths = _pen_range(min_w) if scope in PRECISION else (min_w, MAX_W_MM)
    with _lock:
        if scope != "lineart":
            _set_outline(m["ink"])
        try:
            if scope in PRECISION:
                import fidelity
                if scope == "lineart":
                    crop, strokes, mm = fidelity.lineart(img, side, widths)
                elif STYLE == "ink":
                    crop, strokes, mm = fidelity.detail(img, side, widths, m["ink"])
                else:
                    raise PortraitError("인물 정밀은 기본 ink 설정에서 사용할 수 있어요")
                strokes = [(q, np.clip(w, widths[0]/mm, widths[1]/mm), kind) for q, w, kind in strokes]
            else:
                crop, _, strokes, _, mm = m["ink"].convert(img, side, widths, shown, limit=limit, scope=scope)
        except ValueError:
            if scope == "lineart":
                raise PortraitError("밝은 바탕에 검은 선이 또렷한 선화를 올려 주세요. 너무 복잡하면 일부를 확대해 주세요") from None
            raise PortraitError(NO_LINE if scope == "picture" else NO_FACE) from None
    off = (side - np.array(crop.shape[1::-1]) * mm) / 2
    return [m["Stroke"](q * mm + off, w * mm, kind) for q, w, kind in strokes], 1.0


def live(data: bytes, scope: str = "face") -> bytes | None:
    """카메라 미리보기 한 장: JPEG → 먹 그림을 얹은 초상화 칸 전체(정사각) JPEG. 얼굴이 없으면 None, 변환기가 바쁘면 Busy. 저장하지 않는다.
    로봇 획은 찍은 뒤에 만든다: 장마다 획까지 만들면 약 3초라 느림 (12/17 사용자)."""
    m = _load()
    if m is None or "ink" not in m:
        return None
    cv2, np = m["cv2"], m["np"]
    img = _decode(cv2, np, data)
    if img is None:
        return None
    if scope == "group":
        # Camera framing preview only. Detect all faces after capture.
        scale = min(1., LIVE_PX / max(img.shape[:2]))
        return cv2.imencode(".jpg", cv2.resize(img, None, fx=scale, fy=scale))[1].tobytes()
    if scope == "sheet":
        scope = "lineart"
    if not _lock.acquire(blocking=False):                     # 사진 변환이 먼저
        raise Busy
    try:
        if scope != "lineart":
            _set_outline(m["ink"])
        if scope == "lineart":
            import fidelity
            try:
                mask = fidelity.mask_from_art(img, 640)
            except ValueError:
                return None
            out = cv2.cvtColor(255 - mask * 255, cv2.COLOR_GRAY2BGR), True
        else:
            out = m["ink"].live(img, "face" if scope == "detail" else scope)
    finally:
        _lock.release()
    if out is None:
        return None
    pic, _seen[_key(data, scope)] = out             # 이 장면에서 '찍기'를 누르면 다시 계산하지 않음 (12/16)
    for k in list(_seen)[:-SEEN_MAX]:
        _seen.pop(k, None)
    k = LIVE_PX / PORTRAIT_SIDE                                       # 칸 = 정사각, 그림은 긴 변을 여유(INK_PAD) 안에 맞춰 가운데 (_ink_strokes와 같은 배치)
    n = (PORTRAIT_SIDE - 2 * INK_PAD) * k / max(pic.shape[:2])
    pic = cv2.resize(pic, None, fx=n, fy=n, interpolation=cv2.INTER_CUBIC)
    box = np.full((LIVE_PX, LIVE_PX, 3), pic.reshape(-1, 3).max(0), np.uint8)
    y, x = (LIVE_PX - pic.shape[0]) // 2, (LIVE_PX - pic.shape[1]) // 2
    box[y:y + pic.shape[0], x:x + pic.shape[1]] = pic
    return cv2.imencode(".jpg", box, [cv2.IMWRITE_JPEG_QUALITY, 90])[1].tobytes()


def _mm(np, m, kept, mm_px, ox, oy, min_w):
    """획 → job 획 [[x, y, 폭 mm], ...] (ox, oy = 그림이 놓일 자리)"""
    lo = min(min_w, getattr(m.get("ink"), "EYE_MM", min_w))       # 눈 획만 더 가늘게 (v22.9)
    return [[[round(ox + float(x) * mm_px, 2), round(oy + float(y) * mm_px, 2), round(float(np.clip(w, lo, MAX_W_MM)), 2)]
             for (x, y), w in zip(st.pts, st.width)] for st in kept]


def _decode(cv2, np, data):
    """사진 바이트 → BGR. EXIF 회전 반영(OpenCV 기본). 투명한 png·webp는 흰 종이 위에 놓은 것으로 (투명한 곳이 검게 읽혀 테두리가 생기지 않게, 12/17)"""
    buf = np.frombuffer(data, np.uint8)
    img = cv2.imdecode(buf, cv2.IMREAD_COLOR)
    if img is not None and data[:4] in (b"\x89PNG", b"RIFF"):
        a = cv2.imdecode(buf, cv2.IMREAD_UNCHANGED)
        if a is not None and a.ndim == 3 and a.shape[2] == 4 and a.shape[:2] == img.shape[:2]:
            if a.dtype == np.uint16:
                a = a / 257.
            k = a[..., 3:4].astype(np.float32) / 255
            img = np.uint8(a[..., :3] * k + 255 * (1 - k))
    return img


def _full_page(img, scope, mirror):
    import fit_art
    features = []
    count = 0
    with _lock:
        if scope == "group":
            if STYLE != "ink":
                raise PortraitError("여러 인물은 기본 ink 설정에서 사용할 수 있어요")
            import group_photo
            if mirror:
                img = img[:, ::-1].copy()
            try:
                img, _, features, count = group_photo.convert(img)
            except ValueError:
                raise PortraitError(NO_FACE) from None
        with _wlock:
            writer = _robot_writer()
        try:
            job, preview, report = fit_art.plan(img, writer, features)
        except ValueError as e:
            raise PortraitError(f"그림을 배치하지 못했어요. 선과 여백을 확인해 주세요 ({e})") from None
    if list(report["paper_mm"]) != [PAPER_W, PAPER_H] or report["margin_mm"] != MARGIN:
        raise PortraitError("로봇과 화면의 종이 크기·여백 설정을 확인해 주세요")
    limit = _draw_opts()[2]
    if limit and job["stats"]["est_time_s"] > limit:
        raise PortraitError("설정 시간을 넘어요. 영역을 좁혀 다시 시도해 주세요")
    job["preview"] = preview
    job["stats"].update(precision=scope, faces=count, rotation=report["clockwise_deg"],
                        ink_mm=report["ink_mm"])
    return job


def preview_png(job):
    """Render the calibrated paths in viewing orientation without writing a server file."""
    import cv2
    import numpy as np
    from compare_ink import render_canvas
    page = 255 - render_canvas(job["preview"], (round(PAPER_H*12), round(PAPER_W*12)), 12)
    if job["stats"].get("rotation"):
        page = np.rot90(page)
    return cv2.imencode(".png", page)[1].tobytes()


def convert(data: bytes, name: str, direction: str | None = None, shown: bool = False, mirror: bool = False,
            scope: str = "face") -> dict:
    """사진 바이트 → job dict. 얼굴이 없거나 사진을 못 읽으면 PortraitError.
    shown: 카메라 미리보기에 떠 있던 그 사진 → 화면에 보인 선 그대로 획으로. mirror: 거울처럼 좌우를 뒤집음 (웹캠 화면과 같게).
    scope: 그리는 범위 SCOPES (얼굴만 / 어깨까지 / 옷깃까지 / 캐릭터·그림 = 얼굴 인식 없이 어두운 선 그대로)."""
    m = _load()
    if m is None:
        raise RuntimeError(f"초상화 변환을 쓸 수 없음: {_err}")
    cv2, np = m["cv2"], m["np"]
    img = _decode(cv2, np, data)
    if img is None:
        raise PortraitError("사진을 읽지 못했어요 · Could not read the photo")
    if scope in FULL_PAGE:
        if name.strip():
            raise PortraitError("종이 가득 모드는 글을 비우고 사용해 주세요")
        return _full_page(img, scope, mirror)
    h, w = img.shape[:2]
    if scope != "lineart" and max(h, w) > MAX_SIDE_PX:
        s = MAX_SIDE_PX / max(h, w)
        img = cv2.resize(img, (round(w * s), round(h * s)), interpolation=cv2.INTER_AREA)
    lay = layout(name, direction)
    min_w, speed, limit_s, thin = _draw_opts()
    if shown:
        shown = _seen.get(_key(data, scope)) or True                # 없으면(서버 재시작 등) 같은 방식으로 다시 뽑음
        _seen.clear()
    kept, mm_px = _ink_strokes(m, img, min_w, shown, _draw_limit(limit_s, speed, lay, name) if limit_s else None, scope)
    if mirror:
        side = PORTRAIT_SIDE - 2 * INK_PAD
        for st in kept:
            st.pts = np.asarray(st.pts, float) * (-1, 1) + (side / mm_px, 0)
    x0, y0 = lay["box"][0], lay["box"][1]
    ox, oy = x0 + INK_PAD, y0 + INK_PAD
    out = _mm(np, m, kept, mm_px, ox, oy, min_w)
    if not out:
        raise PortraitError("선을 찾지 못했어요. 밝은 곳에서 다시 찍어 주세요 · No lines found, please retry")
    stats = m["stats"](kept, m["RobotModel"](mm_per_px=mm_px, draw_mm_s=speed))
    if scope in PRECISION:
        stats["precision"] = scope
        thin = False
    job = _job(out, lay, name, stats, thin)
    if scope in PRECISION and limit_s and job["stats"]["est_time_s"] > limit_s:
        raise PortraitError("정밀 그림이 설정 시간을 넘어요. 더 단순한 그림이나 다른 모드를 선택해 주세요")
    return job


def _job(strokes: list, lay: dict, name: str, stats: dict, thin: bool = False) -> dict:
    """종이 mm 획 + 글 배치 → job dict (예상 시간·실제 먹 미리보기 포함).
    thin: 붓보다 가는 선은 측정표로 폭이 안 나와 화면에서 사라지므로, 그림 획은 폭을 그대로 보여 준다 (12/17)."""
    job = {
        "version": 1,
        "paper": {"w": PAPER_W, "h": PAPER_H, "margin": MARGIN},
        "portrait": {"box": [*lay["box"][:2], PORTRAIT_SIDE], "strokes": strokes},
        "name": {"text": " ".join(name.split()), "dir": lay["dir"], "cells": lay["cells"]},
        "total": len(strokes) + len(lay["cells"]),
        "stats": {**stats, "strokes": len(strokes)},
    }
    t = _robot_seconds(job)
    if t:
        job["stats"]["est_time_s"] = round(t, 1)             # 노드 경로·설정으로 계산 (이름 포함). 못 하면 위의 거친 어림
    pv = robot_preview(job)
    if pv is not None and len(pv) == job["total"]:   # 묶음 = 진행률 순서 (초상화 획 → 이름 글자)
        if thin:
            from draw_portrait import _smooth
            pv[:len(strokes)] = [[_smooth(st)] for st in strokes]
            job["thin"] = True
        job["preview"] = pv
    elif stats.get("precision"):
        raise PortraitError("예상 먹 폭을 계산하지 못했어요. 종이와 붓펜 설정을 확인해 주세요")
    return job


def rename(job: dict, name: str) -> dict:
    """같은 그림에 글만 바꾼 job: 글 길이에 따라 초상화 칸이 옆으로 옮겨지므로 획도 그만큼 옮긴다 (사진은 이미 없음)."""
    lay = layout(name)
    dx, dy = lay["box"][0] - job["portrait"]["box"][0], lay["box"][1] - job["portrait"]["box"][1]
    strokes = [[[round(x + dx, 2), round(y + dy, 2), w] for x, y, w in st] for st in job["portrait"]["strokes"]]
    return _job(strokes, lay, name, job["stats"], job.get("thin", False))
