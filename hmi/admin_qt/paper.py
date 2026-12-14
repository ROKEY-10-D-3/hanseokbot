"""paper.py — A5 배치 계산과 미리보기 위젯

배치 규칙은 로봇 쪽 ros2_ws/tools/paper_layout.py arrange()를 그대로 불러 쓴다 (웹 static/js/paper.js는 그걸 옮긴 것).
  - 가운데 정렬(center, 2026-12-14 채택): 띄어쓰기(어절) 단위로 줄을 나누고, 줄마다 가로 가운데, 줄 덩어리 전체를 세로 가운데.
    줄 안 띄어쓰기는 반 칸. 한 줄(6칸)보다 긴 어절은 고르게 자르고, 어절로 3줄을 넘으면 글자 단위(6칸씩)로 나눈다.
  - 로봇은 write_text.py --align center로 써야 이 미리보기와 같은 자리에 쓴다 (--align 없이 쓰면 예전 왼쪽 위부터 배치).
A5 210×148, 여백 20, 칸 25 → 6칸 × 3줄 = 최대 18칸 (띄어쓰기 포함, 입력 제한 기준).
"""
import re
import sys
from pathlib import Path

from . import config

# 저장소의 ros2_ws/tools를 import 경로에 넣는다 (hmi/admin_qt/paper.py → 저장소 루트 → ros2_ws/tools)
_TOOLS = Path(__file__).resolve().parents[2] / "ros2_ws" / "tools"
if str(_TOOLS) not in sys.path:
    sys.path.insert(0, str(_TOOLS))
import paper_layout  # noqa: E402  (로봇과 같은 배치 코드)

ALLOWED = re.compile(r"[^가-힣 ]")
ALIGN = "center"


def clean_text(text):
    """로봇이 쓸 수 있는 글자(완성형 한글·띄어쓰기)만 남기고, 앞뒤 공백 제거·연속 공백은 하나로"""
    return re.sub(r"\s+", " ", ALLOWED.sub("", text or "")).strip()


def spec(paper=None):
    """config.PAPER → paper_layout.PaperSpec"""
    p = paper or config.PAPER
    pw, ph = p["SIZE_MM"]
    return paper_layout.PaperSpec(paper_w=float(pw), paper_h=float(ph), margin=float(p["MARGIN_MM"]),
                                  cell=float(p["CELL_MM"]), line_ratio=float(p["LINE_RATIO"]),
                                  ink_bottom=float(p["INK_BOTTOM"]), space_ratio=float(p.get("SPACE_RATIO", 0.5)))


def layout(paper=None):
    s = spec(paper)
    return {"pw": s.paper_w, "ph": s.paper_h, "margin": s.margin, "cell": s.cell, "line": s.line,
            "cols": s.cols, "rows": s.rows, "max": s.max_cells}


def arrange(text, paper=None):
    """글자마다 놓일 칸 → paper_layout.arrange 결과 {lines, wrap, cells:[{ch,line,x,y,size}], ok, errors}"""
    return paper_layout.arrange(text, spec(paper), mode=ALIGN)


def info_text(text, L=None):
    """미리보기 아래 안내 문장 (웹 robot.js renderPreview와 같은 내용)"""
    L = L or layout()
    n = len(text)
    if not n:
        return (f"칸 {L['cell']:g} mm · 최대 {L['rows']}줄 · 띄어쓰기 포함 최대 {L['max']}칸. "
                "띄어쓰기 기준으로 줄을 나누고 가운데 정렬합니다 (로봇 write_text.py --align center와 같음).")
    r = arrange(text)
    lines = " · ".join(f"{i + 1}줄 「{s}」" for i, s in enumerate(r["lines"]))
    s = f"{n}칸 / 최대 {L['max']}칸 · {lines}"
    if r["wrap"] == "char":
        s += " (어절로는 3줄을 넘어 글자 단위로 나눔)"
    err = f"넘침: 최대 {L['max']}칸" if n > L["max"] else ", ".join(r["errors"])
    return s + (f" · {err} → 로봇이 거절합니다" if err else "")


# ───────── 위젯 (Qt가 있을 때만) ─────────
try:
    from PyQt5.QtCore import QPointF, QRectF, Qt
    from PyQt5.QtGui import QColor, QFont, QPainter, QPen
    from PyQt5.QtWidgets import QSizePolicy, QWidget
