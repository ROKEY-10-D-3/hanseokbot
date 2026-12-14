"""A5 배치 계산이 웹 paper.js·INTEGRATION.md 약속(6칸 × 3줄 = 18칸)과 같은지"""
from admin_qt import paper


def test_layout_a5():
    L = paper.layout()
    assert (L["cols"], L["rows"], L["max"]) == (6, 3, 18)
    assert abs(L["line"] - 28.75) < 1e-9


def test_cells_wrap_and_space():
    c = paper.cells("사랑해요 여러분")
    assert len(c) == 8                          # 띄어쓰기도 한 칸
    assert (c[4]["ch"], c[4]["row"], c[4]["col"]) == (" ", 1, 5)
    assert (c[6]["row"], c[6]["col"]) == (2, 1)  # 7번째 칸은 둘째 줄 첫 칸
    assert c[6]["x"] == 20 and abs(c[6]["y"] - 48.75) < 1e-9


def test_overflow():
    t = "가" * 19
    assert paper.cells(t)[-1]["over"]
    assert "넘침" in paper.info_text(t)


def test_clean_text():
    assert paper.clean_text("  abc가 나!!   다1 ") == "가 나 다"
