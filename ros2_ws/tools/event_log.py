"""event_log.py — 사람이 읽는 사건 기록: 무슨 일이 있었고, 원인이 무엇이고, 무엇을 하면 되는지 한 줄에.

로봇 노드가 쓴다(관리자 창이 꺼져 있어도 남는다). 관리자 '기록 > 사건' 탭이 읽는다.
파일: $HANSEOKBOT_LOG_DIR 또는 hmi/logs 의 robot_events.jsonl (한 줄 = 사건 하나, 2 MB 넘으면 .1로 넘김)
  {"time","kind": job|error|admin|system|alarm, "level": ok|info|bad, "title","cause","todo","detail"}
관찰한 값만 적는다. 원인을 모르면 cause를 비운다(짐작해서 채우지 않음).
"""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

FILE = 'robot_events.jsonl'
MAX_BYTES = 2_000_000
ALARM_LINK_S = 20.0                 # 오류 앞 이 시간 안에 온 두산 알람을 원인으로 붙임

_HOME = "관리자 운영 화면: '위로 올리기' → '홈 이동'"
# FSM 오류 번호 → (무슨 일, 할 일). 번호 뜻: docs/FSM_DESIGN.md 3절
ERRORS = {
    'E1': ('붓펜을 제대로 잡지 못함', '거치대의 붓펜이 곧게 꽂혔는지 보고 ' + _HOME),
    'E2': ('거치대에 붓펜이 없음', '붓펜을 거치대에 꽂은 뒤 ' + _HOME),
    'E3': ('로봇과 통신이 끊김 (두산 드라이버 응답 없음·랜선)', "랜선을 확인하고 관리자 운영 화면: '로봇 다시 연결' → (서보가 꺼졌으면 '서보 켜기') → '홈 이동'"),
    'E4': ('보호정지 또는 서보 꺼짐', '닿은 것을 치우고 운영 화면에서 해제한 뒤 ' + _HOME),
    'E5': ('붓을 너무 세게 누름', '종이 높이와 붓 0점을 확인한 뒤 ' + _HOME),
    'E6': ('붓펜이 빠지거나 떨어짐', "붓펜을 거치대에 꽂고 운영 화면에서 '펜 들기'"),
    'E7': ('붓펜을 거치대에 꽂지 못함', '붓펜을 손으로 받쳐 꽂은 뒤 ' + _HOME),
    'E9': ('로봇이 명령대로 움직이지 않음', '주변에 걸린 것이 없는지 보고 ' + _HOME),
    'E11': ('로봇 연결·설정 준비 실패', "내용을 확인하고 운영 화면 '로봇 다시 연결'"),
    'E14': ('붓펜 위치를 모름', "거치대에 있으면 '펜 들기', 손에 있으면 '그리퍼 닫기'"),
    'E16': ('비상정지 버튼이 눌림', "버튼을 직접 풀고 운영 화면 '서보 켜기' → " + _HOME),
    'E19': ('펜던트가 제어권을 갖고 있음', "펜던트 조작이 끝나면 운영 화면: '제어권 가져오기' → '홈 이동'"),
    'E17': ('관리자가 정지함', _HOME),
}
# 두산 알람 → 쉬운 뜻. 실제로 겪고 확인한 것만 (모르는 번호는 원문 그대로)
ALARMS = {
    1205: '모서리를 둥글릴 거리가 모자라 로봇이 이동을 거부함',
    3205: '팔이 펴지거나 꺾여 움직일 수 없는 자세(특이점)에 가까움',
    3210: '관절이 정해진 속도보다 빨리 움직임',
}
QUIET_ALARMS = {7171}               # 연결할 때마다 나오고 동작에 영향이 없던 알람 (뜻은 확인 필요) → 사건으로 남기지 않음


def default_path():
    root = Path(__file__).resolve().parents[2]
    return Path(os.environ.get('HANSEOKBOT_LOG_DIR') or root / 'hmi' / 'logs') / FILE