except ImportError:      # 테스트(배치 계산)만 돌릴 때
    QWidget = None

if QWidget is not None:
    class PaperView(QWidget):
        """A5 종이를 mm 좌표 그대로 그린다 (줄 띠·칸 번호·치수 포함 = 웹 guides 'full')"""

        def __init__(self, parent=None):
            super().__init__(parent)
            self.text = ""
            self.font_family = "Sans Serif"
            self.setMinimumSize(420, 296)
            self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

        def set_text(self, text):
            self.text = text
            self.update()

        def heightForWidth(self, w):
            L = layout()
            return int(w * L["ph"] / L["pw"])

        def paintEvent(self, _ev):
            L = layout()
            p = QPainter(self)
            p.setRenderHint(QPainter.Antialiasing)
            p.setRenderHint(QPainter.TextAntialiasing)
            # 종이를 위젯 가운데에 비율 유지로 맞춤 → 이후 좌표는 mm
            s = min(self.width() / L["pw"], self.height() / L["ph"])
            p.translate((self.width() - L["pw"] * s) / 2, (self.height() - L["ph"] * s) / 2)
            p.scale(s, s)
            p.fillRect(QRectF(0, 0, L["pw"], L["ph"]), QColor("#fbf7ee"))
            p.setPen(QPen(QColor("#c9bfa8"), 0.4))
            p.drawRect(QRectF(0, 0, L["pw"], L["ph"]))

            r = arrange(self.text)
            over = len(self.text) > L["max"] or (bool(self.text.strip()) and not r["ok"])
            m = L["margin"]
            aw, ah = L["pw"] - 2 * m, L["ph"] - 2 * m
            p.setPen(QPen(QColor("#d9534f" if over else "#b9ad92"), 0.35, Qt.DashLine))
            p.drawRect(QRectF(m, m, aw, ah))

            # 줄 높이 띠 + 가운데 세로선 (웹 guides 'full'과 같음)
            for i in range(len(r["lines"])):
                c0 = next((c for c in r["cells"] if c["line"] == i + 1), None)
                if c0:
                    p.fillRect(QRectF(m, c0["y"], aw, L["cell"]), QColor(180, 160, 120, 20))
            p.setPen(QPen(QColor("#c9b895"), 0.3, Qt.DotLine))
            p.drawLine(QPointF(L["pw"] / 2, m), QPointF(L["pw"] / 2, L["ph"] - m))

            # 글자가 놓일 칸 + 번호 (쓰는 순서)
            small = QFont(self.font_family)
            small.setPixelSize(3)
            p.setFont(small)
            for i, c in enumerate(r["cells"]):
                p.setPen(QPen(QColor("#c9b895"), 0.3, Qt.DashLine))
                p.drawRect(QRectF(c["x"], c["y"], c["size"], c["size"]))
                p.setPen(QColor("#a89d86"))
                p.drawText(QRectF(c["x"] + 0.8, c["y"] + 0.5, 8, 4), Qt.AlignLeft | Qt.AlignTop, str(i + 1))

            dim = QFont(self.font_family)
            dim.setPixelSize(4)
            p.setFont(dim)
            p.setPen(QColor("#8a806c"))
            p.drawText(QRectF(0, m - 10, L["pw"], 6), Qt.AlignCenter,
                       f"A5 {L['pw']:g}×{L['ph']:g} mm · 여백 {m:g} mm · 칸 {L['cell']:g} mm · "
                       f"줄 간격 {L['line']:g} mm · 가운데 정렬")
            p.drawText(QRectF(0, L["ph"] - m + 4, L["pw"], 6), Qt.AlignCenter,
                       f"최대 {L['rows']}줄 · 띄어쓰기 포함 최대 {L['max']}칸 · 띄어쓰기 기준 줄 나눔")

            ink = QFont(self.font_family)
            ink.setPixelSize(int(L["cell"] * 0.9))
            p.setFont(ink)
            p.setPen(QColor("#1d1a16"))
            for c in r["cells"]:
                p.drawText(QRectF(c["x"], c["y"], c["size"], c["size"]), Qt.AlignCenter, c["ch"])
            p.end()
