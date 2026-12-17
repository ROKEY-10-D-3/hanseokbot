"""웹(JS)과 관리자 창(Python)에 따로 적힌 값이 같은지. 한쪽만 바꾸면 여기서 걸린다."""
import re
from pathlib import Path

import labels
from admin_qt import config

JS = Path(__file__).resolve().parents[1] / "static" / "js"


def test_lock_reasons():
    src = (JS / "lock.js").read_text(encoding="utf-8")
    block = src[src.index("const REASONS = {"):]
    web = dict(re.findall(r"^\s+(\w+):\s*\{ ko: '([^']+)'", block[:block.index("};")], re.M))
    assert web == labels.REASON_KO


def test_topics_and_thresholds():
    src = (JS / "config.js").read_text(encoding="utf-8")
    web = dict(re.findall(r"^\s+(\w+):\s*\{ name: '([^']+)'", src, re.M))
    both = web.keys() & config.TOPICS.keys()
    assert len(both) >= 5 and all(web[k] == config.TOPICS[k] for k in both)
    assert int(re.search(r"ROBOT_STATUS_STALE_MS: (\d+)", src)[1]) == config.STATUS_STALE_S * 1000
    x = re.search(r"PEN_REPLACE_X: (\w+)", src)[1]
    assert (None if x == "null" else int(x)) == config.PEN_REPLACE_AT
