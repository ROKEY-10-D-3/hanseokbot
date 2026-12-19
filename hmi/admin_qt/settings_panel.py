"""settings_panel.py — PyQt 관리자 '작업면·설정' 탭의 옵션·오프셋 편집 (2026-12-15)

1) 글씨 옵션: ros2_ws/config/options.json (options_lib.SCHEMA 범위 안에서만). write_text.py가 기본값으로 씀
2) 붓펜 오프셋: ros2_ws/config/workspace.json의 pen_zero.offset_mm(0점), pen.tilt.length_mm(기울여 잡은 붓펜 길이)
   — 원래 calibrate.py가 재서 쓰는 값. 손으로 조금 맞출 때만(범위 제한), 저장 전 이전 → 새 값 확인, 이전 파일은 config/history/
저장은 '이전 → 새 값'을 보여 주고 확인을 받은 뒤에만. 로봇 노드(PR #20)는 글씨마다 다시 읽어 다음 글씨부터 적용. 붓펜 길이만 노드를 다시 켜야 적용.
(12/18: 예전 수직 잡기 길이 pen.length_mm 칸은 없앰 — 거치대 기준 전체 길이로 계산에만 쓰여 화면에서 고치지 않음)
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

from PyQt5.QtCore import QEvent, QObject
from PyQt5.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QGridLayout, QGroupBox, QHBoxLayout, QLabel,
                             QPushButton, QVBoxLayout, QWidget)

_TOOLS = Path(__file__).resolve().parents[2] / "ros2_ws" / "tools"
if str(_TOOLS) not in sys.path:
    sys.path.insert(0, str(_TOOLS))
import options_lib as O  # noqa: E402
import workspace_lib as W  # noqa: E402

WS_JSON = _TOOLS.parent / "config" / "workspace.json"
# 붓펜 오프셋: (경로, 최소, 최대, 소수점, 화면 이름)
PEN = {
    "pen_zero.offset_mm": (-3.0, 2.0, 2, "붓 0점 오프셋 [mm, 평면 기준, +가 더 누름]"),     # 12/18: +1 넘는 0점도 (robot.yaml zero.end_mm 2.0)
    "pen.tilt.length_mm": (20.0, 80.0, 2, "붓펜 길이 (기울여 잡기) [mm]"),   # 유일한 잡기 (robot.yaml tilt_grip)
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


class NoWheel(QObject):
    """숫자·고르기 칸 위에서 휠을 돌려도 값이 안 바뀌고 화면만 스크롤되게 (12/16: 스크롤하다 진입 거리가 0.5 → 0.1로 바뀐 듯)."""

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.Wheel:
            ev.ignore()                                # 안 받은 것으로 → 바깥 스크롤 영역으로 넘어감
            return True
        return False


FORCE = "force_limit"                                                        # 과도한 누름 한계: 경고 문구와 함께 따로 보임
CHANGED = "background:#fff3cd; border:2px solid #d9822b; font-weight:700"   # 저장 전 바뀐 칸


class OptionsPanel(QWidget):
    def __init__(self, win=None, options_path=None, ws_path=None):
        super().__init__()
        self.win = win
        self.opt_path = Path(options_path or O.OPTIONS_JSON)
        self.ws_path = Path(ws_path or WS_JSON)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)

        box = QGroupBox("글씨 옵션 (config/options.json — write_text 기본값, 명령줄 옵션이 우선)")
        g = QGridLayout(box)
        g.setHorizontalSpacing(14)
        self.inputs = {}
        rows = [k for k in O.SCHEMA if k != FORCE]           # 힘 한계는 경고와 함께 아래 따로
        for k, (kind, lo, hi, dflt, label, note) in O.SCHEMA.items():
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
            self.inputs[k] = w
            if k == FORCE:
                force_row = (lab, w)
                continue
            r, c = divmod(rows.index(k), 2)
            g.addWidget(lab, r, c * 2)
            g.addWidget(w, r, c * 2 + 1)
        v.addWidget(box)

        fbox = QGroupBox("안전 — 붓을 너무 세게 누르면 멈춤")
        fh = QHBoxLayout(fbox)
        fh.setSpacing(14)
        for w in force_row:
            fh.addWidget(w)
        self.lb_force = QLabel("")
        self.lb_force.setWordWrap(True)
        fh.addWidget(self.lb_force, 1)
        v.addWidget(fbox)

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
        # 붓펜 종류 (12/18): 굵은·얇은 붓펜마다 길이·0점·측정표를 따로 저장해 두고 바꿔 끼움 (workspace_lib.use_pen)
        self.cb_pen = QComboBox()
        for k, name in W.PEN_TYPES.items():
            self.cb_pen.addItem(name, k)
        self.btn_pen = QPushButton("이 붓펜으로 바꾸기")
        self.btn_pen.clicked.connect(self.switch_pen)
        kind_row = QHBoxLayout()
        kind_row.addWidget(self.cb_pen)
        kind_row.addWidget(self.btn_pen)
        kind_row.addStretch(1)
        pg.addWidget(QLabel("붓펜 종류"), len(PEN), 0)
        pg.addLayout(kind_row, len(PEN), 1)
        self.lb_pen = QLabel("")
        self.lb_pen.setProperty("class", "k")
        self.lb_pen.setWordWrap(True)
        pg.addWidget(self.lb_pen, len(PEN) + 1, 0, 1, 2)
        v.addWidget(pbox)

        row = QHBoxLayout()
        self.btn_reload = QPushButton("파일에서 다시 읽기")
        self.btn_reload.clicked.connect(self.load)
        self.btn_default = QPushButton("글씨 옵션 기본값으로")
        self.btn_default.clicked.connect(self.set_defaults)
        self.btn_save = QPushButton("저장")
        self.btn_save.setProperty("kind", "primary")
        self.btn_save.clicked.connect(self.save)
        row.addWidget(self.btn_reload)
        row.addWidget(self.btn_default)
        row.addStretch(1)
        self.lb_saved = QLabel("")                  # 저장 결과는 확인 창 없이 버튼 옆에 (12/16)
        row.addWidget(self.lb_saved)
        row.addWidget(self.btn_save)
        v.addLayout(row)
        self.lb_msg = QLabel("저장하면 <b>다음 글씨부터</b> 적용됩니다(로봇 노드·write_text.py 모두). 단, 붓펜 길이는 붓펜 잡는 높이가 바뀌어 로봇 노드를 다시 켜야 적용됩니다.")
        self.lb_msg.setProperty("class", "k")
        self.lb_msg.setWordWrap(True)
        v.addWidget(self.lb_msg)
        v.addStretch(1)
        self.no_wheel = NoWheel(self)
        for w in [*self.inputs.values(), *self.pen_inputs.values()]:
            w.installEventFilter(self.no_wheel)
            sig = (w.toggled if isinstance(w, QCheckBox) else w.currentTextChanged if isinstance(w, QComboBox) else w.valueChanged)
            sig.connect(lambda *_: self.mark_changed())
        self.inputs[FORCE].valueChanged.connect(lambda *_: self.show_force())
        self.load()
        self.show_force()

    def show_force(self):
        v, base = self.inputs[FORCE].value(), O.SCHEMA[FORCE][3]
        if v > base + 1e-6:
            text, css = (f"⚠ 시험으로 정한 값({base:g} N)보다 높습니다. 붓을 세게 눌러도 늦게 멈추거나 멈추지 않아 "
                         "붓끝이 벌어지고 종이가 상할 수 있습니다. 쓰는 동안 사람이 지켜보세요."), "color:#b3261e; font-weight:700"
        elif v < base - 1e-6:
            text, css = f"시험으로 정한 값({base:g} N)보다 낮습니다. 정상으로 쓰다가도 멈출 수 있습니다.", "color:#b45f06; font-weight:700"
        else:
            text, css = f"시험으로 정한 값입니다({base:g} N). 높이면 붓끝이 상할 수 있습니다.", "color:#616161"
        self.lb_force.setText(text)
        self.lb_force.setStyleSheet(css)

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

    def load(self, *_):
        self.loading = True                        # 값을 채우는 동안은 색 표시 안 함
        try:
            self._load()
        finally:
            self.loading = False
        self.mark_changed()

    def _load(self):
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
        i = self.cb_pen.findData(W.pen_type(self.ws))
        if i >= 0:
            self.cb_pen.setCurrentIndex(i)
        pz = self.ws.get("pen_zero") or {}
        self.lb_pen.setText(f"지금 {W.PEN_TYPES[W.pen_type(self.ws)]} · 측정표 {W.lut_path(self.cfg_robot(), self.ws)} · 0점 측정 {pz.get('measured', '-')}" + (" · 높이를 다시 재서 0점을 다시 재야 함(stale)" if pz.get("stale") else "")
                            + f" · 붓펜 길이 측정 {((self.ws.get('pen') or {}).get('tilt') or {}).get('measured', '-')}")

    def mark_changed(self):
        """파일 값과 다른 칸을 색으로 (저장 전에 무엇이 바뀌는지 보이게)."""
        if self.loading:
            return
        d_opt, d_pen = self.diff()
        for changed, inputs in ((d_opt, self.inputs), (d_pen, self.pen_inputs)):
            for k, w in inputs.items():
                w.setStyleSheet(CHANGED if k in changed else "")
        n = len(d_opt) + len(d_pen)
        self.show_saved(f"바뀐 값 {n}개 · 저장 전" if n else "", "#b45f06")

    def set_defaults(self):
        for k, val in O.defaults().items():
            self._put(k, val)

    def cfg_robot(self):
        try:
            import yaml
            return yaml.safe_load((self.ws_path.parent / "robot.yaml").read_text()) or {}
        except (OSError, ValueError, ImportError):
            return {}

    def switch_pen(self):
        """붓펜 종류 바꾸기: 지금 값은 지금 종류에 남기고, 고른 종류의 길이·0점·측정표로. 노드는 다시 켜야 길이가 바뀜."""
        kind = self.cb_pen.currentData()
        try:
            ws = W.load(self.ws_path)
            if W.pen_type(ws) == kind:
                self.show_saved(f"이미 {W.PEN_TYPES[kind]}입니다", "#757575")
                return False
            msgs = W.use_pen(ws, kind)
            W.save(self.ws_path, ws, self.ws_path.parent / "history")
        except (ValueError, OSError) as e:
            self.show_saved("바꾸기 실패", "#c62828")
            self.lb_msg.setText(f"붓펜 종류 바꾸기 실패: {e}")
            return False
        if self.win is not None:
            self.win.add_log("info", "ok", "붓펜 종류: " + " · ".join(msgs)[:200])
        self.lb_msg.setText(" · ".join(msgs) + " — 로봇 노드를 다시 켜야 붓펜 길이가 적용됩니다")
        self.load()
        self.show_saved(f"✓ {W.PEN_TYPES[kind]}로 바꿈 {time.strftime('%H:%M:%S')}")
        return True

    # ───────── 저장 ─────────
    def show_saved(self, text, color="#2e7d32"):
        self.lb_saved.setText(text)
        self.lb_saved.setStyleSheet(f"color:{color}; font-weight:700")

    def diff(self):
        new, newp = self.values(), self.pen_values()
        d_opt = {k: (self.cur.get(k), v) for k, v in new.items() if self.cur.get(k) != v}
        d_pen = {p: (self.pen_cur.get(p), v) for p, v in newp.items() if p in self.pen_cur and abs(self.pen_cur[p] - v) > 1e-9}
        return d_opt, d_pen

    def save(self):
        d_opt, d_pen = self.diff()
        if not d_opt and not d_pen:
            self.show_saved("바뀐 값이 없습니다", "#757575")
            return False
        lines = [f"{O.SCHEMA[k][4]}: {a} → {b}" for k, (a, b) in d_opt.items()]
        lines += [f"{PEN[p][3]}: {a} → {b}" for p, (a, b) in d_pen.items()]
        try:
            if d_opt:
                # 바뀐 값만 지금 파일 위에 (창을 연 뒤 파일이 바뀌었어도 예전 값으로 덮지 않게)
                opts = {**O.load_options(self.opt_path, warn=lambda m: None), **{k: b for k, (_, b) in d_opt.items()}}
                O.save_options(opts, path=self.opt_path, note="PyQt 관리자")
            if d_pen:
                ws = W.load(self.ws_path)
                for p, (_, b) in d_pen.items():
                    _set(ws, p, b)
                pz = ws.setdefault("pen_zero", {})
                pz["edited_by"] = "PyQt 관리자 (손으로 맞춤)"
                if "pen_zero.offset_mm" in d_pen and pz.get("max_depth_mm") is not None:
                    # 가장 깊은 누름(평면 기준)도 0점을 따라 (calibrate.save_zero와 같게, 12/18 검토)
                    pz["max_press_mm"] = round(float(pz["offset_mm"]) + float(pz["max_depth_mm"]), 3)
                W.save(self.ws_path, ws, self.ws_path.parent / "history")
        except (ValueError, OSError) as e:
            self.show_saved("저장 실패", "#c62828")
            self.lb_msg.setText(f"저장 실패: {e}")
            return False
        if self.win is not None:
            self.win.add_log("info", "ok", "설정 저장: " + "; ".join(lines)[:200])
        self.lb_msg.setText("저장한 값: " + "; ".join(lines)[:200] + " — 다음 글씨부터 적용")
        self.load()
        self.show_saved(f"✓ 저장되었습니다 {time.strftime('%H:%M:%S')}")
        return True
