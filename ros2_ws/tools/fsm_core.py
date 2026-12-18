"""fsm_core.py — 한석봇 주문 처리 상태 기계(FSM) 코어. 순수 파이썬, ROS·두산 래퍼를 import하지 않는다.

설계 원본: docs/FSM_DESIGN.md (상태표 2절, 예외 3절, 공통 규칙 4절, 6절 스레드 구조, 7절 1단계).
HMI 규약: hmi/INTEGRATION.md §2·§2-1, 기준 동작: hmi/tools/fake_robot.py.

구조
  - 로봇 동작은 RobotIO(주입)로만 한다. 실제 로봇(3단계), 가짜 로봇(pytest·화면 시험) 둘 다 이 모양을 따른다.
  - HMI로 나가는 신호는 Outputs(주입)로만 한다. ROS 노드는 이걸 토픽 발행으로 잇는다.
  - 스레드 규칙 (FSM_DESIGN 6절)
      실행기 스레드: submit_text / submit_admin / heartbeat 만 부른다. 바로 반환한다(큐에 넣기만).
      FSM 스레드   : run_forever / run_once. RobotIO 호출은 이 스레드에서만 한다.
      감시 스레드  : raise_fault 로 "멈춰야 함" 깃발만 세운다.
    stop / pause / resume 명령은 깃발로 들어가고, FSM 스레드가 checkpoint()에서 보고 처리한다.
    RobotIO의 긴 동작(획 쓰기, 집기 등)은 폴링 사이사이 checkpoint()를 불러야 정지·일시정지가 먹는다.

HMI robot_status 대응 (INTEGRATION 1-2, 인계 문서 3절)
  idle = IDLE · writing = CHECK~DONE, PAUSED · busy = MAINT(관리자 동작) · error = ERROR, RECOVER · INIT = 안 보냄
"""
from __future__ import annotations

import enum
import queue
import re
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Optional, Protocol


class State(str, enum.Enum):
    INIT = 'INIT'
    IDLE = 'IDLE'
    CHECK = 'CHECK'
    PICK = 'PICK'
    PREP = 'PREP'
    WRITE = 'WRITE'
    PLACE = 'PLACE'
    DONE = 'DONE'
    PAUSED = 'PAUSED'
    ERROR = 'ERROR'
    RECOVER = 'RECOVER'
    MAINT = 'MAINT'


WRITING_STATES = {State.CHECK, State.PICK, State.PREP, State.WRITE, State.PLACE, State.DONE, State.PAUSED}


def hmi_status(state: State) -> Optional[str]:
    """INIT은 아무것도 보내지 않는다 (FSM_DESIGN 2절 '—'). INIT 실패는 ERROR로 가서 error."""
    if state == State.INIT:
        return None
    if state == State.IDLE:
        return 'idle'
    if state in WRITING_STATES:
        return 'writing'
    if state == State.MAINT:
        return 'busy'
    return 'error'


# 관리자 명령 (INTEGRATION §2-1). 움직이는 명령은 IDLE·ERROR에서만 받고, 제어 명령은 언제나 받는다.
MOTION_CMDS = ('home', 'lift', 'pen_pick', 'pen_place', 'grip_open', 'grip_close', 'reconnect',
               'authority_take', 'authority_give')
CONTROL_CMDS = ('pause', 'resume', 'stop')


class PenAt(str, enum.Enum):
    HOLDER = 'holder'
    HAND = 'hand'
    UNKNOWN = 'unknown'


# ---------------------------------------------------------------- 예외

class Reject(Exception):
    """주문 거절 (E10·E12). 움직이지 않는다."""


class RobotFault(Exception):
    """작업을 멈춰야 하는 예외. code는 FSM_DESIGN 3절 번호(E1~E17).

    can_move: 이 예외 뒤 붓 들기를 해도 되는지. 보호정지·비상정지(E4·E16)는 False (공통 규칙 1·2).
    """

    def __init__(self, code: str, msg: str = '', can_move: bool = True):
        super().__init__(f'{code} {msg}'.strip())
        self.code = code
        self.msg = msg
        self.can_move = can_move


class GraspFailed(RobotFault):
    def __init__(self, msg='파지 실패'):
        super().__init__('E1', msg)


class NoPen(RobotFault):
    def __init__(self, msg='거치대에 붓펜 없음'):
        super().__init__('E2', msg)


class CommLost(RobotFault):
    def __init__(self, msg='로봇 통신 끊김'):
        super().__init__('E3', msg)


class PlaceFailed(RobotFault):
    def __init__(self, msg='꽂기 실패'):
        super().__init__('E7', msg)


class StopRequested(RobotFault):
    """관리자 정지(E17). 남은 순서를 버리고 ERROR. 스스로 다시 움직이지 않는다."""

    def __init__(self, msg='관리자 정지'):
        super().__init__('E17', msg, can_move=False)


