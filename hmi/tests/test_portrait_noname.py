"""이름 없이 그림만: 빈 이름 세션을 받고, 초상화 칸은 종이 가운데."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import portrait
import portrait_api


def test_empty_name_session_is_centered():
    s = portrait_api.create_session(portrait_api.SessionIn(name="  "))
    portrait_api.close_session(s["token"])
    x, _, side = s["layout"]["box"]
    assert s["name"] == "" and s["layout"]["cells"] == []
    assert x + side / 2 == pytest.approx(portrait.PAPER_W / 2)


def test_bad_name_still_rejected():
    with pytest.raises(portrait_api.HTTPException):
        portrait_api.create_session(portrait_api.SessionIn(name="Tom"))
