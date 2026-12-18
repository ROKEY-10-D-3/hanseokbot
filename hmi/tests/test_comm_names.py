"""통신 이름은 ros2_ws/tools/hmi_topics.py 한 곳 (12/18). 웹은 이름을 모르고, 서버·관리자 창·가짜 로봇은 가져다 쓴다."""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "ros2_ws" / "tools"))
import hmi_topics as T  # noqa: E402

JS = (ROOT / "hmi" / "static" / "js").glob("*.js")


def test_web_has_no_ros_names():
    """12/18부터 브라우저는 서버 게이트웨이(/ws/robot)와만 말한다 → 웹 코드에 ROS 이름이 있으면 두 곳 관리가 된 것."""
    for f in JS:
        src = f.read_text(encoding="utf-8")
        assert "/hanseokbot/" not in src and "/dsr01/" not in src, f.name


def test_gateway_uses_registry():
    src = (ROOT / "hmi" / "ros_gateway.py").read_text(encoding="utf-8")
    assert "import hmi_topics" in src and "'/hanseokbot/" not in src and '"/hanseokbot/' not in src


def test_admin_qt_and_fakes_use_registry():
    sys.path.insert(0, str(ROOT / "hmi"))
    from admin_qt import config as C
    assert C.TOPICS["ADMIN_CMD"] == T.name("admin_cmd") and C.TOPICS["ADMIN_SRV"] == T.srv("admin")
    assert C.STOP_SERVICE == T.SRV_STOP
    for f in ("fake_robot.py",):
        src = (ROOT / "hmi" / "tools" / f).read_text(encoding="utf-8")
        assert "import hmi_topics" in src and '"/hanseokbot/' not in src, f"{f}에 이름을 직접 적음"
