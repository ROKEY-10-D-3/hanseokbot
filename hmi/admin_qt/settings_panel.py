"""settings_panel.py — PyQt 관리자 '작업면·설정' 탭의 옵션·오프셋 편집 (2026-12-15)

1) 글씨 옵션: ros2_ws/config/options.json (options_lib.SCHEMA 범위 안에서만). write_text.py가 기본값으로 씀
2) 붓펜 오프셋: ros2_ws/config/workspace.json의 pen_zero.offset_mm(0점), pen.length_mm(수직 잡기 길이)
   — 원래 calibrate.py가 재서 쓰는 값. 손으로 조금 맞출 때만(범위 제한), 저장 전 이전 → 새 값 확인, 이전 파일은 config/history/
저장은 '이전 → 새 값'을 보여 주고 확인을 받은 뒤에만. 로봇 노드(PR #20)는 글씨마다 다시 읽어 다음 글씨부터 적용. 붓펜 길이·예전 수직 잡기만 노드를 다시 켜야 적용.
"""
from __future__ import annotations

import sys
from pathlib import Path

from PyQt5.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QGridLayout, QGroupBox, QHBoxLayout, QLabel, QMessageBox,
                             QPushButton, QVBoxLayout, QWidget)

_TOOLS = Path(__file__).resolve().parents[2] / "ros2_ws" / "tools"
if str(_TOOLS) not in sys.path:
    sys.path.insert(0, str(_TOOLS))
import options_lib as O  # noqa: E402
import workspace_lib as W  # noqa: E402

WS_JSON = _TOOLS.parent / "config" / "workspace.json"
# 붓펜 오프셋: (경로, 최소, 최대, 소수점, 화면 이름)
PEN = {
    "pen_zero.offset_mm": (-3.0, 1.0, 2, "붓 0점 오프셋 [mm, 평면 기준]"),
    "pen.length_mm": (60.0, 130.0, 1, "붓펜 길이 (수직 잡기) [mm]"),
}


def _get(d, path):
    for k in path.split("."):
        d = (d or {}).get(k)
    return d


def _set(d, path, v):
    ks = path.split(".")
    for k in ks[:-1]:
        d = d.setdefault(k, {})
    d[ks[-1]] = v


