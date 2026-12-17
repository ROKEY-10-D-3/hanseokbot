"""콘텐츠 탭: 추천 문구 / K-스타 / 예외 글자 — 목록 보기 · 추가 · 수정 · 삭제

확인 창과 입력 창은 바꿔 끼울 수 있다 (테스트용):
  panel.confirm = lambda title, text: True
  panel.form = lambda title, fields, initial: {...} 또는 None(취소)
"""
from __future__ import annotations

from dataclasses import dataclass, field

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (QAbstractItemView, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout,
                             QHeaderView, QLabel, QLineEdit, QPushButton, QSpinBox, QTableWidget,
                             QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget)

from .api_client import ApiClient, ApiError
from .charts import MUTED, RED, TEAL
from .dashboard import ask_confirm

STAR_TAB_KO = {"idol": "아이돌", "character": "캐릭터", "drama": "드라마"}
PHRASE_KINDS = ["속담", "사자성어"]

TABLE_CSS = ("QTableWidget::item { padding: 4px 6px; }"
             "QTableWidget::item:selected { background: #d7ebe9; color: #2b2622; }")


@dataclass
class Field:
    """입력 칸 하나: kind = text | combo | int"""
    key: str
    label: str
    kind: str = "text"
    options: list = field(default_factory=list)    # combo: [(값, 보이는 글자), ...]
    placeholder: str = ""
    required: bool = False


