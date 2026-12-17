"""그리는 범위(얼굴만·어깨·옷깃)와 캐릭터·그림: 세션 값이 웹캠·휴대폰·미리보기에 같이 쓰이고, 모르는 값은 거절."""
import asyncio
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
pytest.importorskip("fastapi")
import portrait_api as PA  # noqa: E402


class Req:
    async def body(self):
        return b"x"


@pytest.fixture(autouse=True)
def key_file(monkeypatch, tmp_path):
    """운영 PC의 실제 주소 키를 건드리지 않게"""
    monkeypatch.setattr(PA, "UPLOAD_KEY_FILE", tmp_path / "key")
    monkeypatch.setattr(PA, "_upload_key", None)


@pytest.fixture
def seen(monkeypatch):
    out = []
    monkeypatch.setattr(PA.portrait, "convert", lambda data, name, **kw: out.append(kw) or {"version": 1, "total": 1})
    return out


def test_scope_reaches_webcam_and_phone(seen):
    t = PA.create_session(PA.SessionIn(name="", scope="collar"))["token"]
    asyncio.run(PA.kiosk_photo(t, Req()))
    PA.set_scope(t, PA.ScopeIn(scope="picture"))
    PA._sessions[t]["state"] = "waiting"                                 # 휴대폰은 사진을 기다릴 때만 받음
    asyncio.run(PA.mobile_photo(PA.upload_key(), Req()))
    asyncio.run(PA.kiosk_photo(t, Req(), shown=True))                    # 캐릭터는 거울상 아님
    asyncio.run(PA.kiosk_photo(t, Req(), scope="shoulder"))
    PA.close_session(t)
    assert [(k["scope"], k.get("mirror")) for k in seen] == [("collar", True), ("picture", None), ("picture", False), ("shoulder", True)]


def test_phone_link_stays_the_same(seen):
    """휴대폰 주소는 늘 같고, 사진은 지금 열린 세션으로. 기다리는 중이 아니면 409, 틀린 주소는 404. 이름·획은 안 보냄."""
    send = lambda k=None: asyncio.run(PA.mobile_photo(k or PA.upload_key(), Req()))
    def code(*a):
        with pytest.raises(PA.HTTPException) as e:
            send(*a)
        return e.value.status_code
    PA._sessions.clear()
    assert code() == 409                                                 # 붓 초상화 화면이 닫혀 있음
    a = PA.create_session(PA.SessionIn(name="홍길동"))
    assert send() == {"state": "ready", "error": None} and PA._sessions[a["token"]]["source"] == "phone"
    assert code() == 409                                                 # 확인 중인 그림을 바꾸지 않음
    PA.close_session(a["token"])
    b = PA.create_session(PA.SessionIn(name=""))                         # 다시 찍기 = 새 세션, 같은 주소
    assert a["url"] == b["url"] and a["token"] != b["token"] and send()["state"] == "ready"
    assert code(b["token"]) == 404 and code("한글") == 404
    page = PA.mobile_page(PA.upload_key())
    assert page.status_code == 200 and "홍길동" not in page.body.decode() and PA.mobile_page("x").status_code == 404
    PA.close_session(b["token"])


def test_phone_key_survives_restart():
    k = PA.upload_key()
    PA._upload_key = None                                                # 서버를 다시 켠 것처럼
    assert PA.upload_key() == k and PA.UPLOAD_KEY_FILE.stat().st_mode & 0o077 == 0


def test_unknown_scope_rejected():
    with pytest.raises(PA.HTTPException):
        PA.create_session(PA.SessionIn(name="", scope="body"))
    t = PA.create_session(PA.SessionIn(name=""))["token"]
    for call in (lambda: PA.set_scope(t, PA.ScopeIn(scope="x")), lambda: asyncio.run(PA.kiosk_photo(t, Req(), scope="x")),
                 lambda: asyncio.run(PA.live_preview(Req(), scope="x"))):
        with pytest.raises(PA.HTTPException) as e:
            call()
        assert e.value.status_code == 400
    PA.close_session(t)


def test_scope_names_match_converter_and_screen():
    import re
    root = Path(__file__).resolve().parents[2]
    html = (root / "hmi/static/index.html").read_text(encoding="utf-8")
    src = (root / "portrait/claude/xdog_portrait.py").read_text(encoding="utf-8")
    assert tuple(re.findall(r'data-scope="(\w+)"', html)) == PA.portrait.SCOPES
    assert all(f"'{s}'" in src for s in PA.portrait.SCOPES)


def test_scope_change_clears_old_error_and_waits_for_conversion():
    t = PA.create_session(PA.SessionIn(name=""))["token"]
    s = PA._sessions[t]
    s.update(state="error", error="얼굴을 찾지 못했어요")
    PA.set_scope(t, PA.ScopeIn(scope="picture"))
    assert PA.get_session(t)["state"] == "waiting" and "error" not in PA.get_session(t)
    s["state"] = "processing"
    with pytest.raises(PA.HTTPException) as e:
        PA.set_scope(t, PA.ScopeIn(scope="face"))
    assert e.value.status_code == 409 and s["scope"] == "picture"
    PA.close_session(t)


def test_name_can_change_after_the_photo(monkeypatch):
    """글·사진이 한 페이지(12/17): 사진이 먼저 와도 글을 바꾸면 초상화 칸이 옮겨진 만큼 획도 옮긴다."""
    P = PA.portrait
    t = PA.create_session(PA.SessionIn(name=""))["token"]
    s = PA._sessions[t]
    lay = P.layout("")
    x, y = lay["box"][0] + 10, lay["box"][1] + 10
    s.update(state="ready", job=P._job([[[x, y, 1.0], [x + 20, y, 1.0]]], lay, "", {}))
    d = PA.set_name(t, PA.NameIn(name="홍길동"))
    job, box = d["job"], P.layout("홍길동")["box"]
    assert d["name"] == job["name"]["text"] == "홍길동" and job["total"] == 4 and job["portrait"]["box"][0] == box[0]
    assert job["portrait"]["strokes"][0][0][0] - box[0] == pytest.approx(10, abs=.02)
    for bad in ("Tom", "가나다라마바사아자"):
        with pytest.raises(PA.HTTPException) as e:
            PA.set_name(t, PA.NameIn(name=bad))
        assert e.value.status_code == 400
    s["state"] = "processing"
    with pytest.raises(PA.HTTPException) as e:
        PA.set_name(t, PA.NameIn(name="가"))
    assert e.value.status_code == 409
    PA.close_session(t)


def test_live_busy_is_not_no_face(monkeypatch):
    def busy(*a):
        raise PA.portrait.Busy
    monkeypatch.setattr(PA.portrait, "live", busy)
    with pytest.raises(PA.HTTPException) as e:
        asyncio.run(PA.live_preview(Req()))
    assert e.value.status_code == 409
    monkeypatch.setattr(PA.portrait, "live", lambda *a: None)
    assert asyncio.run(PA.live_preview(Req())).status_code == 204
