"""한석봇 서버(hmi/server.py) REST 호출 — urllib만 씀 (requests 없음)

  api = ApiClient()               # 기본 http://127.0.0.1:8000 (환경변수 HANSEOKBOT_SERVER)
  api.stats()                     # {"today": 3, "pen": {"count": 12, "reset_at": None}}

오류(연결 거부·HTTP 4xx/5xx)는 모두 ApiError(한국어 메시지)로 올린다.
"""
from __future__ import annotations

import json
import os
import socket
import urllib.error
import urllib.parse
import urllib.request

DEFAULT_BASE = "http://127.0.0.1:8000"

# 서버 값 → 화면 글자 (대시보드·기록 탭 공용)
MODE_KO = {"name": "이름", "word": "원하는 글자", "star": "K-스타", "portrait": "붓 초상화"}
RESULT_KO = {"writing": "작성 중", "done": "완료", "failed": "실패", "timeout": "시간 초과"}
REASON_KO = {"pen_drop": "붓펜 낙하", "network": "로봇 통신 끊김", "timeout": "작성 시간 초과",
             "robot_error": "로봇 오류", "robot_silent": "로봇 응답 없음", "write_failed": "작성 실패",
             "result_unknown": "결과 미확인",
             "server": "DB 서버 끊김"}


class ApiError(Exception):
    """서버 호출 실패 (메시지는 한국어, 화면에 그대로 보여도 됨)"""

    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


class ApiClient:
    def __init__(self, base: str | None = None, timeout: float = 2.0):
        self.base = (base or os.environ.get("HANSEOKBOT_SERVER") or DEFAULT_BASE).rstrip("/")
        self.timeout = timeout

    # ───────── 공통 ─────────
    def _raw(self, method: str, path: str, body=None, query: dict | None = None) -> bytes:
        url = self.base + path
        if query:
            url += "?" + urllib.parse.urlencode(query)
        data = None
        headers = {"Accept": "application/json"}
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json; charset=utf-8"
        req = urllib.request.Request(url, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            detail = ""
            try:
                j = json.loads(e.read().decode("utf-8", "replace"))
                d = j.get("detail") if isinstance(j, dict) else None
                if isinstance(d, list):      # 입력 검사 오류(422)는 목록으로 옴
                    d = "; ".join(str(x.get("msg", x)) if isinstance(x, dict) else str(x) for x in d)
                detail = str(d) if d else ""
            except Exception:
                pass
            msg = f"서버 오류 {e.code}" + (f": {detail}" if detail else f" ({method} {path})")
            raise ApiError(msg, e.code) from None
        except urllib.error.URLError as e:
            reason = e.reason
            if isinstance(reason, ConnectionRefusedError):
                raise ApiError(f"서버가 꺼져 있음 (연결 거부: {self.base})") from None
            if isinstance(reason, (socket.timeout, TimeoutError)):
                raise ApiError(f"서버 응답 없음 (시간 초과: {self.base})") from None
            raise ApiError(f"서버 연결 실패: {reason}") from None
        except (socket.timeout, TimeoutError):
            raise ApiError(f"서버 응답 없음 (시간 초과: {self.base})") from None
        except OSError as e:
            raise ApiError(f"서버 연결 실패: {e}") from None

    def _json(self, method: str, path: str, body=None, query: dict | None = None):
        raw = self._raw(method, path, body, query)
        if not raw:
            return None
        try:
            return json.loads(raw.decode("utf-8"))
        except ValueError:
            raise ApiError(f"서버 응답을 읽을 수 없음 ({path})") from None

    # ───────── 상태 ─────────
    def health(self) -> bool:
        try:
            return bool((self._json("GET", "/api/health") or {}).get("ok"))
        except ApiError:
            return False

    def stats(self) -> dict:
        return self._json("GET", "/api/stats")

    def set_recording(self, enabled: bool) -> dict:
        return self._json("PUT", "/api/recording", {"enabled": enabled})

    def pen(self) -> dict:
        return self._json("GET", "/api/pen-count")

    def reset_pen(self) -> dict:
        return self._json("POST", "/api/pen-count/reset")

    # ───────── 기록 ─────────
    def logs(self, kind: str = "write", limit: int = 2000) -> list:
        return self._json("GET", "/api/logs", query={"kind": kind, "limit": int(limit)}) or []

    def logs_csv(self) -> bytes:
        return self._raw("GET", "/api/logs.csv")

    # ───────── 추천 문구 ─────────
    def phrases(self) -> list:
        return self._json("GET", "/api/phrases") or []

    def add_phrase(self, d: dict) -> dict:
        return self._json("POST", "/api/phrases", d)

    def update_phrase(self, row_id: int, d: dict) -> dict:
        return self._json("PUT", f"/api/phrases/{int(row_id)}", d)

    def delete_phrase(self, row_id: int) -> dict:
        return self._json("DELETE", f"/api/phrases/{int(row_id)}")

    # ───────── K-스타 ─────────
    def stars(self) -> list:
        return self._json("GET", "/api/stars") or []

    def add_star(self, d: dict) -> dict:
        return self._json("POST", "/api/stars", d)

    def update_star(self, row_id: int, d: dict) -> dict:
        return self._json("PUT", f"/api/stars/{int(row_id)}", d)

    def delete_star(self, row_id: int) -> dict:
        return self._json("DELETE", f"/api/stars/{int(row_id)}")

    # ───────── 예외 글자 ─────────
    def exceptions(self) -> list:
        return self._json("GET", "/api/exceptions") or []

    def add_exception(self, ch: str) -> dict:
        return self._json("POST", "/api/exceptions", {"ch": ch})

    def delete_exception(self, row_id: int) -> dict:
        return self._json("DELETE", f"/api/exceptions/{int(row_id)}")

    # ───────── 잠금 ─────────
    def lock(self) -> dict:
        return self._json("GET", "/api/lock")

    def release_lock(self) -> dict:
        return self._json("POST", "/api/lock/release")