class FormDialog(QDialog):
    """작은 입력 창"""

    def __init__(self, title: str, fields: list[Field], initial: dict | None = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(460)
        self.fields = fields
        self.widgets = {}
        lay = QVBoxLayout(self)
        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        form.setVerticalSpacing(8)
        init = initial or {}
        for f in fields:
            if f.kind == "combo":
                w = QComboBox()
                for val, text in f.options:
                    w.addItem(text, val)
                i = w.findData(init.get(f.key))
                if i >= 0:
                    w.setCurrentIndex(i)
            elif f.kind == "int":
                w = QSpinBox()
                w.setRange(0, 99999)
                w.setValue(int(init.get(f.key) or 0))
            else:
                w = QLineEdit(str(init.get(f.key) or ""))
                w.setPlaceholderText(f.placeholder)
            self.widgets[f.key] = w
            form.addRow(f.label + (" *" if f.required else ""), w)
        lay.addLayout(form)
        self.msg = QLabel("")
        self.msg.setStyleSheet(f"color: {RED}; font-size: 12px;")
        lay.addWidget(self.msg)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("저장")
        bb.button(QDialogButtonBox.Cancel).setText("취소")
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def values(self) -> dict:
        out = {}
        for f in self.fields:
            w = self.widgets[f.key]
            if f.kind == "combo":
                out[f.key] = w.currentData()
            elif f.kind == "int":
                out[f.key] = w.value()
            else:
                out[f.key] = w.text().strip()
        return out

    def _ok(self):
        v = self.values()
        miss = [f.label for f in self.fields if f.required and not str(v.get(f.key) or "").strip()]
        if miss:
            self.msg.setText("꼭 넣어야 함: " + ", ".join(miss))
            return
        self.accept()


def ask_form(title: str, fields: list[Field], initial: dict | None = None, parent=None) -> dict | None:
    """입력 창 띄우고 값 돌려줌 (취소면 None)"""
    d = FormDialog(title, fields, initial, parent)
    return d.values() if d.exec_() == QDialog.Accepted else None


@dataclass
class Spec:
    """목록 하나의 설정"""
    name: str                       # 탭 이름 / 메시지용 (예: 추천 문구)
    columns: list                   # [(키, 머리글), ...]
    fields: list                    # [Field, ...] (추가·수정 창)
    fetch: str                      # ApiClient 메서드 이름
    add: str
    update: str | None
    delete: str
    label_key: str                  # 삭제 확인에 보일 키
    show: dict = field(default_factory=dict)   # 키 → 값 표시 변환 dict


class CrudTable(QWidget):
    """표 + 추가/수정/삭제/새로고침 버튼"""

    def __init__(self, owner: "ContentPanel", spec: Spec, parent=None):
        super().__init__(parent)
        self.owner = owner
        self.spec = spec
        self.rows: list[dict] = []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 6, 0, 0)
        lay.setSpacing(8)

        bar = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("찾기 (Search)")
        self.search.setClearButtonEnabled(True)
        self.search.setMaximumWidth(260)
        self.search.textChanged.connect(self._fill)
        self.count = QLabel("")
        self.count.setStyleSheet(f"color: {MUTED}; font-size: 12px;")
        self.btn_add = QPushButton("추가")
        self.btn_add.setProperty("kind", "primary")
        self.btn_edit = QPushButton("수정")
        self.btn_del = QPushButton("삭제")
        self.btn_reload = QPushButton("새로고침")
        self.btn_add.clicked.connect(self.on_add)
        self.btn_edit.clicked.connect(self.on_edit)
        self.btn_del.clicked.connect(self.on_delete)
        self.btn_reload.clicked.connect(self.refresh)
        bar.addWidget(self.search)
        bar.addWidget(self.count)
        bar.addStretch(1)
        for b in (self.btn_add, self.btn_edit, self.btn_del, self.btn_reload):
            bar.addWidget(b)
        if not spec.update:
            self.btn_edit.hide()
        lay.addLayout(bar)

        self.table = QTableWidget(0, len(spec.columns))
        self.table.setHorizontalHeaderLabels([h for _, h in spec.columns])
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().hide()
        self.table.setWordWrap(False)
        self.table.setStyleSheet(TABLE_CSS)
        hh = self.table.horizontalHeader()
        hh.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        hh.setSectionResizeMode(QHeaderView.ResizeToContents)
        hh.setStretchLastSection(True)
        self.table.itemSelectionChanged.connect(self._sel_changed)
        if spec.update:
            self.table.itemDoubleClicked.connect(lambda *_: self.on_edit())
        lay.addWidget(self.table, 1)
        self._sel_changed()

    # ───────── 표 ─────────
    def refresh(self) -> bool:
        try:
            self.rows = list(getattr(self.owner.api, self.spec.fetch)() or [])
        except ApiError as e:
            self.owner.set_status(f"{self.spec.name} 불러오기 실패: {e}", error=True)
            return False
        self._fill()
        return True

    def visible_rows(self) -> list[dict]:
        q = self.search.text().strip().lower()
        if not q:
            return self.rows
        return [r for r in self.rows if any(q in str(r.get(k, "")).lower() for k, _ in self.spec.columns)]

    def _fill(self):
        rows = self.visible_rows()
        self.table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            for j, (k, _) in enumerate(self.spec.columns):
                v = r.get(k, "")
                v = self.spec.show.get(k, {}).get(v, v)
                it = QTableWidgetItem("" if v is None else str(v))
                if j == 0:
                    it.setData(Qt.UserRole, r.get("id"))
                self.table.setItem(i, j, it)
        self.count.setText(f"{len(rows)}개" + (f" / 전체 {len(self.rows)}" if len(rows) != len(self.rows) else ""))
        self._sel_changed()

    def selected(self) -> dict | None:
        i = self.table.currentRow()
        sel = self.table.selectionModel().selectedRows()
        if not sel or i < 0:
            return None
        rid = self.table.item(i, 0).data(Qt.UserRole)
        return next((r for r in self.rows if r.get("id") == rid), None)

    def select_id(self, rid):
        for i in range(self.table.rowCount()):
            if self.table.item(i, 0).data(Qt.UserRole) == rid:
                self.table.selectRow(i)
                return True
        return False

    def _sel_changed(self):
        on = self.selected() is not None
        self.btn_edit.setEnabled(on)
        self.btn_del.setEnabled(on)

    # ───────── 추가·수정·삭제 ─────────
    def _defaults(self) -> dict:
        d = {}
        for f in self.spec.fields:
            if f.kind == "combo" and f.options:
                d[f.key] = f.options[0][0]
            elif f.kind == "int":
                d[f.key] = (max((int(r.get(f.key) or 0) for r in self.rows), default=-1) + 1) if f.key == "sort" else 0
        return d

    def on_add(self):
        v = self.owner.form(f"{self.spec.name} 추가", self.spec.fields, self._defaults())
        if v is None:
            return False
        try:
            res = getattr(self.owner.api, self.spec.add)(v) if self.spec.add != "add_exception" \
                else self.owner.api.add_exception(v.get("ch", ""))
        except ApiError as e:
            self.owner.set_status(f"추가 실패: {e}", error=True)
            return False
        self.owner.set_status(f"{self.spec.name} 추가함: {v.get(self.spec.label_key, '')}")
        self.refresh()
        if isinstance(res, dict) and res.get("id") is not None:
            self.select_id(res["id"])
        return True

    def on_edit(self):
        r = self.selected()
        if r is None or not self.spec.update:
            return False
        v = self.owner.form(f"{self.spec.name} 수정", self.spec.fields, r)
        if v is None:
            return False
        try:
            getattr(self.owner.api, self.spec.update)(r["id"], v)
        except ApiError as e:
            self.owner.set_status(f"수정 실패: {e}", error=True)
            return False
        self.owner.set_status(f"{self.spec.name} 고침: {v.get(self.spec.label_key, '')}")
        self.refresh()
        self.select_id(r["id"])
        return True

    def on_delete(self):
        r = self.selected()
        if r is None:
            return False
        label = r.get(self.spec.label_key, "")
        if not self.owner.confirm(f"{self.spec.name} 삭제", f"'{label}'을(를) 지울까요?\n되돌릴 수 없습니다."):
            return False
        try:
            getattr(self.owner.api, self.spec.delete)(r["id"])
        except ApiError as e:
            self.owner.set_status(f"삭제 실패: {e}", error=True)
            return False
        self.owner.set_status(f"{self.spec.name} 지움: {label}")
        self.refresh()
        return True