# ---------------------------------------------------------------- 주입하는 것

@dataclass
class Plan:
    """경로 계산 결과를 진행률 단위로 묶은 것. strokes 안의 값은 RobotIO가 해석한다(코어는 모름).
    글씨: 묶음 = 글자(공백 제외), 진행률 = 끝낸 글자 수. 붓 초상화(12/15): 묶음 = 초상화 획·이름 글자,
    진행률 = marks (draw_portrait.plan의 progress 숫자, 끝 = job total)."""
    text: str
    chars: list  # [(이름, [stroke, ...]), ...]  쓰는 순서
    marks: Optional[list] = None   # 묶음마다 끝나면 보낼 진행률. None이면 1, 2, … (글씨)
    kind: str = 'text'             # 'text' / 'portrait'

    @property
    def n_strokes(self):
        return sum(len(s) for _, s in self.chars)

    def mark(self, i):
        """i번째(0부터) 묶음을 끝냈을 때 보낼 진행률"""
        return self.marks[i] if self.marks else i + 1

    @property
    def total(self):
        return self.marks[-1] if self.marks else len(self.chars)


class RobotIO(Protocol):
    """로봇 동작. 모든 메서드는 FSM 스레드에서만 불린다. 실패는 RobotFault로 알린다.

    check 인자: 긴 동작 안에서 폴링할 때마다 불러야 하는 함수(정지·일시정지·감시 깃발 확인, 걸리면 예외).
    """

    def connect(self) -> None: ...
    def pen_in_hand(self) -> Optional[bool]: ...        # 그리퍼 폭으로 판단. 모르면 None
    def plan(self, text: str) -> Plan: ...              # 경로 계산·안전 범위 검사. 못 쓰면 Reject
    def plan_portrait(self, job: dict) -> Plan: ...     # 붓 초상화 (draw_portrait.plan). 못 그리면 Reject
    def pick(self, check) -> None: ...                  # GraspFailed / NoPen
    def warmup(self, check) -> None: ...                # 길들이기 선
    def write_stroke(self, stroke, check) -> None: ...  # 들기·이동·내리기·스플라인·들기. 끝나면 로봇 상태 확인
    def place(self, check) -> str: ...                  # 결과 msg (바닥 판정값). PlaceFailed
    def home(self, check) -> None: ...                  # 붓이 닿아 있으면 먼저 든다
    def lift(self, mm: float, check) -> None: ...
    def grip(self, close: bool) -> None: ...
    def lift_if_touching(self) -> None: ...             # 예외 뒤 첫 동작 (can_move일 때만 불림)
    def stop_motion(self) -> None: ...                  # motion/move_stop (stop_mode 1)
    def pause_motion(self) -> None: ...                 # motion/move_pause
    def resume_motion(self) -> None: ...                # motion/move_resume
    def wait_reconnect(self, timeout_s: float) -> bool: ...


@dataclass
class Outputs:
    """HMI로 나가는 신호. ROS 노드가 토픽 발행으로 연결한다. 기본값은 아무것도 안 함."""
    status: Callable[[str], None] = lambda s: None
    progress: Callable[[int], None] = lambda n: None
    done: Callable[[bool], None] = lambda ok: None
    pen_dropped: Callable[[bool], None] = lambda v: None
    admin_result: Callable[[Any, str, bool, str], None] = lambda cid, cmd, ok, msg: None
    reject: Optional[Callable[[str], None]] = None      # 거절 전용 신호 /write_rejected (2026-12-14). 없으면 done(False)
    detail: Optional[Callable[[dict], None]] = None     # 상세 상태 /robot_detail (상태 이름·획 k/N·예외 번호)
    log: Callable[[str], None] = lambda m: None
    error: Callable[[Any, Optional[dict]], None] = lambda f, at: None   # 오류 한 건 (RobotFault, 쓰던 획 자리) → 사건 기록


@dataclass
class Config:
    max_cells: int = 18                 # 띄어쓰기 포함 (layout.json max_cells)
    glyphs: Optional[set] = None        # 쓸 수 있는 글자. None이면 글자 검사는 RobotIO.plan에 맡김
    place_after_job: bool = True        # 쓸 때마다 뽑고 꽂기 (12/15 사용자 결정, 12/13 '쥔 채 홈 대기'를 바꿈)
    warmup_every_job: bool = True       # PREP에서 길들이기 선
    reconnect_timeout_s: float = 30.0   # PAUSED → ERROR [기준 확인 필요]
    dry_after_s: float = 60.0           # 이보다 오래 멈췄으면 이어 쓰기 전에 길들이기 선 [기준 확인 필요]
    lift_mm: float = 100.0              # 관리자 '위로 올리기'
    idle_check_s: float = 1.0           # 쉬는 동안 로봇 상태(비상정지·보호정지·응답 없음)를 보는 간격 (12/16)


