"""웹 static/js/paper.js arrange()가 로봇 ros2_ws/tools/paper_layout.py arrange()와 같은 배치를 내는지.

같은 문구를 두 쪽에 넣고 줄 나누기·칸 좌표를 비교한다 (파이썬은 좌표를 소수 셋째 자리로 반올림 → 허용 오차 0.001 mm).
node가 없으면 건너뛴다.  실행: cd hmi && python3 -m pytest tests/test_paper_js_matches_python.py -q
"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

HMI = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HMI.parent / "ros2_ws" / "tools"))
import paper_layout  # noqa: E402

CASES = [
    "봇", "한석봇", "대한민국만세", "사랑해 대한민국", "사랑해요 여러분", "하늘과 바람과 별과 시",
    "무궁화삼천리화려강산대한사람대한으로",          # 띄어쓰기 없는 18자 → 6+6+6
    "무궁화 삼천리 화려강산 대한사람",               # 어절 단위
    "가나다라마바사아 자차카",                       # 한 줄보다 긴 어절 → 고르게 자름
    "가 나 다 라 마 바 사 아 자",                    # 띄어쓰기 많은 문구
    "가나 다라마 바사아자 차카타파 하",
    "가나다라 마바사아 자차카타 파하거",             # 어절로 4줄 → 글자 단위(6칸씩)
    "  앞뒤   공백  ",
    "가" * 19,                                        # 넘침 (오류)
    "",                                               # 빈 문구 (오류)
]
MODES = ["center", "top_left"]

JS = r"""
const fs = require('fs');
global.window = global;
global.HS = { CONFIG: { PAPER: { SIZE_MM: [210, 148], MARGIN_MM: 25, CELL_MM: 25, LINE_RATIO: 1.15,
                                 INK_BOTTOM: 1.02, SPACE_RATIO: 0.5, ALIGN: 'center' } } };
eval(fs.readFileSync(process.argv[1], 'utf8'));
const cases = JSON.parse(fs.readFileSync(0, 'utf8'));
const out = cases.map(([t, m]) => { const r = HS.paper.arrange(t, m);
  return { lines: r.lines, wrap: r.wrap, ok: r.ok, cells: r.cells }; });
process.stdout.write(JSON.stringify(out));
"""


@pytest.fixture(scope="module")
def js_results():
    node = shutil.which("node")
    if not node:
        pytest.skip("node 없음")
    cases = [[t, m] for t in CASES for m in MODES]
    p = subprocess.run([node, "-e", JS, str(HMI / "static" / "js" / "paper.js")],
                       input=json.dumps(cases), capture_output=True, encoding="utf-8", check=True)
    return dict(zip([tuple(c) for c in cases], json.loads(p.stdout)))


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("text", CASES)
def test_same_layout(js_results, text, mode):
    py = paper_layout.arrange(text, mode=mode)
    js = js_results[(text, mode)]
    assert js["lines"] == py["lines"]
    assert js["wrap"] == py["wrap"]
    assert js["ok"] == py["ok"]
    assert len(js["cells"]) == len(py["cells"])
    for a, b in zip(js["cells"], py["cells"]):
        assert (a["ch"], a["line"]) == (b["ch"], b["line"])
        assert abs(a["x"] - b["x"]) < 1e-3 and abs(a["y"] - b["y"]) < 1e-3 and a["size"] == b["size"]