class OptionsPanel(QWidget):
    def __init__(self, win=None, options_path=None, ws_path=None):
        super().__init__()
        self.win = win
        self.opt_path = Path(options_path or O.OPTIONS_JSON)
        self.ws_path = Path(ws_path or WS_JSON)
        self.ask = self._ask                       # 테스트에서 바꿔 끼움
        v = QVBoxLayout(self)
        v.setSpacing(10)

        box = QGroupBox("글씨 옵션 (config/options.json — write_text 기본값, 명령줄 옵션이 우선)")
        g = QGridLayout(box)
        g.setHorizontalSpacing(14)
        self.inputs = {}
        for i, (k, (kind, lo, hi, dflt, label, note)) in enumerate(O.SCHEMA.items()):
            lab = QLabel(label)
            lab.setToolTip(note)
            if kind == "bool":
                w = QCheckBox("켬")
            elif kind == "choice":                          # lo = 고를 수 있는 값 (세로획 끝처리 needle/hold/off, 12/15)
                w = QComboBox()
                w.addItems(list(lo))
            else:
                w = QDoubleSpinBox()
                w.setDecimals(2)
                w.setSingleStep(0.1)
                w.setRange(lo if kind == "float" else lo - 0.01, hi)
                if kind == "float_or_none":
                    w.setSpecialValueText("기본(비움)")     # 최솟값 아래 한 칸 = 비움(None)
            w.setToolTip(note)
            r, c = divmod(i, 2)
            g.addWidget(lab, r, c * 2)
            g.addWidget(w, r, c * 2 + 1)
            self.inputs[k] = w
        v.addWidget(box)

        pbox = QGroupBox("붓펜 오프셋 (config/workspace.json — 보통은 calibrate.py가 잼, 여기선 조금 맞출 때만)")
        pg = QGridLayout(pbox)
        self.pen_inputs = {}
        for i, (path, (lo, hi, dec, label)) in enumerate(PEN.items()):
            w = QDoubleSpinBox()
            w.setDecimals(dec)
            w.setSingleStep(0.05 if dec == 2 else 0.1)
            w.setRange(lo, hi)
            pg.addWidget(QLabel(label), i, 0)
            pg.addWidget(w, i, 1)
            self.pen_inputs[path] = w
        self.lb_pen = QLabel("")
        self.lb_pen.setProperty("class", "k")
        self.lb_pen.setWordWrap(True)
        pg.addWidget(self.lb_pen, len(PEN), 0, 1, 2)
        v.addWidget(pbox)

        row = QHBoxLayout()
        self.btn_reload = QPushButton("파일에서 다시 읽기")
        self.btn_reload.clicked.connect(self.load)
        self.btn_default = QPushButton("글씨 옵션 기본값으로")
        self.btn_default.clicked.connect(self.set_defaults)
        self.btn_save = QPushButton("저장 (확인 후)")
        self.btn_save.setProperty("kind", "primary")
        self.btn_save.clicked.connect(self.save)
        row.addWidget(self.btn_reload)
        row.addWidget(self.btn_default)
        row.addStretch(1)
        row.addWidget(self.btn_save)
        v.addLayout(row)
        self.lb_msg = QLabel("저장하면 <b>다음 글씨부터</b> 적용됩니다(로봇 노드·write_text.py 모두). 단, 붓펜 길이와 '예전 수직 잡기'는 붓펜 잡는 높이가 바뀌어 로봇 노드를 다시 켜야 적용되고, '길들이기 선 긋기'는 write_text.py에만 해당합니다(노드는 늘 그음).")
        self.lb_msg.setProperty("class", "k")
        self.lb_msg.setWordWrap(True)
        v.addWidget(self.lb_msg)
        v.addStretch(1)
        self.load()

    # ───────── 값 ─────────
    def _put(self, k, val):
        w = self.inputs[k]
        if isinstance(w, QCheckBox):
            w.setChecked(bool(val))
        elif isinstance(w, QComboBox):
            w.setCurrentText(str(val))
        elif val is None:
            w.setValue(w.minimum())
        else:
            w.setValue(float(val))

    def values(self) -> dict:
        out = {}
        for k, w in self.inputs.items():
            if isinstance(w, QCheckBox):
                out[k] = w.isChecked()
            elif isinstance(w, QComboBox):
                out[k] = w.currentText()
            elif O.SCHEMA[k][0] == "float_or_none" and w.value() <= w.minimum():
                out[k] = None
            else:
                out[k] = round(w.value(), 3)
        return out

    def pen_values(self) -> dict:
        return {p: round(w.value(), 3) for p, w in self.pen_inputs.items()}

    def load(self):
        self.cur = O.load_options(self.opt_path, warn=lambda m: None)
        for k, val in self.cur.items():
            self._put(k, val)
        self.ws = W.load(self.ws_path) if self.ws_path.exists() else {}
        self.pen_cur = {}
        for p, w in self.pen_inputs.items():
            val = _get(self.ws, p)
            w.setEnabled(val is not None)
            if val is not None:
                w.setValue(float(val))
                self.pen_cur[p] = float(val)
        pz = self.ws.get("pen_zero") or {}
        self.lb_pen.setText(f"0점 측정 {pz.get('measured', '-')}" + (" · 높이를 다시 재서 0점을 다시 재야 함(stale)" if pz.get("stale") else "")
                            + f" · 붓펜 길이 측정 {(self.ws.get('pen') or {}).get('measured', '-')}")

    def set_defaults(self):
        for k, val in O.defaults().items():
            self._put(k, val)

    # ───────── 저장 ─────────
    @staticmethod
    def _ask(title, text):
        box = QMessageBox(QMessageBox.Question, title, title)
        box.setInformativeText(text)
        yes = box.addButton("저장", QMessageBox.AcceptRole)
        box.addButton("취소", QMessageBox.RejectRole)
        box.setDefaultButton(box.buttons()[-1])
        box.exec_()
        return box.clickedButton() is yes

    def diff(self):
        new, newp = self.values(), self.pen_values()
        d_opt = {k: (self.cur.get(k), v) for k, v in new.items() if self.cur.get(k) != v}
        d_pen = {p: (self.pen_cur.get(p), v) for p, v in newp.items() if p in self.pen_cur and abs(self.pen_cur[p] - v) > 1e-9}
        return d_opt, d_pen

    def save(self):
        d_opt, d_pen = self.diff()
        if not d_opt and not d_pen:
            self.lb_msg.setText("바뀐 값이 없습니다.")
            return False
        lines = [f"{O.SCHEMA[k][4]}: {a} → {b}" for k, (a, b) in d_opt.items()]
        lines += [f"{PEN[p][3]}: {a} → {b}" for p, (a, b) in d_pen.items()]
        if not self.ask("설정을 저장할까요?", "\n".join(lines) + "\n\n이전 파일은 config/history/에 남습니다."):
            return False
        try:
            if d_opt:
                O.save_options(self.values(), path=self.opt_path, note="PyQt 관리자")
            if d_pen:
                ws = W.load(self.ws_path)
                for p, (_, b) in d_pen.items():
                    _set(ws, p, b)
                ws.setdefault("pen_zero", {})["edited_by"] = "PyQt 관리자 (손으로 맞춤)"
                W.save(self.ws_path, ws, self.ws_path.parent / "history")
        except (ValueError, OSError) as e:
            self.lb_msg.setText(f"저장 실패: {e}")
            return False
        if self.win is not None:
            self.win.add_log("info", "ok", "설정 저장: " + "; ".join(lines)[:200])
        self.lb_msg.setText("저장했습니다: " + "; ".join(lines)[:200] + " — 다음 글씨부터 적용")
        self.load()
        return True
