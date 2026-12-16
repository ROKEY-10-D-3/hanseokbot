"""
portrait.py — 사진 한 장 → 붓펜 초상화 획 + 이름 배치 (붓 초상화 메뉴)

하는 일
  사진(웹캠 촬영 또는 휴대폰 업로드 JPEG/PNG 바이트) → portrait/claude의 선화
  기본 'ink' = xdog_portrait.py (v22, 12/16 사용자 선택: 선은 모두 사진에서 딴 먹 모양 그대로)
  예전 'hybrid' = Pipeline(video=False) + make_strokes('hybrid') (눈·눈썹·입·턱은 랜드마크, 머리·어깨는 XDoG)
  되돌리기: HANSEOK_PORTRAIT=hybrid 로 서버를 켠다.
  → A5 종이 mm 좌표 획 + 오른쪽 아래 이름 칸 배치 → '초상화 작업(job)' dict.
  화면 미리보기와 로봇(ros2_ws/tools/draw_portrait.py)이 같은 job을 쓴다 = 미리보기에 보인 획을 그대로 그림.

원본 사진은 저장하지 않는다 (얼굴 사진 = 개인정보). 변환이 끝나면 메모리에서 버린다.

준비 (처음 한 번)
  pip install opencv-contrib-python mediapipe          (ximgproc 세선화 때문에 contrib)
  portrait/claude/models/ 에 MediaPipe face_landmarker.task, selfie_multiclass_256x256.tflite (hybrid는 selfie_segmenter.tflite)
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
import math
import os
import re
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PORTRAIT_DIR = ROOT / "portrait" / "claude"
STYLE = os.environ.get("HANSEOK_PORTRAIT", "ink")     # 선화 방식: ink (기본) / hybrid (12/16 이전)
MODELS = {"ink": ("face_landmarker.task", "selfie_multiclass_256x256.tflite"),
          "hybrid": ("face_landmarker.task", "selfie_segmenter.tflite")}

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


def _draw_opts() -> tuple[float, float, float | None]:
    """그림 전용 옵션 (가장 가는 획 mm, 그림 획 속도 mm/s, 한 장 목표 시간 s): ros2_ws/config/options.json portrait_min_mm·portrait_speed·portrait_limit_s (관리자 앱에서 고침)."""
    tools = str(ROOT / "ros2_ws" / "tools")
    if tools not in sys.path:
        sys.path.insert(0, tools)
    import options_lib
    o = options_lib.load_options()
    return o["portrait_min_mm"], o["portrait_speed"] or o["speed"], o["portrait_limit_s"]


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
        if STYLE not in MODELS:
            raise RuntimeError(f"HANSEOK_PORTRAIT는 ink / hybrid: {STYLE}")
        missing = [m for m in MODELS[STYLE]
                   if not (PORTRAIT_DIR / "models" / m).exists()]
        if missing:
            raise RuntimeError(f"모델 파일 없음: portrait/claude/models/{', '.join(missing)} (portrait/claude/README.md)")
        sys.path.insert(0, str(PORTRAIT_DIR))
        import cv2
        import numpy as np
        if not hasattr(cv2, "ximgproc"):
            raise RuntimeError("opencv-contrib-python이 필요함 (cv2.ximgproc 세선화)")
        from vectorize import RobotModel, Stroke, stats
        _mods = dict(cv2=cv2, np=np, RobotModel=RobotModel, Stroke=Stroke, stats=stats)
        if STYLE == "ink":
            import xdog_portrait
            _mods["ink"] = xdog_portrait
        else:
            from pipeline import Params, Pipeline, make_strokes
            _mods.update(Params=Params, Pipeline=Pipeline, make_strokes=make_strokes)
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


NO_FACE = "얼굴을 찾지 못했어요. 정면을 보고 다시 찍어 주세요 · No face found, please try again"


_seen = {}                   # 최근 미리보기 몇 장의 계산 결과 {사진 해시: 먹 마스크·머릿결}. 메모리에만, 사진은 안 둠. 찍으면 비움
SEEN_MAX = 4


def _key(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _ink_strokes(m, img, min_w, shown=False, limit=None):
    """v22 먹 그대로: → ([Stroke: 칸 안 mm 좌표·mm 굵기], 1.0). 자른 사진이 정사각이 아니면 칸 가운데에."""
    np = m["np"]
    side = PORTRAIT_SIDE - 2 * INK_PAD
    with _lock:
        try:
            crop, _, strokes, _, mm = m["ink"].convert(img, side, (min_w, MAX_W_MM), shown, limit=limit)
        except ValueError:
            raise PortraitError(NO_FACE) from None
    off = (side - np.array(crop.shape[1::-1]) * mm) / 2
    return [m["Stroke"](q * mm + off, w * mm, kind) for q, w, kind in strokes], 1.0


def live(data: bytes) -> bytes | None:
    """카메라 미리보기 한 장: JPEG → 찍었을 때와 같은 방식의 먹 그림 JPEG. 얼굴이 없거나 변환기가 바쁘면 None. 저장하지 않는다."""
    m = _load()
    if m is None or "ink" not in m:
        return None
    cv2, np = m["cv2"], m["np"]
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if img is None or not _lock.acquire(blocking=False):      # 사진 변환이 먼저
        return None
    try:
        out = m["ink"].live(img)
    finally:
        _lock.release()
    if out is None:
        return None
    pic, seen = out
    _seen[_key(data)] = seen                                  # 이 장면에서 '찍기'를 누르면 다시 계산하지 않음 (12/16)
    for k in list(_seen)[:-SEEN_MAX]:
        _seen.pop(k, None)
    return cv2.imencode(".jpg", pic, [cv2.IMWRITE_JPEG_QUALITY, 88])[1].tobytes()


def _hybrid_strokes(m, img, min_w, shown=False, limit=None):
    """12/16 이전 방식 → (선화 px 획, mm/px)."""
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
        raise PortraitError(NO_FACE)
    strokes = m["make_strokes"]("hybrid", r["mask"], r["lm"], params.min_len_px, params.outer_min_len_px, r["person"],
                                r.get("edge"), r)
    mm_px = (PORTRAIT_SIDE - 2 * INK_PAD) / params.size
    kept = [st for st in strokes if st.source == "img:mole" or st.length() * mm_px >= MIN_STROKE_MM]   # 점은 길이 0 = 눌렀다 들기
    for st in kept:
        st.width = (st.width if st.width is not None else m["np"].full(len(st.pts), 1.5)) * WIDTH_MM_PER_PX
    return kept, mm_px


def convert(data: bytes, name: str, direction: str | None = None, shown: bool = False, mirror: bool = False) -> dict:
    """사진 바이트 → job dict. 얼굴이 없거나 사진을 못 읽으면 PortraitError.
    shown: 카메라 미리보기에 떠 있던 그 사진 → 화면에 보인 선 그대로 획으로. mirror: 거울처럼 좌우를 뒤집음 (웹캠 화면과 같게)."""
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
    min_w, speed, limit_s = _draw_opts()
    if shown:
        shown = _seen.get(_key(data)) or True                # 없으면(서버 재시작 등) 같은 방식으로 다시 뽑음
        _seen.clear()
    kept, mm_px = (_ink_strokes if STYLE == "ink" else _hybrid_strokes)(m, img, min_w, shown, _draw_limit(limit_s, speed, lay, name) if limit_s else None)
    if mirror:
        side = PORTRAIT_SIDE - 2 * INK_PAD
        for st in kept:
            st.pts = np.asarray(st.pts, float) * (-1, 1) + (side / mm_px, 0)
    x0, y0 = lay["box"][0], lay["box"][1]
    ox, oy = x0 + INK_PAD, y0 + INK_PAD
    out = [[[round(ox + float(x) * mm_px, 2), round(oy + float(y) * mm_px, 2), round(float(np.clip(w, min_w, MAX_W_MM)), 2)]
            for (x, y), w in zip(st.pts, st.width)] for st in kept]
    if not out:
        raise PortraitError("선을 찾지 못했어요. 밝은 곳에서 다시 찍어 주세요 · No lines found, please retry")
    s = m["stats"](kept, m["RobotModel"](mm_per_px=mm_px, draw_mm_s=speed))
    job = {
        "version": 1,
        "paper": {"w": PAPER_W, "h": PAPER_H, "margin": MARGIN},
        "portrait": {"box": [x0, y0, PORTRAIT_SIDE], "strokes": out},
        "name": {"text": " ".join(name.split()), "dir": lay["dir"], "cells": cells},
        "total": len(out) + len(cells),
        "stats": {**s, "strokes": len(out)},
    }
    t = _robot_seconds(job)
    if t:
        job["stats"]["est_time_s"] = round(t, 1)             # 노드 경로·설정으로 계산 (이름 포함). 못 하면 위의 거친 어림
    pv = robot_preview(job)
    if pv is not None and len(pv) == job["total"]:   # 묶음 = 진행률 순서 (초상화 획 → 이름 글자)
        job["preview"] = pv
    return job
