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
    src = (root / "portrait/xdog_portrait.py").read_text(encoding="utf-8")
    assert tuple(re.findall(r'data-scope="(\w+)"', html)) == PA.portrait.SCOPES
    assert all(f"'{s}'" in src for s in PA.portrait.SCOPES if s not in PA.portrait.PRECISION)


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


@pytest.mark.parametrize("scope,mirror", [("lineart", False), ("detail", True)])
def test_precision_camera_and_phone(seen, scope, mirror):
    token = PA.create_session(PA.SessionIn(name="", scope=scope))["token"]
    asyncio.run(PA.kiosk_photo(token, Req()))
    PA._sessions[token]["state"] = "waiting"
    asyncio.run(PA.mobile_photo(PA.upload_key(), Req()))
    PA.close_session(token)
    assert seen == [dict(scope=scope, shown=False, mirror=mirror), dict(scope=scope)]


def test_lineart_uses_planner_preview_even_in_thin_mode(monkeypatch):
    p = PA.portrait
    if not p.available()[0]:
        pytest.skip("portrait dependencies not installed")
    import cv2
    import numpy as np
    image = np.zeros((250, 500, 4), np.uint8)
    image[80:82, 40:240, 3] = 255
    data = cv2.imencode(".png", image)[1].tobytes()
    monkeypatch.setattr(p, "_draw_opts", lambda: (.3, 16., None, True))
    assert p.live(data, "lineart")
    job = p.convert(data, "", scope="lineart", shown=True)
    assert "thin" not in job
    assert len(job["portrait"]["strokes"]) == 1
    assert job["preview"] == p._robot_writer().portrait_preview(job)
    assert p.rename(job, "가")["stats"]["precision"] == "lineart"
    monkeypatch.setattr(p, "robot_preview", lambda job: None)
    with pytest.raises(p.PortraitError):
        p.convert(data, "", scope="lineart")


def test_sheet_file_download_and_orientation(tmp_path, monkeypatch):
    if not PA.portrait.available()[0]:
        pytest.skip("portrait dependencies not installed")
    import cv2
    import numpy as np
    from urllib.parse import quote
    monkeypatch.setattr(PA, "JOB_DIR", tmp_path / "jobs")
    image = np.full((600, 500), 255, np.uint8)
    cv2.line(image, (50, 40), (180, 540), 0, 4)

    class File:
        headers = {"x-art-name": quote("사진.png")}

        async def body(self):
            return cv2.imencode(".png", image)[1].tobytes()

    t = PA.create_session(PA.SessionIn(name="", scope="sheet"))["token"]
    d = asyncio.run(PA.kiosk_photo(t, File()))
    assert d["state"] == "ready", d.get("error")
    assert d["source"] == "file" and d["preview_name"] == "사진_예상.png"
    assert d["job"]["stats"]["rotation"] == 90
    response = PA.download_preview(t)
    png = cv2.imdecode(np.frombuffer(response.body, np.uint8), 0)
    assert png.shape[0] > png.shape[1]
    assert quote("사진_예상.png") in response.headers["content-disposition"]
    assert not PA.JOB_DIR.exists()
    with pytest.raises(PA.HTTPException):
        PA.set_name(t, PA.NameIn(name="가"))
    PA.close_session(t)
    with pytest.raises(PA.HTTPException):
        PA.download_preview(t)
