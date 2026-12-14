"""paper.py — A5 배치 계산(순수 함수)과 미리보기 위젯

배치 규칙은 웹 static/js/paper.js, 로봇 ros2_ws/tools/write_text.py layout()·grid()와 같다.
  - 쓰기 영역 = 종이 − 여백(상하좌우 같음). 왼쪽 위 칸부터 오른쪽으로, 줄 끝에서 다음 줄 첫 칸.
  - 칸 수 = floor(영역 가로 / 칸), 줄 수 = floor((영역 세로 − 1.02 × 칸) / 줄 간격) + 1
  - 띄어쓰기도 한 칸을 비워 둔다.
A5 210×148, 여백 20, 칸 25 → 6칸 × 3줄 = 최대 18칸.
"""
import math
import re

from . import config

ALLOWED = re.compile(r"[^가-힣 ]")


def clean_text(text):
    """로봇이 쓸 수 있는 글자(완성형 한글·띄어쓰기)만 남기고, 앞뒤 공백 제거·연속 공백은 하나로"""
    return re.sub(r"\s+", " ", ALLOWED.sub("", text or "")).strip()


def layout(paper=None):
    p = paper or config.PAPER
    pw, ph = p["SIZE_MM"]
    margin, cell = p["MARGIN_MM"], p["CELL_MM"]
    line = cell * p["LINE_RATIO"]
    cols = max(0, math.floor((pw - 2 * margin) / cell + 1e-9))
    rows = max(0, math.floor((ph - 2 * margin - p["INK_BOTTOM"] * cell) / line + 1 + 1e-9))
    return {"pw": pw, "ph": ph, "margin": margin, "cell": cell, "line": line,
            "cols": cols, "rows": rows, "max": cols * rows}


def cells(text, L=None):
    """글자마다 놓일 칸 [{ch,row,col,x,y,over}] (row·col은 1부터, x·y는 칸 왼쪽 위 mm)"""
    L = L or layout()
    out = []
    for i, ch in enumerate(text or ""):
        row, col = i // L["cols"] + 1, i % L["cols"] + 1
        out.append({"ch": ch, "row": row, "col": col,
                    "x": L["margin"] + (col - 1) * L["cell"], "y": L["margin"] + (row - 1) * L["line"],
                    "over": row > L["rows"]})
    return out


def info_text(text, L=None):
    """미리보기 아래 안내 문장 (웹 robot.js renderPreview와 같은 내용)"""
    L = L or layout()
    n = len(text)
    if not n:
        return (f"칸 {L['cell']} mm · {L['cols']}칸 × {L['rows']}줄 = 최대 {L['max']}칸 (띄어쓰기 포함). "
                "왼쪽 위부터 채우고 오른쪽 남는 폭은 비워 둡니다.")
    last = cells(text, L)[-1]
    s = f"{n}칸 / 최대 {L['max']}칸 · 마지막 글자 {last['row']}줄 {last['col']}칸"
    return s + (" · 넘침: 로봇이 거절합니다" if n > L["max"] else "")


# ───────── 위젯 (Qt가 있을 때만) ─────────
try:
    from PyQt5.QtCore import QRectF, Qt
    from PyQt5.QtGui import QColor, QFont, QPainter, QPen
    from PyQt5.QtWidgets import QSizePolicy, QWidget
except ImportError:      # 테스트(배치 계산)만 돌릴 때
    QWidget = None

if QWidget is not None:
    class PaperView(QWidget):
        """A5 종이를 mm 좌표 그대로 그린다 (칸 번호·치수 포함 = 웹 guides 'full')"""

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

            over = len(self.text) > L["max"]
            m = L["margin"]
            p.setPen(QPen(QColor("#d9534f" if over else "#b9ad92"), 0.35, Qt.DashLine))
            p.drawRect(QRectF(m, m, L["pw"] - 2 * m, L["ph"] - 2 * m))

            small = QFont(self.font_family)
            small.setPixelSize(3)
            p.setFont(small)
            for r in range(L["rows"]):
                for c in range(L["cols"]):
                    x, y = m + c * L["cell"], m + r * L["line"]
                    p.setPen(QPen(QColor("#d8cdb5"), 0.3))
                    p.drawRect(QRectF(x, y, L["cell"], L["cell"]))
                    p.setPen(QColor("#a89d86"))
                    p.drawText(QRectF(x + 0.8, y + 0.5, 8, 4), Qt.AlignLeft | Qt.AlignTop, str(r * L["cols"] + c + 1))

            used = L["cols"] * L["cell"]
            spare = L["pw"] - 2 * m - used
            dim = QFont(self.font_family)
            dim.setPixelSize(4)
            p.setFont(dim)
            p.setPen(QColor("#8a806c"))
            if spare > 0.5:
                p.fillRect(QRectF(m + used, m, spare, L["ph"] - 2 * m), QColor(0, 0, 0, 12))
                p.drawText(QRectF(m + used, L["ph"] / 2 - 3, spare, 6), Qt.AlignCenter, f"빈 {round(spare)}")
            p.drawText(QRectF(0, m - 10, L["pw"], 6), Qt.AlignCenter,
                       f"A5 {L['pw']}×{L['ph']} mm · 여백 {m} mm · 칸 {L['cell']} mm · 줄 간격 {L['line']:g} mm")
            p.drawText(QRectF(0, L["ph"] - m + 4, L["pw"], 6), Qt.AlignCenter,
                       f"{L['cols']}칸 × {L['rows']}줄 = 최대 {L['max']}칸 (띄어쓰기 포함)")

            ink = QFont(self.font_family)
            ink.setPixelSize(int(L["cell"] * 0.9))
            p.setFont(ink)
            p.setPen(QColor("#1d1a16"))
            for c in cells(self.text, L):
                if c["over"] or c["ch"] == " ":
                    continue
                p.drawText(QRectF(c["x"], c["y"], L["cell"], L["cell"]), Qt.AlignCenter, c["ch"])
            p.end()
