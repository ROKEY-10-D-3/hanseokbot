"""
db.py — 한석봇 HMI의 SQLite 데이터베이스 담당

하는 일
  - hanseokbot.db 파일을 열고, 테이블이 없으면 만든다.
  - DB가 비어 있으면 seed_data.json의 초기 데이터(추천 문구, K-스타 이름, 예외 글자)를 넣는다.
  - server.py가 쓰는 조회·추가·수정·삭제 함수를 모아 둔다.

테이블
  phrases     추천 문구 (한글, 발음, 뜻, 속담, 속담 영어)
  stars       K-스타 이름 (탭, 그룹, 한글, 영어)
  exceptions  로봇이 쓸 수 없는 예외 글자 (한 글자씩)
  pen         붓펜 사용 횟수 (한 줄만 사용, id=1)
  write_logs  작성 기록 (시간, 모드, 글자, 결과)
  error_logs  오류(잠금) 기록 (발생 시각, 사유, 해제 시각)
  lock_state  현재 잠금 상태 (한 줄만 사용, id=1) — 새로고침·재시작해도 잠금 유지용

시간은 모두 노트북의 현지 시각 문자열('YYYY-MM-DD HH:MM:SS')로 저장한다.
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path

HERE = Path(__file__).resolve().parent
DB_PATH = HERE / "hanseokbot.db"          # 실행하면 자동 생성 (커밋 금지: *.db)
SEED_PATH = HERE / "seed_data.json"       # 처음 한 번만 넣는 초기 데이터

# 테이블 만들기 (이미 있으면 건너뜀)
SCHEMA = """
CREATE TABLE IF NOT EXISTS phrases (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    text       TEXT NOT NULL,             -- 한글 문구 (로봇이 쓰는 글자)
    roman      TEXT NOT NULL DEFAULT '',  -- 로마자 발음 (예: haeng-bok)
    meaning    TEXT NOT NULL DEFAULT '',  -- 영어 뜻 (예: Happiness)
    proverb    TEXT NOT NULL DEFAULT '',  -- 관련 속담 (작성 중 화면 아래에 표시)
    proverb_en TEXT NOT NULL DEFAULT '',  -- 속담 영어 번역
    kind       TEXT NOT NULL DEFAULT '속담', -- 속담 / 사자성어 (화면에 '— 한국 속담' 또는 '— 사자성어'로 표시)
    sort       INTEGER NOT NULL DEFAULT 0 -- 화면 표시 순서
);
CREATE TABLE IF NOT EXISTS stars (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    tab     TEXT NOT NULL,                -- idol / character / drama
    grp     TEXT NOT NULL DEFAULT '',     -- 그룹·작품 이름 (예: BTS)
    name_ko TEXT NOT NULL,                -- 한글 이름 (로봇이 쓰는 글자)
    name_en TEXT NOT NULL DEFAULT '',     -- 영어 이름
    sort    INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS exceptions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ch TEXT NOT NULL UNIQUE               -- 로봇이 쓸 수 없는 한 글자
);
CREATE TABLE IF NOT EXISTS pen (
    id         INTEGER PRIMARY KEY CHECK (id = 1),
    count      INTEGER NOT NULL DEFAULT 0,  -- 마지막 교체(리셋) 이후 쓴 횟수
    reset_at   TEXT                          -- 마지막 리셋 시각
);
CREATE TABLE IF NOT EXISTS recording_setting (
    id INTEGER PRIMARY KEY CHECK (id=1),
    enabled INTEGER NOT NULL CHECK (enabled IN (0,1))
);
CREATE TABLE IF NOT EXISTS write_logs (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    mode       TEXT NOT NULL,              -- name / word / star
    text       TEXT NOT NULL,              -- 로봇에 보낸 글자
    result     TEXT NOT NULL DEFAULT 'writing',  -- writing / done / failed / timeout
    detail     TEXT NOT NULL DEFAULT '',   -- 실패 사유 등
    ended_at   TEXT
);
CREATE TABLE IF NOT EXISTS error_logs (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),  -- 잠금 발생 시각
    reason     TEXT NOT NULL,              -- pen_drop / network / timeout / robot_error / write_failed / server
    detail     TEXT NOT NULL DEFAULT '',
    ended_at   TEXT                        -- 관리자가 해제한 시각 (NULL이면 아직 잠금 중)
);
CREATE TABLE IF NOT EXISTS lock_state (
    id       INTEGER PRIMARY KEY CHECK (id = 1),
    locked   INTEGER NOT NULL DEFAULT 0,
    reason   TEXT NOT NULL DEFAULT '',
    detail   TEXT NOT NULL DEFAULT '',
    since    TEXT,
    error_id INTEGER                       -- 이 잠금에 해당하는 error_logs.id
);
"""


# 예전에 배포한 초기 속담을 새 속담으로 바꾸는 목록 (문구, 예전 속담, 예전 영어, 새 속담, 새 영어).
# 속담·영어가 둘 다 예전 값 그대로인 행만 바꾼다 → 관리자가 직접 고친 문구는 건드리지 않는다. (이미 만든 hanseokbot.db용)
PROVERB_FIXES = [
    ("사랑", "내리사랑은 있어도 치사랑은 없다", "A parent's love flows down to their children endlessly.", "가는 정이 있어야 오는 정이 있다", "Love given is love returned."),
    ("가족", "피는 물보다 진하다", "Family ties are thicker than water.", "가화만사성(家和萬事成)", "When the family is in harmony, everything goes well."),
    ("가족", "집안이 화목하면 모든 일이 잘 풀린다 (가화만사성)", "When the family is in harmony, everything goes well.", "가화만사성(家和萬事成)", "When the family is in harmony, everything goes well."),
    ("우정", "벗은 옛 벗이 좋고 옷은 새 옷이 좋다", "In friendship, old friends are the best.", "옷은 새 옷이 좋고 친구는 옛 친구가 좋다", "New clothes are best, but old friends are better — true friendship."),
    ("우정", "옷은 새 옷이 좋고 친구는 옛 친구가 좋다", "Clothes are best new, but friendship is best old.", "옷은 새 옷이 좋고 친구는 옛 친구가 좋다", "New clothes are best, but old friends are better — true friendship."),
    ("건강", "돈을 잃으면 조금 잃고, 건강을 잃으면 모두 잃는다", "Lose money, lose a little. Lose health, lose everything.", "건강을 잃으면 모든 것을 잃는다", "Lose your health, and you lose everything."),
    ("건강", "건강을 잃으면 모든 것을 잃는다", "Lose your health, and you lose everything.", "밥이 보약이다", "Good food is the best medicine for your health."),
    ("인내", "참을 인(忍) 자 셋이면 살인도 면한다", "With patience, even the worst can be avoided.", "고생 끝에 낙이 온다", "With patience, after hardship comes happiness."),
    ("인내", "인내는 쓰고 그 열매는 달다", "Patience is bitter, but its fruit is sweet.", "고생 끝에 낙이 온다", "With patience, after hardship comes happiness."),
]


@contextmanager
def connect():
    """DB 연결을 열고, 블록이 끝나면 저장(commit)하고 닫는다. 오류가 나면 되돌린다(rollback).
    결과 행을 dict처럼 쓰도록 row_factory를 설정한다."""
    conn = sqlite3.connect(DB_PATH, timeout=5)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")   # 갑자기 꺼져도 DB가 덜 깨지게
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def rows(cur) -> list:
    """sqlite 결과를 JSON으로 보내기 쉬운 dict 목록으로 바꾼다."""
    return [dict(r) for r in cur.fetchall()]


def init_db() -> None:
    """테이블을 만들고, 비어 있으면 seed_data.json으로 초기 데이터를 넣는다."""
    with connect() as conn:
        conn.executescript(SCHEMA)
        # 예전 DB(kind 칸 없음)에 kind 칸을 붙인다. 가화만사성 표시는 속담 갱신(PROVERB_FIXES) 뒤에 한 번만 한다.
        cols = [r[1] for r in conn.execute("PRAGMA table_info(phrases)")]
        kind_added = "kind" not in cols
        if kind_added:
            conn.execute("ALTER TABLE phrases ADD COLUMN kind TEXT NOT NULL DEFAULT '속담'")
        conn.execute("INSERT OR IGNORE INTO pen (id, count) VALUES (1, 0)")
        conn.execute("INSERT OR IGNORE INTO lock_state (id, locked) VALUES (1, 0)")

        seed = json.loads(SEED_PATH.read_text(encoding="utf-8"))
        if conn.execute("SELECT COUNT(*) FROM phrases").fetchone()[0] == 0:
            for i, p in enumerate(seed.get("phrases", [])):
                conn.execute(
                    "INSERT INTO phrases (text, roman, meaning, proverb, proverb_en, kind, sort) VALUES (?,?,?,?,?,?,?)",
                    (p["text"], p.get("roman", ""), p.get("meaning", ""), p.get("proverb", ""), p.get("proverb_en", ""),
                     p.get("kind") or "속담", i),
                )
        for text, old_pv, old_en, new_pv, new_en in PROVERB_FIXES:
            conn.execute(
                "UPDATE phrases SET proverb=?, proverb_en=? WHERE text=? AND proverb=? AND proverb_en=?",
                (new_pv, new_en, text, old_pv, old_en),
            )
        if kind_added:
            conn.execute("UPDATE phrases SET kind='사자성어' WHERE proverb LIKE '%가화만사성%'")
        if conn.execute("SELECT COUNT(*) FROM stars").fetchone()[0] == 0:
            for i, s in enumerate(seed.get("stars", [])):
                conn.execute(
                    "INSERT INTO stars (tab, grp, name_ko, name_en, sort) VALUES (?,?,?,?,?)",
                    (s["tab"], s.get("grp", ""), s["name_ko"], s.get("name_en", ""), i),
                )
        if conn.execute("SELECT COUNT(*) FROM exceptions").fetchone()[0] == 0:
            for ch in seed.get("exceptions", []):
                conn.execute("INSERT OR IGNORE INTO exceptions (ch) VALUES (?)", (ch,))


# ───────────────────────── 추천 문구 ─────────────────────────
PHRASE_FIELDS = ("text", "roman", "meaning", "proverb", "proverb_en", "kind", "sort")
PHRASE_KINDS = ("속담", "사자성어")


def list_phrases():
    with connect() as c:
        return rows(c.execute("SELECT * FROM phrases ORDER BY sort, id"))


def add_phrase(data: dict) -> int:
    with connect() as c:
        if data.get("sort") is None:
            data["sort"] = c.execute("SELECT COALESCE(MAX(sort),0)+1 FROM phrases").fetchone()[0]
        if data.get("kind") not in PHRASE_KINDS:
            data["kind"] = "속담"
        cur = c.execute(
            "INSERT INTO phrases (text, roman, meaning, proverb, proverb_en, kind, sort) VALUES (?,?,?,?,?,?,?)",
            tuple(data.get(k) or ("" if k != "sort" else 0) for k in PHRASE_FIELDS),
        )
        return cur.lastrowid


def update_row(table: str, fields: tuple, row_id: int, data: dict) -> bool:
    """data 안에 있는 필드만 골라서 수정한다. 수정된 행이 있으면 True."""
    sets = [(k, data[k]) for k in fields if k in data and data[k] is not None]
    if not sets:
        return False
    sql = f"UPDATE {table} SET " + ", ".join(f"{k}=?" for k, _ in sets) + " WHERE id=?"
    with connect() as c:
        return c.execute(sql, [v for _, v in sets] + [row_id]).rowcount > 0


def delete_row(table: str, row_id: int) -> bool:
    with connect() as c:
        return c.execute(f"DELETE FROM {table} WHERE id=?", (row_id,)).rowcount > 0


# ───────────────────────── K-스타 이름 ─────────────────────────
STAR_FIELDS = ("tab", "grp", "name_ko", "name_en", "sort")


def list_stars():
    with connect() as c:
        return rows(c.execute(
            "SELECT * FROM stars ORDER BY CASE tab WHEN 'idol' THEN 0 WHEN 'character' THEN 1 ELSE 2 END, sort, id"
        ))


def add_star(data: dict) -> int:
    with connect() as c:
        if data.get("sort") is None:
            data["sort"] = c.execute("SELECT COALESCE(MAX(sort),0)+1 FROM stars").fetchone()[0]
        cur = c.execute(
            "INSERT INTO stars (tab, grp, name_ko, name_en, sort) VALUES (?,?,?,?,?)",
            (data["tab"], data.get("grp") or "", data["name_ko"], data.get("name_en") or "", data["sort"]),
        )
        return cur.lastrowid


# ───────────────────────── 예외 글자 ─────────────────────────
def list_exceptions():
    with connect() as c:
        return rows(c.execute("SELECT * FROM exceptions ORDER BY ch"))


def add_exception(ch: str) -> int:
    with connect() as c:
        c.execute("INSERT OR IGNORE INTO exceptions (ch) VALUES (?)", (ch,))
        return c.execute("SELECT id FROM exceptions WHERE ch=?", (ch,)).fetchone()[0]


# ───────────────────────── 붓펜 사용 횟수 ─────────────────────────
def get_pen():
    with connect() as c:
        return dict(c.execute("SELECT count, reset_at FROM pen WHERE id=1").fetchone())


def increment_pen():
    with connect() as c:
        c.execute("UPDATE pen SET count = count + 1 WHERE id=1")
    return get_pen()


def reset_pen():
    with connect() as c:
        c.execute("UPDATE pen SET count = 0, reset_at = datetime('now','localtime') WHERE id=1")
    return get_pen()


# ───────────────────────── 작성 기록 ─────────────────────────
def recording_enabled() -> bool:
    with connect() as c:
        row = c.execute("SELECT enabled FROM recording_setting WHERE id=1").fetchone()
        return row is None or bool(row[0])


def set_recording(enabled: bool) -> None:
    with connect() as c:
        c.execute("INSERT INTO recording_setting(id,enabled) VALUES (1,?) "
                  "ON CONFLICT(id) DO UPDATE SET enabled=excluded.enabled", (int(enabled),))


def add_write_log(mode: str, text: str) -> int:
    """새 작성 기록을 만든다. 끝나지 않은 채 남은 이전 기록(writing)은 실패로 정리한다."""
    with connect() as c:
        c.execute(
            "UPDATE write_logs SET result='failed', detail='완료 신호 없이 다음 작업 시작', "
            "ended_at=datetime('now','localtime') WHERE result='writing'"
        )
        return c.execute("INSERT INTO write_logs (mode, text) VALUES (?,?)", (mode, text)).lastrowid


def finish_write_log(log_id: int, result: str, detail: str = "") -> bool:
    with connect() as c:
        return c.execute(
            "UPDATE write_logs SET result=?, detail=?, ended_at=datetime('now','localtime') WHERE id=?",
            (result, detail, log_id),
        ).rowcount > 0


def list_write_logs(limit: int = 200):
    with connect() as c:
        return rows(c.execute("SELECT * FROM write_logs ORDER BY id DESC LIMIT ?", (limit,)))


def list_error_logs(limit: int = 200):
    with connect() as c:
        return rows(c.execute("SELECT * FROM error_logs ORDER BY id DESC LIMIT ?", (limit,)))


def today_count() -> int:
    """오늘(노트북 현지 날짜) 완료된 작성 건수."""
    with connect() as c:
        return c.execute(
            "SELECT COUNT(*) FROM write_logs WHERE date(created_at) = date('now','localtime') AND result='done'"
        ).fetchone()[0]


# ───────────────────────── 잠금 상태 ─────────────────────────
def get_lock():
    with connect() as c:
        d = dict(c.execute("SELECT locked, reason, detail, since, error_id FROM lock_state WHERE id=1").fetchone())
    d["locked"] = bool(d["locked"])
    return d


def set_lock(reason: str, detail: str = "", since: str | None = None):
    """잠금을 건다. 이미 잠겨 있으면 그대로 두고(중복 기록 방지) 현재 상태를 돌려준다."""
    cur = get_lock()
    if cur["locked"]:
        return cur
    with connect() as c:
        if since:
            err_id = c.execute(
                "INSERT INTO error_logs (reason, detail, started_at) VALUES (?,?,?)", (reason, detail, since)
            ).lastrowid
        else:
            err_id = c.execute("INSERT INTO error_logs (reason, detail) VALUES (?,?)", (reason, detail)).lastrowid
        c.execute(
            "UPDATE lock_state SET locked=1, reason=?, detail=?, "
            "since=(SELECT started_at FROM error_logs WHERE id=?), error_id=? WHERE id=1",
            (reason, detail, err_id, err_id),
        )
    return get_lock()


def release_lock():
    """잠금을 풀고 오류 기록에 해제 시각을 남긴다."""
    cur = get_lock()
    with connect() as c:
        if cur["error_id"]:
            c.execute("UPDATE error_logs SET ended_at=datetime('now','localtime') WHERE id=?", (cur["error_id"],))
        c.execute("UPDATE lock_state SET locked=0, reason='', detail='', since=NULL, error_id=NULL WHERE id=1")
    return get_lock()
