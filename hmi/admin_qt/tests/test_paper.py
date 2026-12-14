"""A5 배치 계산이 로봇 paper_layout.py(가운데 정렬)·INTEGRATION.md 약속(최대 3줄·18칸)과 같은지"""
from admin_qt import paper


def test_layout_a5():
    L = paper.layout()
    assert (L["cols"], L["rows"], L["max"]) == (6, 3, 18)
    assert abs(L["line"] - 28.75) < 1e-9


def test_center_word_wrap():
    r = paper.arrange("사랑해요 여러분")
    # 4칸 + 반 칸 + 3칸 = 187.5 mm는 쓰기 영역 가로 170 mm를 넘음 → 띄어쓰기에서 두 줄로
    assert r["ok"] and r["lines"] == ["사랑해요", "여러분"]
    assert r["cells"][0]["x"] == 55.0                        # 4칸(100 mm) 줄의 가운데: 20 + (170 − 100) / 2
    assert len(r["cells"]) == 7                              # 띄어쓰기는 칸 목록에 없음


def test_center_one_char_is_in_middle():
    c = paper.arrange("봇")["cells"][0]
    assert abs(c["x"] + 12.5 - 105) < 1e-3                  # 가로 가운데
    assert abs(c["y"] + 1.02 * 25 / 2 - 74) < 1e-3          # 먹 높이 기준 세로 가운데


def test_overflow():
    t = "가" * 19
    assert not paper.arrange(t)["ok"]
    assert "거절" in paper.info_text(t)


def test_clean_text():
    assert paper.clean_text("  abc가 나!!   다1 ") == "가 나 다"
