"""faults.py — 로봇 오류를 '어느 글자 몇 번째 획'으로 기록 (2026-12-15)

로봇 노드 상세 상태(/robot_detail JSON, 1초마다): {"status","text","stroke"(끝낸 획 수),"strokes","chars"(끝낸 글자 수),"error",…}
  - 노드가 오류 때 정확한 자리("char","char_index","char_stroke","char_strokes")를 보내면 그대로 씀 → exact=True
    (PR #20 요청: FIX_REQUEST_stroke_fault_detail.md)
  - 아니면 오류 직전 '쓰는 중' 상세 상태로 추정: 오류 난 획 = 끝낸 획 + 1,
    글자 안 몇 번째 획 = 글자 데이터(write_text 채택안)의 글자별 획 수로 계산 → exact=False
    (상세 상태가 1초마다라 아주 짧은 획이면 한 획 차이가 날 수 있음)
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

_TOOLS = Path(__file__).resolve().parents[2] / "ros2_ws" / "tools"
_counts_cache = {}


def stroke_counts(text: str):
    """글자별 획 수 (공백 제외 순서). 글자 데이터를 못 읽으면 None."""
    chars = [c for c in text if not c.isspace()]
    try:
        if "glyphs" not in _counts_cache:
            if str(_TOOLS) not in sys.path:
                sys.path.insert(0, str(_TOOLS))
            import write_text as WT                         # 로봇과 같은 글자 데이터(채택안)
            _counts_cache["glyphs"] = WT.load_glyphs(None)
        g = _counts_cache["glyphs"]
        def n(e):                                           # 채택안 형식: {"w","t","s": [획, …]}
            if isinstance(e, dict):
                return len(e.get("s") or e.get("strokes") or [])
            return len(e)
        return [n(g[c]) for c in chars]
    except Exception:
        return None


def locate(text: str, stroke_1based: int, counts=None):
    """전체 n번째 획 → (글자 순번 0-based, 글자, 글자 안 몇 번째 획 1-based, 그 글자 획 수). 모르면 None들."""
    chars = [c for c in text if not c.isspace()]
    counts = counts if counts is not None else stroke_counts(text)
    if not counts or len(counts) != len(chars) or stroke_1based is None:
        return None, None, None, None
    k = stroke_1based
    for i, n in enumerate(counts):
        if k <= n:
            return i, chars[i], k, n
        k -= n
    return len(chars) - 1, chars[-1], counts[-1], counts[-1]


def error_code(msg: str) -> str:
    m = (msg or "").strip().split(" ", 1)[0]
    return m if m[:1] == "E" and m[1:].isdigit() else ""


class FaultTracker:
    """상세 상태를 받아 두었다가 오류가 되면 기록용 dict를 돌려준다 (on_fault 콜백)."""

    def __init__(self, on_fault):
        self.on_fault = on_fault
        self.last_running = None       # 마지막 '쓰는 중' 상세 상태
        self.last_error = ""

    def feed(self, d: dict):
        err = (d or {}).get("error") or ""
        running = d.get("status") == "writing" or d.get("state") in ("WRITE", "PREP")
        if running and d.get("text"):
            self.last_running = dict(d)
            self.last_error = ""
            return None
        if not err:
            self.last_error = ""            # 복구됨 → 같은 오류가 다시 나면 새로 알린다
        elif err != self.last_error:
            self.last_error = err
            f = self.build(d, err)
            self.last_running = None
            self.on_fault(f)
            return f
        return None

    def build(self, d: dict, err: str) -> dict:
        base = self.last_running or {}
        out = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "code": error_code(err), "msg": err,
               "text": d.get("text") or base.get("text") or "", "char": None, "char_index": None,
               "char_stroke": None, "char_strokes": None, "stroke": None, "strokes": None, "exact": False}
        if d.get("char_stroke") is not None:                       # 노드가 정확한 자리를 보냄
            for k in ("char", "char_index", "char_stroke", "char_strokes", "stroke", "strokes"):
                out[k] = d.get(k)
            out["exact"] = True
            return out
        if base.get("text") and base.get("strokes") and int(base.get("stroke") or 0) >= int(base["strokes"]):
            out["after_write"] = True                              # 획을 다 쓴 뒤(홈 가는 중 등) 오류: 짐작하지 않음 (6차 QA)
            out["exact"] = True
            return out
        if base.get("text") and base.get("strokes"):
            n = int(base.get("stroke") or 0) + 1                    # 끝낸 획 다음 획에서 오류 (추정)
            out["stroke"], out["strokes"] = min(n, int(base["strokes"])), int(base["strokes"])
            counts = stroke_counts(base["text"])
            if counts and sum(counts) != out["strokes"]:           # 글자 데이터 획 수 ≠ 노드 계획 획 수 → 글자 안 획은 모름
                counts = None
            ci, ch, ks, kn = locate(base["text"], out["stroke"], counts) if counts else (None,) * 4
            if ch is None:                                         # 글자 데이터 없음 → 끝낸 글자 수로만
                chars = [c for c in base["text"] if not c.isspace()]
                ci = min(int(base.get("chars") or 0), len(chars) - 1) if chars else None
                ch = chars[ci] if ci is not None else None
            out.update(char=ch, char_index=ci, char_stroke=ks, char_strokes=kn)
        return out


def describe(f: dict) -> str:
    """'봇' 3/8획 (전체 3/8) — E9 … (추정)"""
    where = ""
    if f.get("after_write"):
        return (f"'{f['text']}' " if f.get("text") else "") + "쓰기 끝난 뒤 — " + (f.get("msg") or "")
    if f.get("char"):
        where = f"'{f['char']}'"
        if f.get("char_stroke"):
            where += f" {f['char_stroke']}/{f['char_strokes']}획"
        if f.get("stroke"):
            where += f" (전체 {f['stroke']}/{f['strokes']})"
    tail = "" if f.get("exact") else " (추정)"
    return (f"{where} — " if where else "") + (f.get("msg") or "") + (tail if where else "")
