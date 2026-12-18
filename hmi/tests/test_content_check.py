"""관리자 문구 저장 검사 + 금지어 (12/18). 화면 hangul.js validate와 같은 기준인지"""
import json

import pytest
from fastapi import HTTPException

import db
import server


@pytest.fixture
def fresh(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "c.db")
    db.init_db()


def avail():
    return set(json.loads((server.STATIC_DIR / "available_chars.json").read_text())["chars"])


def test_banned_file_has_showable_word_and_matches_by_word_only(fresh):
    assert "바보" in server.banned_words()
    assert server.text_problem("바보").startswith("금지어")
    assert server.text_problem("나는 바보").startswith("금지어")
    if set("바보상자") <= avail():
        assert server.text_problem("바보상자") == ""      # 낱말 안에 든 것은 막지 않음 (시발점 같은 경우)


def test_save_refuses_unwritable_and_banned_and_keeps_good(fresh):
    missing = next(chr(c) for c in range(0xAC00, 0xD7A4) if chr(c) not in avail())
    for bad in (missing + "가", "바보", "가" * 19):
        with pytest.raises(HTTPException) as e:
            server.post_phrase(server.PhraseIn(text=bad, kind="속담"))
        assert e.value.status_code == 400 and "저장하지 않았습니다" in e.value.detail
    rid = server.post_phrase(server.PhraseIn(text="가는 말이 고와야", kind="속담"))["id"]
    with pytest.raises(HTTPException):
        server.put_phrase(rid, server.PhraseIn(text="바보"))


def test_admin_exception_char_blocks_save_and_check_lists_old_rows(fresh):
    rid = db.add_phrase({"text": "가나", "kind": "속담"})          # 예외가 생기기 전에 저장된 문구
    db.add_exception("나")
    with pytest.raises(HTTPException):
        server.post_star(server.StarIn(name_ko="나라", tab="idol"))
    probs = server.content_check()
    mine = [p for p in probs if (p["table"], p["id"]) == ("phrases", rid)]      # 기본으로 들어 있는 줄도 걸릴 수 있음
    assert mine and "나" in mine[0]["problem"] and all("나" in p["text"] for p in probs)


def test_screen_uses_same_banned_file():
    js = (server.STATIC_DIR / "js" / "app.js").read_text()
    assert "banned_words.json" in js
    assert "HS.data.banned" in (server.STATIC_DIR / "js" / "hangul.js").read_text()
