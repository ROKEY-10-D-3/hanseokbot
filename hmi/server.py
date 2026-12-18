"""
server.py — 한석봇 HMI 웹 서버 (FastAPI)

하는 일
  1) 화면 파일(static/)과 폰트(fonts/)를 브라우저에 제공한다.
  2) DB(hanseokbot.db)를 읽고 쓰는 REST API를 제공한다.
  3) 로봇 게이트웨이 (12/18, ros_gateway.py): 브라우저는 WebSocket /ws/robot 하나로 서버와 말하고,
     서버가 rclpy로 로봇 노드와 통신한다 (Action write_job, 없으면 토픽). rosbridge가 필요 없다.

실행
  pip install -r requirements.txt
  python server.py                  # http://localhost:8000
  python server.py --port 8080      # 포트 바꾸기
  python server.py --robot sim      # ROS 없이 진짜 FSM + 가짜 로봇 (맥북·화면 시험)

API 요약 (자세한 표는 INTEGRATION.md)
  GET    /api/health
  GET/POST        /api/phrases       PUT/DELETE /api/phrases/{id}
  GET/POST        /api/stars         PUT/DELETE /api/stars/{id}
  GET/POST        /api/exceptions    DELETE     /api/exceptions/{id}
  GET  /api/pen-count   POST /api/pen-count/increment   POST /api/pen-count/reset
  GET  /api/logs?kind=write|error    POST /api/logs     PUT /api/logs/{id}
  GET  /api/logs.csv
  GET  /api/stats
  GET  /api/lock        POST /api/lock    POST /api/lock/release
  GET  /api/translate   POST /api/translate   (영→한 오프라인 번역, translator.py)
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import db
import portrait_api
from admin_qt_launcher import AdminQtLauncher
from labels import MODE_KO, REASON_KO, RESULT_KO
import translator
from ros_gateway import Gateway

HERE = Path(__file__).resolve().parent
STATIC_DIR = HERE / "static"
FONTS_DIR = HERE / "fonts"
# 기록 폴더: PyQt 관리자 앱의 명령 기록 admin_qt.log(1 MB × 4개 순환)와 앱 출력 admin_qt_proc.log. HANSEOKBOT_LOG_DIR로 바꿈. 커밋하지 않음(.gitignore)
LOG_DIR = Path(os.environ.get("HANSEOKBOT_LOG_DIR") or HERE / "logs")

app = FastAPI(title="한석봇 HMI", docs_url="/api/docs", redoc_url=None)


@app.middleware("http")
async def no_stale_files(request, call_next):
    """화면 파일은 쓸 때마다 바뀌었는지 확인하게 한다. 없으면 브라우저가 예전 js와 새 js를 섞어 써서
    작성 화면이 멈췄음 (12/16 실기). 안 바뀌었으면 304라 느려지지 않는다."""
    res = await call_next(request)
    res.headers.setdefault("Cache-Control", "no-cache")
    return res


# PyQt 관리자 앱(admin_qt): 웹에서 관리자 비밀번호를 넣으면 켜고 첫 화면으로 돌아가면 끈다. main()에서 --admin-qt로 모드를 정함
# (ros: rclpy로 ROS 직접 통신 · sim: 가짜 로봇 · off: 안 켬). 환경변수 HANSEOKBOT_ADMIN_QT로도 지정 가능
# 실행 모드 real / virtual / fake. bringup_all.launch.py가 넘긴다. 서버만 따로 켜면 비어 있음(화면에 "모드 미지정")
RUN_MODE = os.environ.get("HANSEOKBOT_MODE", "")
admin_qt = AdminQtLauncher(mode=os.environ.get("HANSEOKBOT_ADMIN_QT", "ros"), log_dir=LOG_DIR)


# ───────────────────────── 요청 형식 (입력 검사) ─────────────────────────
class PhraseIn(BaseModel):
    text: Optional[str] = None
    roman: Optional[str] = None
    meaning: Optional[str] = None
    proverb: Optional[str] = None
    proverb_en: Optional[str] = None
    kind: Optional[str] = None     # 속담 / 사자성어
    sort: Optional[int] = None


class StarIn(BaseModel):
    tab: Optional[str] = None      # idol / character / drama
    grp: Optional[str] = None
    name_ko: Optional[str] = None
    name_en: Optional[str] = None
    sort: Optional[int] = None


class ExceptionIn(BaseModel):
    ch: str


class RecordingSetting(BaseModel):
    enabled: bool


class WriteLogIn(BaseModel):
    mode: str                      # name / word / star
    text: str


class WriteLogResult(BaseModel):
    result: str                    # done / failed / timeout
    detail: str = ""


class TranslateIn(BaseModel):
    text: str                      # 영어 문장
    names: Optional[dict] = None   # {영어 이름: 한글 표기} — 번역하지 않고 소리대로 넣을 단어


class LockIn(BaseModel):
    reason: str                    # pen_drop / network / timeout / robot_error / write_failed / server
    detail: str = ""
    since: Optional[str] = None    # 서버가 꺼져 있던 동안 걸린 잠금을 나중에 올릴 때 발생 시각


STAR_TABS = {"idol", "character", "drama"}
WRITE_RESULTS = {"done", "failed", "timeout"}


WRITE_MODES = {"name", "word", "star", "portrait"}
HANGUL_RE = re.compile(r"[가-힣 ]+")


def _dump(m: BaseModel) -> dict:
    """pydantic v2(model_dump) / v1(dict) 둘 다 지원 — Ubuntu 24.04 apt의 python3-fastapi는 pydantic 1.10과 같이 깔린다."""
    return m.model_dump() if hasattr(m, "model_dump") else m.dict()


def _hangul(value: Optional[str], name: str) -> str:
    """로봇이 쓸 글자 검사: 완성된 한글과 띄어쓰기만, 공백만은 안 됨 (화면 hangul.js validate와 같은 규칙). 아니면 400."""
    v = _need(value, name)
    if not HANGUL_RE.fullmatch(v):
        raise HTTPException(400, f"{name}은(는) 완성된 한글과 띄어쓰기만 쓸 수 있습니다")
    return v


def _json_file(name: str) -> dict:
    try:
        return json.loads((STATIC_DIR / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def banned_words() -> set:
    """금지어 (static/banned_words.json, 화면과 같은 파일). 띄어쓰기로 나눈 낱말 단위로만 비교"""
    return set(_json_file("banned_words.json").get("words") or [])


def text_problem(text: str) -> str:
    """로봇에 보낼 글(추천 문구·K-스타 이름)의 문제를 한 줄로, 없으면 ''. 화면 hangul.js validate와 같은 기준:
    글자 데이터에 없는 글자 · 막을 글자(관리자 예외 + 검사기 오류) · 최대 칸 수 · 금지어(낱말 단위)"""
    avail = set(_json_file("available_chars.json").get("chars") or "")
    blocked = set(_json_file("blocked_chars.json").get("chars") or "") | {r["ch"] for r in db.list_exceptions()}
    bad = sorted({c for c in text if c != " " and (c in blocked or (avail and c not in avail))})
    if bad:
        return "로봇이 아직 쓸 수 없는 글자: " + " ".join(bad)
    cells = _json_file("layout.json").get("max_cells")
    if cells and len(text) > cells:
        return f"띄어쓰기 포함 최대 {cells}칸 (지금 {len(text)}칸)"
    hit = [w for w in text.split() if w in banned_words()]
    if hit:
        return "금지어: " + " ".join(dict.fromkeys(hit))
    return ""


def _writable(value: Optional[str], name: str) -> str:
    """관리자 저장용: 형식(_hangul) + 로봇이 쓸 수 있는지(text_problem). 아니면 400과 이유"""
    v = _hangul(value, name)
    why = text_problem(v)
    if why:
        raise HTTPException(400, f"저장하지 않았습니다 — {why}")
    return v


@app.get("/api/content/check")
def content_check():
    """저장된 추천 문구·K-스타 이름 중 지금 기준으로 못 쓰는 것 (글자 데이터·예외·금지어가 바뀐 뒤 확인용)"""
    out = [{"table": "phrases", "id": r["id"], "text": r["text"], "problem": text_problem(r["text"] or "")}
           for r in db.list_phrases()]
    out += [{"table": "stars", "id": r["id"], "text": r["name_ko"], "problem": text_problem(r["name_ko"] or "")}
            for r in db.list_stars()]
    return [x for x in out if x["problem"]]


def _need(value: Optional[str], name: str) -> str:
    """필수 문자열이 비어 있으면 400 오류를 낸다."""
    if value is None or not str(value).strip():
        raise HTTPException(400, f"{name} 값이 필요합니다")
    return str(value).strip()


# ───────────────────────── 상태 확인 ─────────────────────────
@app.get("/api/health")
def health():
    """화면이 서버가 살아 있는지 주기적으로 확인하는 용도. mode = 실행 모드 (real이 아니면 화면 맨 위에 표시).
    robot_link = 게이트웨이의 로봇 쪽 연결 (connected / disconnected, 관리자 창 상태등이 봄, 12/18)"""
    return {"ok": True, "mode": RUN_MODE, "robot_link": gateway.link, "robot_backend": gateway.backend}


# ───────────────────────── 추천 문구 ─────────────────────────
@app.get("/api/phrases")
def get_phrases():
    return db.list_phrases()


@app.post("/api/phrases")
def post_phrase(p: PhraseIn):
    data = _dump(p)
    data["text"] = _writable(p.text, "text")
    if p.kind is not None and p.kind not in db.PHRASE_KINDS:
        raise HTTPException(400, "kind는 속담 또는 사자성어만 됩니다")
    return {"id": db.add_phrase(data)}


@app.put("/api/phrases/{row_id}")
def put_phrase(row_id: int, p: PhraseIn):
    if p.kind is not None and p.kind not in db.PHRASE_KINDS:
        raise HTTPException(400, "kind는 속담 또는 사자성어만 됩니다")
    data = _dump(p)
    if p.text is not None:
        data["text"] = _writable(p.text, "text")
    if not db.update_row("phrases", db.PHRASE_FIELDS, row_id, data):
        raise HTTPException(404, "없는 문구입니다")
    return {"ok": True}


@app.delete("/api/phrases/{row_id}")
def del_phrase(row_id: int):
    if not db.delete_row("phrases", row_id):
        raise HTTPException(404, "없는 문구입니다")
    return {"ok": True}


# ───────────────────────── K-스타 이름 ─────────────────────────
@app.get("/api/stars")
def get_stars():
    return db.list_stars()


@app.post("/api/stars")
def post_star(s: StarIn):
    data = _dump(s)
    data["name_ko"] = _writable(s.name_ko, "name_ko")
    if s.tab not in STAR_TABS:
        raise HTTPException(400, "tab은 idol / character / drama 중 하나여야 합니다")
    return {"id": db.add_star(data)}


@app.put("/api/stars/{row_id}")
def put_star(row_id: int, s: StarIn):
    if s.tab is not None and s.tab not in STAR_TABS:
        raise HTTPException(400, "tab은 idol / character / drama 중 하나여야 합니다")
    data = _dump(s)
    if s.name_ko is not None:
        data["name_ko"] = _writable(s.name_ko, "name_ko")
    if not db.update_row("stars", db.STAR_FIELDS, row_id, data):
        raise HTTPException(404, "없는 이름입니다")
    return {"ok": True}


@app.delete("/api/stars/{row_id}")
def del_star(row_id: int):
    if not db.delete_row("stars", row_id):
        raise HTTPException(404, "없는 이름입니다")
    return {"ok": True}


# ───────────────────────── 예외 글자 ─────────────────────────
@app.get("/api/exceptions")
def get_exceptions():
    return db.list_exceptions()


@app.post("/api/exceptions")
def post_exception(e: ExceptionIn):
    ch = _need(e.ch, "ch")
    if len(ch) != 1:
        raise HTTPException(400, "예외 글자는 한 글자씩 추가합니다")
    _hangul(ch, "ch")
    return {"id": db.add_exception(ch)}


@app.delete("/api/exceptions/{row_id}")
def del_exception(row_id: int):
    if not db.delete_row("exceptions", row_id):
        raise HTTPException(404, "없는 글자입니다")
    return {"ok": True}


# ───────────────────────── 붓펜 사용 횟수 ─────────────────────────
@app.get("/api/pen-count")
def get_pen():
    return db.get_pen()


@app.post("/api/pen-count/increment")
def inc_pen():
    """로봇이 쓰기를 마칠 때마다(/write_done 수신) 화면이 호출한다."""
    return db.increment_pen()


@app.post("/api/pen-count/reset")
def reset_pen():
    """관리자가 붓펜을 교체한 뒤 0으로 되돌린다."""
    return db.reset_pen()


# ───────────────────────── 작성·오류 기록 ─────────────────────────
@app.get("/api/logs")
def get_logs(kind: str = "write", limit: int = 200):
    limit = max(1, min(limit, 5000))
    if kind == "error":
        return db.list_error_logs(limit)
    return db.list_write_logs(limit)


@app.put("/api/recording")
def set_recording(setting: RecordingSetting):
    db.set_recording(setting.enabled)
    return {"enabled": db.recording_enabled()}


def _refuse_if_held():
    if admin_qt.held():
        raise HTTPException(409, "보정 중에 관리자 창이 꺼졌습니다. 관리자 창을 다시 열고 로봇을 확인하세요" if admin_qt.crashed()
                            else "작업면 보정 중이라 지금은 쓸 수 없습니다")


@app.post("/api/write-session")
def start_write_session(l: WriteLogIn):
    """전송 직전 한 번만 저장 여부 결정. 연습도 같은 입력 검사를 거친다."""
    _refuse_if_held()
    if db.recording_enabled():
        return post_log(l)
    if _need(l.mode, "mode") not in WRITE_MODES:
        raise HTTPException(400, "지원하지 않는 작성 모드입니다")
    _hangul(l.text, "text")
    return {"id": None}


@app.post("/api/logs")
def post_log(l: WriteLogIn):
    """작성 요청을 보낼 때 기록을 만든다(결과는 writing). 돌려준 id로 나중에 결과를 적는다."""
    _refuse_if_held()
    mode = _need(l.mode, "mode")
    if mode not in WRITE_MODES:
        raise HTTPException(400, "mode는 name / word / star / portrait 중 하나여야 합니다")
    return {"id": db.add_write_log(mode, _hangul(l.text, "text"))}


@app.put("/api/logs/{row_id}")
def put_log(row_id: int, r: WriteLogResult):
    if r.result not in WRITE_RESULTS:
        raise HTTPException(400, "result는 done / failed / timeout 중 하나여야 합니다")
    if not db.finish_write_log(row_id, r.result, r.detail):
        raise HTTPException(404, "없는 기록입니다")
    return {"ok": True}


# ───────────────────────── PyQt 관리자 앱 켜기·끄기 ─────────────────────────
@app.get("/api/admin-qt")
def admin_qt_status():
    return admin_qt.status()


@app.post("/api/admin-qt/start")
def admin_qt_start():
    """관리자 비밀번호 통과 → PyQt 앱이 꺼져 있으면 켠다 (켜져 있으면 그대로)."""
    return admin_qt.start()


@app.post("/api/admin-qt/ping")
def admin_qt_ping():
    """관리자 창이 켜진 동안 웹이 5초마다. 15초 동안 안 오면(탭이 죽음 등) 서버가 앱을 끈다."""
    return admin_qt.ping()


@app.post("/api/admin-qt/hold")
def admin_qt_hold(on: bool):
    """관리자 창이 작업면 보정을 시작(true)·끝(false). 켜진 동안 새 작성 기록(= 새 주문)을 409로 거절한다."""
    return admin_qt.set_hold(on)


@app.post("/api/admin-qt/stop")
def admin_qt_stop():
    """첫 화면으로 돌아감 → 앱을 끈다."""
    admin_qt.stop()
    return admin_qt.status()


@app.get("/api/logs.csv")
def logs_csv():
    """작성 기록과 오류 기록을 한 CSV 파일로 내려준다. 엑셀에서 한글이 깨지지 않게 BOM을 붙인다."""
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["[작성 기록]"])
    w.writerow(["번호", "시간", "모드", "글자", "결과", "상세", "종료 시각"])
    for r in db.list_write_logs(100000):
        w.writerow([r["id"], r["created_at"], MODE_KO.get(r["mode"], r["mode"]), r["text"],
                    RESULT_KO.get(r["result"], r["result"]), r["detail"], r["ended_at"] or ""])
    w.writerow([])
    w.writerow(["[오류 기록]"])
    w.writerow(["번호", "발생 시각", "사유", "상세", "해제 시각"])
    for r in db.list_error_logs(100000):
        w.writerow([r["id"], r["started_at"], REASON_KO.get(r["reason"], r["reason"]), r["detail"], r["ended_at"] or "잠금 중"])
    return Response(
        content="﻿" + buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="hanseokbot_logs.csv"'},
    )


@app.get("/api/stats")
def stats():
    """관리자 대시보드 상단 카드용 숫자."""
    return {"today": db.today_count(), "pen": db.get_pen(), "recording": db.recording_enabled()}


# ───────────────────────── 잠금 상태 ─────────────────────────
@app.get("/api/lock")
def get_lock():
    return db.get_lock()


@app.post("/api/lock")
def post_lock(l: LockIn):
    """잠금을 걸고 오류 기록을 남긴다. 이미 잠겨 있으면 기존 잠금을 그대로 돌려준다."""
    return db.set_lock(_need(l.reason, "reason"), l.detail, l.since)


@app.post("/api/lock/release")
def release_lock():
    """관리자 창을 닫고 첫 화면으로 돌아올 때 잠금을 풀고 해제 시각을 기록한다."""
    return db.release_lock()


# ───────────────────────── 붓 초상화 (portrait_api.py) ─────────────────────────
app.include_router(portrait_api.router)


@app.get("/api/text-preview")
def text_preview(text: str):
    """작성 중 화면: 로봇이 쓸 글자별·획별 먹 (로봇 노드와 같은 계획, 12/15 획 단위 표시).
    {"chars": [[stroke, ...], ...], "timing": {speed, pre_s, post_s}} stroke = [[x, y, 폭 mm], ...] 종이 mm,
    timing = 획 하나에 걸리는 대략의 시간 (robot_io.Writer.stroke_timing). 못 만들면 503 (화면은 글꼴로)."""
    chars, timing = portrait_api.portrait.text_preview(text[:200])
    if chars is None:
        raise HTTPException(503, "획 미리보기를 만들 수 없음")
    return {"chars": chars, "timing": timing}


# ───────────────────────── 영→한 번역 (오프라인) ─────────────────────────
@app.get("/api/translate")
def translate_status():
    """번역 모델이 준비됐는지 (화면이 처음에 한 번 확인). {"ok": bool, "error"?: 이유}"""
    return translator.status()


@app.post("/api/translate")
def translate(t: TranslateIn):
    """영어 → 한국어. 결과 ko는 한글·띄어쓰기만 남긴 것(로봇 쓰기 검사는 화면 validate가 한다).
    이름은 names로 넘기면 뜻 번역 없이 그 한글 표기를 넣는다. 모델이 없으면 503."""
    names = {str(k): str(v) for k, v in (t.names or {}).items()}
    for v in names.values():
        if not HANGUL_RE.fullmatch(v.strip() or "x"):
            raise HTTPException(400, "names의 값은 한글이어야 합니다")
    try:
        return translator.translate(t.text, names)
    except translator.TranslatorUnavailable as e:
        raise HTTPException(503, str(e))


# ───────────────────────── 화면 파일 ─────────────────────────
# 폰트: hmi/fonts/ChosunGs.TTF (저장소에 없음, 직접 넣기). 없어도 서버는 뜨고 대체 글꼴로 보인다.
FONTS_DIR.mkdir(exist_ok=True)
app.mount("/fonts", StaticFiles(directory=FONTS_DIR), name="fonts")


# 운영 PC에서만 쓰는 설정 덮어쓰기(관리자 비밀번호 등). 저장소에는 올리지 않는다(.gitignore).
# 파일이 없으면 빈 스크립트를 돌려줘 브라우저에 404가 남지 않게 한다. 예시: static/js/config.local.example.js
CONFIG_LOCAL = STATIC_DIR / "js" / "config.local.js"


@app.get("/js/config.local.js", include_in_schema=False)
def config_local():
    body = CONFIG_LOCAL.read_text(encoding="utf-8") if CONFIG_LOCAL.is_file() else "/* config.local.js 없음: config.js 기본값 사용 */\n"
    return Response(body, media_type="application/javascript", headers={"Cache-Control": "no-store"})


# ---------------------------------------------------------------- 로봇 게이트웨이 (12/18)
# 기본 off: 시험(TestClient)이 ROS 노드를 만들지 않게. main()이 --robot 값(기본 ros)으로 바꾼다
gateway = Gateway(backend="off")


@app.on_event("startup")
async def _gateway_start():
    import asyncio
    gateway.start(asyncio.get_running_loop())
    try:                                   # 글자 데이터·금지어가 바뀌어 못 쓰게 된 저장 문구를 켤 때 알림
        for x in content_check():
            print(f"[content] {x['table']} #{x['id']} '{x['text']}': {x['problem']}", flush=True)
    except Exception as e:  # noqa: BLE001  (DB가 없을 때 등)
        print(f"[content] 검사 못 함: {e}", flush=True)


@app.on_event("shutdown")
def _gateway_stop():
    gateway.stop()


@app.websocket("/ws/robot")
async def ws_robot(ws: WebSocket):
    """브라우저 ↔ 로봇 (ros_gateway.py 약속). 연결하면 지금 상태를 먼저 보낸다."""
    await ws.accept()
    gateway.clients.add(ws)            # 먼저 등록: 지금 상태를 보내는 사이에 온 완료·거절도 놓치지 않게 (12/18 검토)
    for evt, arg in gateway.snapshot():
        await ws.send_json({"evt": evt, "arg": arg})
    try:
        while True:
            try:
                msg = json.loads(await ws.receive_text())
            except ValueError:
                continue
            if isinstance(msg, dict):
                ok = gateway.handle(msg, ws)
                await ws.send_json({"evt": "sent", "arg": {"op": msg.get("op"), "ok": bool(ok)}})
    except WebSocketDisconnect:
        pass
    finally:
        gateway.clients.discard(ws)


@app.post("/api/sim/{key}")
def sim_key(key: str):
    """--robot sim일 때만: 고장 흉내 (ros_gateway.Gateway.sim_key 키 목록). 화면 잠금 시험용 (예전 mock_rosbridge 키)"""
    if not gateway.sim_key(key):
        raise HTTPException(404, "--robot sim이 아니거나 모르는 키")
    return {"ok": True}


# 나머지 경로는 static/ 폴더 (index.html이 첫 화면). API 경로보다 뒤에 둬야 한다.
app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")


def main():
    parser = argparse.ArgumentParser(description="한석봇 HMI 서버")
    parser.add_argument("--host", default="127.0.0.1",
                        help="기본 127.0.0.1 (이 노트북에서만 접속). API에 인증이 없으므로 0.0.0.0 등으로 외부에 열지 말 것")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--upload-port", type=int, default=portrait_api.UPLOAD_PORT,
                        help="붓 초상화 휴대폰 업로드 서버 포트 (LAN에 열림, 경로 /p/<키> 두 개만). 기본 8001")
    parser.add_argument("--no-upload", action="store_true",
                        help="휴대폰 업로드 서버를 켜지 않음 (QR 대신 웹캠만)")
    parser.add_argument("--admin-qt", choices=["ros", "sim", "off"], default=admin_qt.mode,
                        help="관리자 비밀번호를 넣으면 켤 PyQt 앱. ros(기본, ROS·ws_dsr를 source한 터미널에서 서버를 띄울 것) / "
                             "sim(ROS 없이 가짜 로봇) / off(안 켬)")
    parser.add_argument("--robot", choices=["ros", "sim", "off"], default="ros",
                        help="로봇 게이트웨이: ros(기본, rclpy로 로봇 노드) / sim(ROS 없이 FSM + 가짜 로봇) / off")
    parser.add_argument("--char-sec", type=float, default=1.5, help="--robot sim: 글자당 초")
    parser.add_argument("--admin-qt-python", default=None,
                        help="PyQt 앱을 띄울 파이썬 (기본: 서버와 같은 파이썬). ROS가 시스템 python3에만 있으면 /usr/bin/python3")
    args = parser.parse_args()
    portrait_api.UPLOAD_PORT = args.upload_port
    gateway.backend, gateway.sim_char_sec = args.robot, args.char_sec
    admin_qt.mode = args.admin_qt
    if args.admin_qt_python:
        admin_qt.python = args.admin_qt_python

    db.init_db()
    if not (FONTS_DIR / "ChosunGs.TTF").exists() and not (FONTS_DIR / "ChosunGs.ttf").exists():
        print("⚠ hmi/fonts/ChosunGs.TTF 가 없습니다. 조선궁서체 대신 대체 글꼴로 보입니다. (fonts/README.md 참고)")
    print(f"한석봇 HMI → http://localhost:{args.port}  (종료: Ctrl+C)")
    print(f"PyQt 관리자 앱: {args.admin_qt} (관리자 비밀번호를 넣으면 켜지고 첫 화면으로 돌아가면 꺼짐)")

    ok, reason = portrait_api.portrait.available()
    print("붓 초상화: " + ("준비됨" if ok else f"쓸 수 없음 — {reason}"))

    import asyncio
    import uvicorn
    servers = [uvicorn.Server(uvicorn.Config(app, host=args.host, port=args.port, log_level="warning",
                                             timeout_graceful_shutdown=2))]
    if not args.no_upload:
        # 휴대폰이 접속해야 하므로 0.0.0.0. 업로드 앱에는 /p/<키> GET·POST만 있다 (DB·관리자 API 없음)
        servers.append(uvicorn.Server(uvicorn.Config(portrait_api.upload_app, host="0.0.0.0",
                                                     port=args.upload_port, log_level="warning",
                                             timeout_graceful_shutdown=2)))
        print(f"휴대폰 사진 올리기 → http://{portrait_api.lan_host()}:{args.upload_port}/p/<키> (QR로 안내, 같은 와이파이)")

    async def serve():
        # 종료 신호(Ctrl+C)는 나중에 켠 서버 하나만 받는다 → 하나가 끝나면 나머지도 끝낸다
        # (12/16: 화면 서버가 계속 남아 launch가 15초 뒤 강제 종료했음. 그러면 PyQt 관리자 창을 정리할 틈이 없음)
        tasks = [asyncio.create_task(s.serve()) for s in servers]
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for s in servers:
            s.should_exit = True
        await asyncio.gather(*tasks)
    try:
        asyncio.run(serve())
    except KeyboardInterrupt:          # uvicorn이 다 끝낸 뒤 같은 신호를 다시 올린다
        pass


if __name__ == "__main__":
    main()
