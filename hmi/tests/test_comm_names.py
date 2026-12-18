"""웹 화면 config.js의 토픽 이름·타입이 통신 이름표(ros2_ws/tools/hmi_topics.py)와 같은지 (12/18).

브라우저는 파이썬 파일을 못 읽어서 config.js에 값을 따로 적는다. 한쪽만 바꾸면 화면과 로봇이 조용히 못 알아듣게 되므로 여기서 막는다.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "ros2_ws" / "tools"))
import hmi_topics as T  # noqa: E402

JS = (ROOT / "hmi" / "static" / "js" / "config.js").read_text(encoding="utf-8")
WEB = dict(re.findall(r"name:\s*'(/hanseokbot/[\w/]+)',\s*type:\s*'([\w/]+)'", JS))


def test_web_topics_are_in_registry_with_same_type():
    reg = {n: t for n, t in T.TOPICS.values()}
    assert WEB, "config.js에서 토픽을 못 읽음 (형식이 바뀌었으면 이 시험의 정규식도 고칠 것)"
    for name, typ in WEB.items():
        assert name in reg, f"config.js의 {name} 이 hmi_topics.py에 없음"
        assert reg[name] == typ, f"{name}: config.js {typ} ≠ hmi_topics.py {reg[name]}"


def test_web_has_every_topic_except_admin():
    want = {T.name(k) for k in T.TOPICS if k not in T.ADMIN_KEYS}
    assert want - set(WEB) == set(), f"웹이 안 쓰는 토픽: {want - set(WEB)}"


def test_admin_qt_and_fakes_use_registry():
    sys.path.insert(0, str(ROOT / "hmi"))
    from admin_qt import config as C
    assert C.TOPICS["ADMIN_CMD"] == T.name("admin_cmd") and C.TOPICS["ADMIN_SRV"] == T.srv("admin")
    assert C.STOP_SERVICE == T.SRV_STOP
    for f in ("fake_robot.py", "mock_rosbridge.py"):
        src = (ROOT / "hmi" / "tools" / f).read_text(encoding="utf-8")
        assert "import hmi_topics" in src and '"/hanseokbot/' not in src, f"{f}에 이름을 직접 적음"