PHRASE_SPEC = Spec(
    name="추천 문구",
    columns=[("sort", "순서"), ("text", "문구"), ("kind", "종류"), ("roman", "로마자"), ("meaning", "뜻 (영어)"),
             ("proverb", "속담"), ("proverb_en", "속담 (영어)")],
    fields=[Field("text", "문구 (한글)", required=True, placeholder="예: 행복"),
            Field("roman", "로마자", placeholder="예: haeng-bok"),
            Field("meaning", "뜻 (영어)", placeholder="예: Happiness"),
            Field("proverb", "속담·사자성어"),
            Field("proverb_en", "속담 (영어)"),
            Field("kind", "종류", "combo", [(k, k) for k in PHRASE_KINDS]),
            Field("sort", "순서", "int")],
    fetch="phrases", add="add_phrase", update="update_phrase", delete="delete_phrase", label_key="text")

STAR_SPEC = Spec(
    name="K-스타",
    columns=[("sort", "순서"), ("tab", "분류"), ("grp", "그룹·작품"), ("name_ko", "한글 이름"), ("name_en", "영어 이름")],
    fields=[Field("tab", "분류", "combo", list(STAR_TAB_KO.items())),
            Field("grp", "그룹·작품", placeholder="예: BTS"),
            Field("name_ko", "한글 이름", required=True, placeholder="예: 지민"),
            Field("name_en", "영어 이름", placeholder="예: Jimin"),
            Field("sort", "순서", "int")],
    fetch="stars", add="add_star", update="update_star", delete="delete_star", label_key="name_ko",
    show={"tab": STAR_TAB_KO})

EXC_SPEC = Spec(
    name="예외 글자",
    columns=[("ch", "글자"), ("id", "번호")],
    fields=[Field("ch", "글자 (한 글자)", required=True, placeholder="로봇이 쓸 수 없는 한 글자")],
    fetch="exceptions", add="add_exception", update=None, delete="delete_exception", label_key="ch")


class ContentPanel(QWidget):
    confirm = staticmethod(ask_confirm)
    form = staticmethod(ask_form)

    def __init__(self, api: ApiClient, parent=None):
        super().__init__(parent)
        self.api = api
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(6)
        self.tabs = QTabWidget()
        self.phrases = CrudTable(self, PHRASE_SPEC)
        self.stars = CrudTable(self, STAR_SPEC)
        self.exceptions = CrudTable(self, EXC_SPEC)
        hint = QLabel("로봇이 쓸 수 없는 글자를 한 글자씩 넣습니다. 관람객이 이 글자를 넣으면 화면에서 막습니다.")
        hint.setStyleSheet(f"color: {MUTED}; font-size: 12px;")
        hint.setWordWrap(True)
        self.exceptions.layout().insertWidget(0, hint)
        self.tabs.addTab(self.phrases, "추천 문구")
        self.tabs.addTab(self.stars, "K-스타")
        self.tabs.addTab(self.exceptions, "예외 글자")
        lay.addWidget(self.tabs, 1)
        self.status = QLabel("")
        self.status.setObjectName("status")
        self.status.setWordWrap(True)
        lay.addWidget(self.status)

    def tables(self) -> list[CrudTable]:
        return [self.phrases, self.stars, self.exceptions]

    def set_status(self, msg: str, error: bool = False):
        self.status.setText(msg)
        self.status.setStyleSheet(f"color: {RED if error else TEAL}; font-size: 13px; font-weight: 600;")

    def refresh(self) -> bool:
        ok = all([t.refresh() for t in self.tables()])
        if ok:
            self.set_status("")
        return ok