def alarm_text(code, msg=''):
    known = ALARMS.get(int(code or 0))
    return f'{known} (두산 알람 {code})' if known else f"두산 알람 {code}{': ' + msg if msg else ''}"


def explain(code):
    """오류 번호 → (무슨 일, 할 일). 모르는 번호면 (None, '')"""
    return ERRORS.get(code, (None, ''))


def duration(sec):
    s = int(round(max(0, sec)))
    return f'{s // 60}분 {s % 60}초' if s >= 60 else f'{s}초'


class EventLog:
    def __init__(self, path=None, warn=print):
        self.path, self.warn = Path(path or default_path()), warn
        self._lock = threading.Lock()
        self._alarm = None          # (monotonic, 글)

    def add(self, kind, level, title, cause='', todo='', detail=''):
        d = {'time': time.strftime('%Y-%m-%d %H:%M:%S'), 'kind': kind, 'level': level, 'title': title,
             'cause': cause, 'todo': todo, 'detail': detail}
        try:                        # 기록 실패가 로봇 동작을 막지 않게
            with self._lock:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                if self.path.exists() and self.path.stat().st_size > MAX_BYTES:
                    self.path.replace(self.path.with_suffix('.jsonl.1'))
                with open(self.path, 'a', encoding='utf-8') as f:
                    f.write(json.dumps(d, ensure_ascii=False) + '\n')
        except OSError as e:
            self.warn(f'사건 기록 실패: {e}')
        return d

    # ---- FSM이 부르는 것
    def record(self, r):
        """작업 기록(JobRecord): 시작·끝만 남긴다 (획마다 불림). 실패 이유는 error()가 남긴다."""
        if r.status == 'running' and r.done_strokes == 0:
            self.add('job', 'info', f"'{r.text}' 쓰기 시작", detail=f'{r.n_strokes}획')
        elif r.status == 'done':
            t = time.time() - r.started_t
            per = f' (획당 {t / r.n_strokes:.1f}초)' if r.n_strokes else ''
            self.add('job', 'ok', f"'{r.text}' 쓰기 완료", detail=f'{r.n_strokes}획, {duration(t)}{per}')
        elif r.status == 'failed':
            self.add('job', 'bad', f"'{r.text}' 쓰기 실패", detail=f'{r.done_strokes}/{r.n_strokes}획까지 씀')

    def error(self, f, at=None):
        what, todo = explain(f.code)
        where = ''
        if at and at.get('char'):
            where = f"'{at['char']}' {at['char_stroke']}/{at['char_strokes']}획을 쓰다가 "
        a, cause = self._alarm, ''
        if a and time.monotonic() - a[0] <= ALARM_LINK_S:
            cause, self._alarm = a[1], None
        self.add('error', 'bad', where + (what or f.msg or f.code), cause, todo, f'{f.code} {f.msg}'.strip())

    def alarm(self, level, code, msg):
        if code in QUIET_ALARMS or level < 2:
            return
        text = alarm_text(code, msg)
        self._alarm = (time.monotonic(), text)
        self.add('alarm', 'bad', text, detail=f'{code} {msg}'.strip())

    def admin(self, label, ok, msg):
        self.add('admin', 'ok' if ok else 'bad', f"관리자: {label} {'완료' if ok else '실패'}", detail=msg)


def read(path=None, limit=500):
    """최근 limit건 (오래된 것 → 최근 순). 깨진 줄은 건너뜀."""
    p = Path(path or default_path())
    lines = []
    for q in (p.with_suffix('.jsonl.1'), p):
        try:
            lines += q.read_text(encoding='utf-8').splitlines()
        except OSError:
            pass
    out = []
    for ln in lines[-limit:]:
        try:
            d = json.loads(ln)
        except ValueError:
            continue
        if isinstance(d, dict) and d.get('title'):
            out.append(d)
    return out
