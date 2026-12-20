"""붓 초상화 작업 파일: '이대로 그리기'를 누른 사진만 hmi/portraits/에 남는다 (12/15 QA B12).
다시 찍기·중간에 그만둔 사진의 얼굴 선화가 파일로 쌓이지 않게."""
import asyncio
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
pytest.importorskip("fastapi")
import portrait_api as PA  # noqa: E402


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(PA, "JOB_DIR", tmp_path)
    monkeypatch.setattr(PA.portrait, "convert", lambda data, name, **kw: {"version": 1, "name": {"text": name}, "total": 3})
    s = {"token": "tok123", "name": "홍길동", "created": time.time(), "state": "waiting", "job": None, "error": None}
    PA._sessions["tok123"] = s
    yield tmp_path, s
    PA._sessions.pop("tok123", None)


def test_convert_does_not_write_file(env):
    d, s = env
    PA._process(s, b"jpeg", "webcam")
    PA._process(s, b"jpeg2", "phone")             # 다시 올림
    assert s["state"] == "ready"
    assert list(d.iterdir()) == []


def test_draw_writes_one_file(env):
    d, s = env
    PA._process(s, b"jpeg", "webcam")
    r1 = PA.start_draw("tok123")
    r2 = PA.start_draw("tok123")                  # 두 번 눌러도 파일은 하나
    files = list(d.iterdir())
    assert len(files) == 1 and files[0].suffix == ".json" and r1["file"] == r2["file"] == str(files[0])


def test_draw_before_photo_is_rejected(env):
    with pytest.raises(PA.HTTPException) as e:
        PA.start_draw("tok123")
    assert e.value.status_code == 409


def test_webcam_photo_keeps_shown_frame_and_mirror(monkeypatch):      # 12/16: 미리보기에 보인 그림 그대로, 휴대폰 사진은 그대로
    seen = []
    monkeypatch.setattr(PA.portrait, "convert", lambda data, name, **kw: seen.append(kw) or {"version": 1, "total": 1})
    s = {"token": "t", "name": "가", "created": time.time(), "state": "waiting", "job": None, "error": None}
    monkeypatch.setitem(PA._sessions, "t", s)

    class Req:
        async def body(self):
            return b"x"
    assert asyncio.run(PA.kiosk_photo("t", Req(), shown=True))["state"] == "ready"
    asyncio.run(PA.kiosk_photo("t", Req()))
    PA._process(s, b"x", "phone")
    assert seen == [{"shown": True, "mirror": True, "scope": "face"}, {"shown": False, "mirror": True, "scope": "face"}, {"scope": "face"}]


def test_thin_lines_stay_on_the_confirm_screen(monkeypatch):      # 12/17: 「붓보다 가는 선도 그리기」
    import portrait as P
    P._draw_opts()  # options_lib 경로 등록
    import options_lib as O
    base = O.load_options()
    monkeypatch.setattr(O, "load_options", lambda *a, **k: {**base, "portrait_thin": True, "portrait_min_mm": .7})
    assert P._draw_opts()[0] == P.THIN_MM and P._draw_opts()[3]
    lay = P.layout("신")
    x, y = lay["box"][0] + 20, lay["box"][1] + 20
    line = [[x, y, .3], [x + 10, y, .3], [x + 20, y, .3]]
    job = P._job([line], lay, "신", {}, True)
    assert "preview" in job and [p[2] for p in job["preview"][0][0]] and min(p[2] for p in job["preview"][0][0]) > 0
    assert P.rename(job, "김신")["thin"]                           # 글만 바꿔도 그대로
    monkeypatch.setattr(O, "load_options", lambda *a, **k: {**base, "portrait_thin": False, "portrait_min_mm": .7})
    assert P._draw_opts()[0] == .7 and "thin" not in P._job([line], lay, "신", {})