@dataclass
class JobRecord:
    """작업 기록 (FSM_DESIGN 2절). 매 획 끝에 갱신. 저장은 on_record 콜백(파일 등)이 한다."""
    job_id: int
    text: str
    n_strokes: int = 0
    done_strokes: int = 0               # 끝낸 획 수 = 다시 시작할 획 번호(0부터)
    done_chars: int = 0
    pen_at: str = PenAt.UNKNOWN.value
    last_ink_t: float = 0.0
    started_t: float = field(default_factory=time.time)
    status: str = 'running'             # running / done / failed


# ---------------------------------------------------------------- 글자 검사

_HANGUL = re.compile(r'^[가-힣 ]*$')


def normalize(text: str) -> str:
    """HMI와 같은 정리: 앞뒤 공백 제거, 연속 공백 하나로."""
    return re.sub(r'\s+', ' ', (text or '').strip())


def validate(text: str, cfg: Config) -> str:
    t = normalize(text)
    if not t:
        raise Reject('빈 문구')
    if not _HANGUL.match(t):
        bad = ''.join(sorted({c for c in t if not _HANGUL.match(c)}))
        raise Reject(f'쓸 수 없는 문자 {bad!r} (완성형 한글·띄어쓰기만)')
    if len(t) > cfg.max_cells:
        raise Reject(f'칸 초과 {len(t)}/{cfg.max_cells}')
    if cfg.glyphs is not None:
        miss = ''.join(dict.fromkeys(c for c in t if c != ' ' and c not in cfg.glyphs))
        if miss:
            raise Reject(f'글자 데이터 없음 {miss}')
    return t


# ---------------------------------------------------------------- FSM

@dataclass
class _Job:
    kind: str           # 'text' / 'portrait' / 'admin'
    text: str = ''
    job: Any = None     # 붓 초상화 작업 (JSON dict)
    cid: Any = None
    cmd: str = ''


class HanseokFSM:
    def __init__(self, io: RobotIO, out: Outputs, cfg: Optional[Config] = None,
                 on_record: Optional[Callable[[JobRecord], None]] = None, clock=time.monotonic):
        self.io = io
        self.out = out
        self.cfg = cfg or Config()
        self.on_record = on_record or (lambda r: None)
        self.clock = clock
        self._lock = threading.RLock()
        self._jobs: 'queue.Queue[_Job]' = queue.Queue()
        self._state = State.INIT
        self._busy_kind: Optional[str] = None   # 큐에 넣었거나 실행 중인 일: 'text' / 'admin' (실행기 스레드의 거절 판단용)
        self._stop = threading.Event()
        self._pause = threading.Event()
        self._pause_req = None          # 일시정지 결과를 보낼 id
        self._stop_cid = None
        self._resume_req = None
        self._fault: Optional[RobotFault] = None   # 감시 스레드 깃발
        self.pen_at = PenAt.UNKNOWN
        self.pen_dropped = False
        self.error_msg = ''
        self.record: Optional[JobRecord] = None
        self._at = self._fault_at = None    # 쓰는 획 자리 / 오류 난 획 자리 (robot_detail)
        self._job_seq = 0
        self._last_ink = 0.0
        self._idle_t = float('-inf')

    # ------------------------------------------------ 상태
    @property
    def state(self) -> State:
        return self._state

    def _set(self, s: State, why: str = ''):
        with self._lock:
            old, self._state = self._state, s
        if old != s:
            self.out.log(f'{old.value} → {s.value}' + (f' ({why})' if why else ''))
        self._detail()                  # 상세(오류 이유)를 먼저: 화면이 'error'를 받는 순간 이유를 알고 잠금 문구를 고름 (12/16)
        if hmi_status(s):
            self.out.status(hmi_status(s))

    def detail(self) -> dict:
        r = self.record
        running = r is not None and r.status == 'running'
        return {'state': self._state.value, 'status': hmi_status(self._state), 'pen': self.pen_at.value,
                'error': self.error_msg, 'text': r.text if running else '',
                'stroke': r.done_strokes if running else 0, 'strokes': r.n_strokes if running else 0,
                'chars': r.done_chars if running else 0, 'paused': self._pause.is_set(),
                **(self._char_progress(r.done_strokes) if running else {}),
                **(self._fault_at if self._fault_at and self._state in (State.ERROR, State.RECOVER) else {})}

    def _char_progress(self, done):
        """쓰는 중인 글자와 그 글자 안에서 끝낸 획 수 (관람객 화면이 획마다 채우게, 12/15 사용자 요청).
        → {'cur_char': 글자 순서(0부터, 공백 뺀), 'cur_char_stroke': 이 글자에서 끝낸 획, 'cur_char_strokes': 이 글자 획 수}"""
        start = 0
        for ci, n in enumerate(getattr(self, '_char_strokes', None) or ()):
            if done < start + n:
                return {'cur_char': ci, 'cur_char_stroke': done - start, 'cur_char_strokes': n}
            start += n
        return {}

    def _detail(self):
        if self.out.detail is not None:
            self.out.detail(self.detail())

    def heartbeat(self):
        """1초마다 (실행기 스레드). 상태를 다시 보내고, 붓펜 낙하 중이면 낙하도 계속 보낸다 (INTEGRATION 약속 6·7).
        ⚠ 화면은 상태가 5초 안 오면 잠근다(config.js ROBOT_STATUS_STALE_MS). 그래서 여기서는
          - 잠금(_lock)을 잡지 않는다: FSM 스레드가 로봇 동작으로 오래 막혀 있어도 바로 끝나야 함
          - 상태를 맨 먼저 보내고, 상세·낙하가 실패해도 예외를 밖으로 내지 않는다 (실행기가 죽으면 발행이 멈춤)
        시험: tests/test_hanseokbot_node.py test_status_period_*, test_heartbeat_*"""
        st = hmi_status(self._state)
        if st:
            self.out.status(st)
        for part in (self._detail, self._pen_beat):
            try:
                part()
            except Exception as e:  # noqa: BLE001
                self.out.log(f'heartbeat 일부 실패 (상태는 보냄): {e!r}')

    def _pen_beat(self):
        if self.pen_dropped:
            self.out.pen_dropped(True)

    # ------------------------------------------------ 실행기 스레드에서 부르는 것
    def submit_text(self, text: str):
        with self._lock:
            st, kind = self._state, self._busy_kind
            if kind is None and st == State.IDLE:
                self._busy_kind = 'text'
                self._jobs.put(_Job('text', text=text))
                return True                 # 받음 (서비스·Action이 이 값으로 자기 주문인지 안다, 12/18)
        if st == State.MAINT or kind == 'admin':
            self.out.log(f'관리자 동작 중 쓰기 거절: {text!r}')     # 거절 규칙 3 (QA P1)
            self._reject('관리자 동작 중')
            return False
        if st in WRITING_STATES or kind == 'text':
            self.out.log(f'쓰는 중 새 주문 무시: {text!r}')          # E10: 화면은 write_done 전에 다시 안 보냄
            return False
        self.out.log(f'{st.value}에서 쓰기 거절: {text!r}')
        self._reject(f'{st.value} 상태')
        return False

    def submit_portrait(self, job):
        """붓 초상화 (12/15, /hanseokbot/draw_portrait). 받는 규칙은 글씨와 같다 (한 번에 하나, 관리자 동작 중 거절)."""
        name = (job or {}).get('name', {}).get('text', '') if isinstance(job, dict) else ''
        with self._lock:
            st, kind = self._state, self._busy_kind
            if kind is None and st == State.IDLE:
                self._busy_kind = 'text'
                self._jobs.put(_Job('portrait', text=name, job=job))
                return True                 # 받음 (서비스·Action이 이 값으로 자기 주문인지 안다, 12/18)
        if st == State.MAINT or kind == 'admin':
            self.out.log(f'관리자 동작 중 초상화 거절: {name!r}')
            self._reject('관리자 동작 중')
            return False
        if st in WRITING_STATES or kind == 'text':
            self.out.log(f'쓰는 중 새 초상화 무시: {name!r}')
            return False
        self.out.log(f'{st.value}에서 초상화 거절: {name!r}')
        self._reject(f'{st.value} 상태')
        return False

    def submit_admin(self, cid, cmd: str):
        if cmd == 'stop':
            return self._req_stop(cid)
        if cmd == 'pause':
            return self._req_pause(cid)
        if cmd == 'resume':
            return self._req_resume(cid)
        if cmd not in MOTION_CMDS:
            return self.out.admin_result(cid, cmd, False, f'모르는 명령 {cmd}')
        if cmd == 'reconnect' and self._state != State.ERROR:
            return self.out.admin_result(cid, cmd, False, '로봇이 정상이라 다시 연결할 필요 없음 (오류 상태에서만)'
                                         if self._state == State.IDLE else '작업 중')
        if cmd == 'authority_give' and self._state != State.IDLE:
            return self.out.admin_result(cid, cmd, False, '대기 중일 때만 펜던트에 넘길 수 있음')
        with self._lock:
            st, kind = self._state, self._busy_kind
            # 점검 잠금(ERROR) 중에도 조작 버튼은 켜져 있다 (거절 규칙 6)
            if kind is None and st in (State.IDLE, State.ERROR, State.RECOVER):
                self._busy_kind = 'admin'
                self._jobs.put(_Job('admin', cid=cid, cmd=cmd))
                return
        self.out.admin_result(cid, cmd, False, '준비 중' if st == State.INIT else '작업 중')

    def raise_fault(self, fault: RobotFault):
        """감시 스레드: 깃발만 세운다. 일이 없으면 FSM 스레드가 다음 run_once에서 처리."""
        with self._lock:
            if self._fault is None:
                self._fault = fault
        self._jobs.put(_Job('fault'))

    def _req_stop(self, cid):
        with self._lock:
            running = self._busy_kind is not None or self._state in WRITING_STATES or self._state == State.MAINT
        if not running:
            return self.out.admin_result(cid, 'stop', True, '멈출 동작 없음')
        self._stop_cid = cid
        self._stop.set()
        self._pause.clear()

    def _req_pause(self, cid):
        with self._lock:
            running = self._busy_kind is not None or self._state in WRITING_STATES or self._state == State.MAINT
        if not running:
            return self.out.admin_result(cid, 'pause', False, '멈출 동작 없음')
        if self._pause.is_set():
            return self.out.admin_result(cid, 'pause', True, '이미 일시정지')
        self._pause_req = cid
        self._pause.set()

    def _req_resume(self, cid):
        if not self._pause.is_set():
            return self.out.admin_result(cid, 'resume', False, '일시정지 상태 아님')
        self._resume_req = cid
        self._pause.clear()

    def _reject(self, why: str):
        if self.out.reject is not None:
            self.out.reject(why)
        else:
            self.out.done(False)        # 지금 규약: 화면이 잠김 (FSM_DESIGN 5-1, 미정)

    # ------------------------------------------------ FSM 스레드
    def _check_abort(self):
        if self._stop.is_set():
            raise StopRequested()
        with self._lock:
            f, self._fault = self._fault, None     # 한 번만 처리 (큐에 넣은 'fault' 일은 빈손으로 끝남)
        if f is not None:
            raise f

    def check(self):
        """긴 동작의 폴링 사이마다 (FSM 스레드). 정지·감시 깃발이면 예외, 일시정지면 여기서 기다린다."""
        self._check_abort()
        if self._pause.is_set():
            self.io.pause_motion()
            cid, self._pause_req = self._pause_req, None
            self.out.admin_result(cid, 'pause', True, '일시정지')
            t0 = self.clock()
            while self._pause.is_set():
                self._check_abort()
                time.sleep(0.05)
            # stop도 대기를 풀기 위해 pause를 지우므로, 재개 전에 이유를 다시 확인한다.
            self._check_abort()
            self.io.resume_motion()
            cid, self._resume_req = self._resume_req, None
            self.out.admin_result(cid, 'resume', True, f'재개 ({self.clock() - t0:.0f}초 멈춤)')

    def init(self):
        """INIT: 연결 → 펜 위치 판단 (쥐고 있으면 들고 홈). 실패하면 ERROR (E11·E14)."""
        self._set(State.INIT)
        try:
            self.io.connect()
            hand = self.io.pen_in_hand()
            if hand:
                self.pen_at = PenAt.HAND
                self.io.lift(self.cfg.lift_mm, self.check)
                self.io.home(self.check)
            elif hand is False:
                self.pen_at = PenAt.HOLDER
            else:
                self.pen_at = PenAt.UNKNOWN
        except Exception as e:  # noqa: BLE001 - 어떤 실패든 ERROR로
            return self._to_error(e, job=False)
        self._set(State.IDLE, f'펜 {self.pen_at.value}')

    def run_once(self, timeout: Optional[float] = None) -> bool:
        """큐에서 일 하나를 꺼내 끝까지 실행. 일이 없으면 False."""
        try:
            job = self._jobs.get(timeout=timeout)
        except queue.Empty:
            self._idle_check()
            return False
        try:
            if job.kind in ('text', 'portrait') and self._state != State.IDLE:
                self._reject(f'{self._state.value} 상태')        # 줄 서 있는 사이 오류가 남 (쉬는 중 상태 확인 등)
            elif job.kind == 'text':
                self._run_text(job.text)
            elif job.kind == 'portrait':
                self._run_text(job.text, portrait=job.job)
            elif job.kind == 'admin':
                self._run_admin(job.cid, job.cmd)
            elif job.kind == 'fault':
                with self._lock:
                    f, self._fault = self._fault, None
                if f is not None and self._state not in (State.ERROR,):
                    self._to_error(f, job=False)
                elif f is not None:
                    self._apply_fault_side(f)
        finally:
            if job.kind != 'fault':
                with self._lock:
                    self._busy_kind = None
                if self._stop.is_set():         # 정지가 왔지만 그 전에 일이 끝남
                    self._stop.clear()
                    self.out.admin_result(self._stop_cid, 'stop', True, '이미 끝남')
                if self._pause.is_set():
                    self._pause.clear()
                    if self._pause_req is not None:
                        self.out.admin_result(self._pause_req, 'pause', False, '멈출 동작 없음 (이미 끝남)')
                        self._pause_req = None
        return True

    def _idle_check(self):
        """일이 없을 때 로봇 상태를 본다 (FSM 스레드). 쉬는 중에 비상정지를 눌러도 화면이 몰랐음 (12/16 사용자)."""
        fn = getattr(self.io, 'idle_fault', None)
        now = self.clock()
        if fn is None or self._state != State.IDLE or now - self._idle_t < self.cfg.idle_check_s:
            return
        f = fn()
        self._idle_t = self.clock()
        if f is not None:
            self._to_error(f, job=False)

    def run_forever(self, stop_event: threading.Event):
        self.init()
        while not stop_event.is_set():
            self.run_once(timeout=0.2)

    # ------------------------------------------------ 주문 하나 (CHECK → … → DONE)
    def _run_text(self, raw: str, portrait=None):
        self._set(State.CHECK)
        try:
            if portrait is not None:                     # 붓 초상화: 이름은 draw_portrait.plan이 글자 데이터로 검사
                if not isinstance(portrait, dict) or 'portrait' not in portrait or 'name' not in portrait:
                    raise Reject('초상화 작업 형식이 아님')
                text = normalize(raw)
                plan = self.io.plan_portrait(portrait)
            else:
                text = validate(raw, self.cfg)
                plan = self.io.plan(text)
        except Reject as e:
            self.out.log(f'거절: {e}')
            self._reject(str(e))
            return self._set(State.IDLE, '거절')
        except Exception as e:  # noqa: BLE001
            try:
                self._to_error(e, job=False)
            finally:
                self.out.done(False)
            return

        self._job_seq += 1
        self._at = self._fault_at = None
        rec = self.record = JobRecord(self._job_seq, text, n_strokes=plan.n_strokes, pen_at=self.pen_at.value)
        self.on_record(rec)
        try:
            self._ensure_pen()
            self._set(State.PREP)
            if self.cfg.warmup_every_job:
                self.io.warmup(self.check)
                self._last_ink = self.clock()
            self._write(plan, rec)
            self.io.home(self.check)            # 홈으로 (꽂기도 홈에서 시작)
            self._check_abort()
            rec.status = 'done'                 # 종이는 다 씀 → 꽂기 전에 완료를 알림 (꽂기 실패가 손님 작품을 실패로 만들지 않게)
            self.on_record(rec)
            self.out.done(True)
        except Exception as e:  # noqa: BLE001
            self._fault_at = self._at       # 쓰던 획이 있으면 그 자리 (PyQt 획 단위 오류 기록, #29 요청)
            rec.status = 'failed'
            self.on_record(rec)
            try:                            # 이유(오류 상태)를 먼저: 화면은 첫 사유로 잠근다. 반대면 비상정지도 '작성 실패'로 남음 (12/17)
                self._to_error(e, job=True)
            finally:
                self.out.done(False)        # 진행 중이던 주문 → write_done(false) 한 번. 오류 처리가 실패해도 보냄
            return
        if self.cfg.place_after_job:            # 12/15: 쓸 때마다 꽂기. 실패(E7, 한 번 다시 뒤)는 ERROR → 관람객 화면 잠금
            try:
                self._set(State.PLACE)
                self._retry_once(lambda: self.io.place(self.check), PlaceFailed)
                self.pen_at = PenAt.HOLDER
            except Exception as e:  # noqa: BLE001
                return self._to_error(e, job=False)
        self._set(State.DONE)
        self._set(State.IDLE, '완료')

    def _ensure_pen(self):
        if self.pen_at == PenAt.HAND:
            return
        hand = self.io.pen_in_hand()
        if hand:
            self.pen_at = PenAt.HAND
            return
        if hand is None and self.pen_at == PenAt.UNKNOWN:
            # 그리퍼 폭을 못 읽고 펜 위치도 모르면 집으러 가지 않는다 (쥔 채 거치대에서 열면 펜이 떨어짐)
            raise RobotFault('E14', '펜 위치 모름: 관리자 화면에서 펜 들기(거치대에 있을 때) 또는 그리퍼 닫기 후 확인')
        self._set(State.PICK)
        self._retry_once(lambda: self.io.pick(self.check), GraspFailed)   # E1은 1번 다시, E2는 바로 ERROR
        self.pen_at = PenAt.HAND

    def _retry_once(self, fn, retry_on):
        try:
            return fn()
        except retry_on as e:
            self.out.log(f'{e} → 한 번 다시')
            self.check()
            return fn()

    def _write(self, plan: Plan, rec: JobRecord):
        self._set(State.WRITE)
        flat = [(ci, s) for ci, (_, strokes) in enumerate(plan.chars) for s in strokes]
        self._char_strokes = [len(strokes) for _, strokes in plan.chars]   # robot_detail cur_char_* (획별 진행 표시)
        ends = {}
        k = 0
        for ci, (_, strokes) in enumerate(plan.chars):
            k += len(strokes)
            ends[k] = plan.mark(ci)     # 이 획까지 끝나면 보낼 진행률 (글씨: ci+1 글자)
        smooth_for = getattr(self.io, 'smooth_for', None)            # 글씨·초상화를 따로 켬 (RealIO.smooth_for)
        smooth = bool(smooth_for and smooth_for(plan.kind))
        join_for = getattr(self.io, 'join_for', None)                # 글씨 획을 멈춤 없이 이어 한 번에 (RealIO.join_for)
        join = bool(join_for and join_for(plan.kind))
        previous = None   # 작업 시작·재개 시 위에서 접근
        i = rec.done_strokes

        def stroke_done():
            nonlocal i
            i += 1
            self._last_ink = self.clock()
            rec.done_strokes, rec.last_ink_t = i, time.time()
            if i in ends:
                rec.done_chars = ends[i]
                self.out.progress(rec.done_chars)    # 공백 뺀 글자 수, 줄어들지 않음
            self.on_record(rec)
            self._detail()
            if i < len(flat):
                self._at = self._stroke_at(plan, flat, i, rec.text)

        while i < len(flat):
            self._at = self._stroke_at(plan, flat, i, rec.text)
            self.check()
            try:
                if join:        # 이을 수 있는 만큼 쓰고 획마다 stroke_done. 0이면 이 획만 아래 방식으로
                    n, previous = self.io.write_joined([s for _, s in flat[i:]], self.check, stroke_done, previous=previous)
                    if n:
                        continue
                stroke = flat[i][1]
                if smooth or join:
                    self.io.write_stroke(stroke, self.check, previous=previous, lift=i == len(flat) - 1)
                    previous = stroke
                else:
                    self.io.write_stroke(stroke, self.check)
            except CommLost as e:
                previous = None
                self._paused(e)         # 다시 붙으면 같은 획 처음부터 (FSM_DESIGN 2절)
                continue
            stroke_done()
        self._at = None                 # 다 씀: 이 뒤(홈 등) 오류는 획 자리 없음
        # 획이 없는 묶음은 없지만, 혹시 있으면 진행률을 끝까지 채운다 (초상화: job total)
        if rec.done_chars < plan.total:
            rec.done_chars = plan.total
            self.out.progress(rec.done_chars)

    @staticmethod
    def _stroke_at(plan: Plan, flat, i, text):
        """i번째(0부터) 획의 정확한 자리. 오류가 나면 robot_detail에 붙여 보낸다
        (hmi/admin_qt/faults.py: char·char_index(0부터)·char_stroke(1부터)·char_strokes·stroke(1부터)·strokes)."""
        ci = flat[i][0]
        first = next(j for j, (c, _) in enumerate(flat) if c == ci)
        return {'text': text, 'char': plan.chars[ci][0], 'char_index': ci, 'char_stroke': i - first + 1,
                'char_strokes': len(plan.chars[ci][1]), 'stroke': i + 1, 'strokes': len(flat)}

    def _paused(self, why: RobotFault):
        """PAUSED: 붓이 종이 위에 있을 때 통신 끊김 (E3). 재연결 → 들기 → 오래 멈췄으면 길들이기 선."""
        self._set(State.PAUSED, why.msg)
        t0 = self.clock()
        if not self.io.wait_reconnect(self.cfg.reconnect_timeout_s):
            raise CommLost('재연결 시간 초과')
        self.check()
        self.io.lift_if_touching()
        self._set(State.PREP, '재연결')
        if self.clock() - t0 > self.cfg.dry_after_s or self.clock() - self._last_ink > self.cfg.dry_after_s:
            self.io.warmup(self.check)
        self._set(State.WRITE)

    # ------------------------------------------------ 관리자 명령 (MAINT)
    def _run_admin(self, cid, cmd):
        from_state = self._state
        self._set(State.MAINT, cmd)
        try:
            msg = self._do_admin(cmd)
        except Reject as e:                     # 움직이지 않고 거절: 오류 상태로 가지 않음
            self.out.admin_result(cid, cmd, False, str(e))
            return self._set(from_state if from_state in (State.ERROR, State.RECOVER) else State.IDLE, '거절')
        except Exception as e:  # noqa: BLE001
            self.out.admin_result(cid, cmd, False, str(e) or type(e).__name__)
            return self._to_error(e, job=False, cid_cmd=(cid, cmd))
        self.out.admin_result(cid, cmd, True, msg)
        if from_state in (State.ERROR, State.RECOVER) and cmd != 'home':
            # 오류 중 조작: 홈 복귀 전까지는 ERROR 유지 (RECOVER → IDLE은 홈 복귀 완료, FSM_DESIGN 1절)
            return self._set(State.ERROR, '조작 끝, 오류 유지')
        if from_state in (State.ERROR, State.RECOVER):
            self.error_msg = ''
            self._fault_at = None
        self._set(State.IDLE)

    def _do_admin(self, cmd) -> str:
        if cmd == 'reconnect':
            return self.io.reconnect()
        if getattr(self.io, 'connected', True) is False:
            raise Reject("로봇에 연결되지 않음: 먼저 '로봇 다시 연결'")
        if cmd == 'authority_take':             # 로봇은 움직이지 않는다. 오류 상태면 홈 이동까지 해야 풀린다
            return self.io.authority_take()
        if cmd == 'authority_give':             # 다음 쉬는 중 점검이 E19를 내어 관람객 화면을 잠근다
            return self.io.authority_give()
        if cmd in ('home', 'lift', 'pen_pick', 'pen_place'):       # 움직이는 도중 제어권이 넘어가지 않게 (12/17)
            f = getattr(self.io, 'authority_fault', lambda: None)()
            if f:
                raise Reject(f"{f.msg}: 먼저 '제어권 가져오기'")
        if cmd == 'home':
            self.io.home(self.check)
            return '홈 도착'
        if cmd == 'lift':
            msg = self.io.lift(self.cfg.lift_mm, self.check)      # 실제로 얼마나 올렸는지 (RealIO, 12/15)
            return msg or f'{self.cfg.lift_mm:.0f} mm 올림'
        if cmd in ('pen_pick', 'pen_place'):            # E2 이중 동작: 움직이기 전에 거절 (pen_station.py와 같은 규칙, 12/15)
            hand = self.io.pen_in_hand()
            if cmd == 'pen_pick' and hand is True:
                raise Reject('이미 붓펜을 쥐고 있음 — 펜 들기 안 함 (열면 붓펜이 떨어짐). 먼저 펜 꽂기')
            if cmd == 'pen_place' and hand is False:
                raise Reject('붓펜을 안 쥐고 있음 — 펜 꽂기 안 함. 먼저 펜 들기')
        if cmd == 'pen_pick':
            self._retry_once(lambda: self.io.pick(self.check), GraspFailed)
            self.pen_at = PenAt.HAND
            self.pen_dropped = False
            return '펜 집음'
        if cmd == 'pen_place':
            msg = self.io.place(self.check)
            self.pen_at = PenAt.HOLDER
            return msg or '펜 꽂음'
        if cmd == 'grip_open':
            self.io.grip(False)
            self.pen_at = PenAt.UNKNOWN     # 쥔 펜이 떨어졌거나 사람이 받음
            return '그리퍼 열림'
        if cmd == 'grip_close':
            self.io.grip(True)
            hand = self.io.pen_in_hand()
            if hand:
                self.pen_at = PenAt.HAND
                self.pen_dropped = False
            return '그리퍼 닫힘' + ('' if hand is None else (' (펜 쥠)' if hand else ' (펜 없음)'))
        raise ValueError(cmd)

    # ------------------------------------------------ ERROR
    def _apply_fault_side(self, f: RobotFault):
        if f.code == 'E6':
            self.pen_dropped = True
            self.pen_at = PenAt.UNKNOWN
            self.out.pen_dropped(True)

    def _to_error(self, e: Exception, job: bool, cid_cmd=None):
        if isinstance(e, RobotFault):
            f = e
        elif type(e).__name__ == 'DsrNoReply':   # 드라이버 응답 없음: 무엇이 실행됐는지 모름 → 자동 들기도 안 함
            f = RobotFault('E3', str(e), can_move=False)
        else:
            f = RobotFault('E9', str(e) or type(e).__name__)
        self.error_msg = f'{f.code} {f.msg}'.strip()
        stopped = isinstance(f, StopRequested)
        if stopped or not f.can_move:
            try:
                self.io.stop_motion()
            except Exception as se:  # noqa: BLE001
                self.out.log(f'정지 호출 실패: {se}')
        elif f.code != 'E3':
            try:
                self.io.stop_motion()
                self.io.lift_if_touching()          # 공통 규칙 1
            except Exception as le:  # noqa: BLE001
                self.out.log(f'들기 실패: {le}')
        self._apply_fault_side(f)
        if stopped:
            cid = self._stop_cid
            self._stop.clear()
            self._pause.clear()
            self.out.admin_result(cid, 'stop', True, '남은 동작 버림')
        self.out.error(f, self._fault_at if job else None)
        self._set(State.ERROR, self.error_msg)
