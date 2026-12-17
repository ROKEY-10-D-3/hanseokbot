"""sim_io.py — 로봇 없이 FSM을 돌리는 '가짜 로봇 동작' (fsm_core.RobotIO 구현).

시간만 흐르고 실제로는 아무것도 움직이지 않는다. hmi/tools/fake_robot.py와 같은 속도(글자당 char_sec초,
관리자 명령은 ADMIN_SEC초)로 진행해서, 화면에서 보면 fake_robot과 똑같이 보인다.
2단계(노드 + 화면 연결) 확인용이다. 3단계에서 같은 모양의 '실제 로봇 동작'(pen_station·write_text 재사용)으로 바꾼다.

이상 상황 흉내 (fake_robot의 터미널 명령과 같은 뜻)
  drop_pen()   붓펜 낙하 → 감시 깃발 E6
  fail_next(name, fault)  다음 name 동작에서 예외 (예: fail_next('pick', NoPen()))
  comm_lost_next()        다음 획에서 통신 끊김(E3) → reconnect_after초 뒤 다시 붙음
"""
from __future__ import annotations

import time

import fsm_core as F

ADMIN_SEC = {"home": 3.0, "lift": 1.5, "pen_pick": 6.0, "pen_place": 6.0, "grip_open": 1.0, "grip_close": 1.0}
STROKES_PER_CHAR = 3        # 글자 하나를 획 3개로 나눔 (진행률은 글자 단위라 숫자는 상관없음)


class SimIO:
    def __init__(self, char_sec=1.5, admin_sec=None, warmup_sec=0.5, tick=0.05, pen_in_hand=False,
                 reconnect_after=2.0, log=print, stroke_counts=None):
        """stroke_counts(text) → 공백 뺀 글자별 획 수. 주면 화면 획 미리보기와 획 번호가 맞는다 (없으면 글자마다 3획)."""
        self.stroke_counts = stroke_counts
        self.char_sec = char_sec
        self.admin_sec = dict(ADMIN_SEC, **(admin_sec or {}))
        self.warmup_sec = warmup_sec
        self.tick = tick
        self.hand = pen_in_hand
        self.reconnect_after = reconnect_after
        self.log = log
        self._fail = {}
        self.calls = []

    # ------------------------------------------------ 흉내용
    def fail_next(self, name, fault):
        self._fail[name] = fault

    def comm_lost_next(self):
        self._fail['stroke'] = F.CommLost()

    def _maybe_fail(self, name):
        self.calls.append(name)
        f = self._fail.pop(name, None)
        if f is not None:
            raise f

    def _wait(self, sec, check):
        """sec초 동안 tick마다 check() (실제 로봇의 '동작 끝났나' 폴링 자리)"""
        end = time.monotonic() + sec
        while True:
            check()
            left = end - time.monotonic()
            if left <= 0:
                return
            time.sleep(min(self.tick, left))

    # ------------------------------------------------ RobotIO
    def connect(self):
        self._maybe_fail('connect')

    def pen_in_hand(self):
        return self.hand

    estop = False                       # 쉬는 중 비상정지 흉내 (시험용)

    def idle_fault(self):
        if self.authority != 'pc':
            return F.RobotFault('E19', 'PC에 제어권이 없음 (흉내)', can_move=False)
        return F.RobotFault('E16', '비상정지 (흉내)', can_move=False) if self.estop else None

    authority = 'pc'

    def authority_take(self):
        self._maybe_fail('authority_take')
        self.authority = 'pc'
        return '제어권을 가져옴 (흉내)'

    def authority_give(self):
        self._maybe_fail('authority_give')
        self.authority = 'pendant'
        return '펜던트에 넘김 (흉내)'

    def reconnect(self):
        self._maybe_fail('reconnect')
        f = self.idle_fault()
        if f:
            raise f
        return '다시 연결됨 (가짜 로봇)'

    def plan(self, text):
        self._maybe_fail('plan')
        chars = [c for c in text if c != ' ']
        counts = None
        if self.stroke_counts is not None:
            try:
                counts = self.stroke_counts(text)
            except Exception as e:  # noqa: BLE001 - 글자 데이터가 없어도 가짜 로봇은 돈다
                self.log(f'[가짜] 글자 획 수를 못 읽음 → 글자마다 {STROKES_PER_CHAR}획: {e}')
        if not counts or len(counts) != len(chars) or not all(counts):
            counts = [STROKES_PER_CHAR] * len(chars)
        return F.Plan(text, [(c, [(c, k, n) for k in range(n)]) for c, n in zip(chars, counts)])

    def plan_portrait(self, job):
        """붓 초상화 흉내: 초상화 획마다 1묶음(획 1개), 이름 글자마다 1묶음. 진행률 = 1 … job total."""
        self._maybe_fail('plan')
        n_p = len(job['portrait']['strokes'])
        cells = job['name'].get('cells', [])
        groups = [(f'획{k + 1}', [('p', k)]) for k in range(n_p)]
        groups += [(c['ch'], [(c['ch'], k) for k in range(STROKES_PER_CHAR)]) for c in cells]
        marks = list(range(1, len(groups) + 1))
        if job.get('total') and marks:
            marks[-1] = max(marks[-1], int(job['total']))
        return F.Plan(job['name'].get('text', ''), groups, marks=marks, kind='portrait')

    def pick(self, check):
        self._maybe_fail('pick')
        self._wait(self.admin_sec['pen_pick'], check)
        self.hand = True

    def warmup(self, check):
        self._maybe_fail('warmup')
        self._wait(self.warmup_sec, check)

    def write_stroke(self, stroke, check):
        self._maybe_fail('stroke')
        n = stroke[2] if len(stroke) > 2 else STROKES_PER_CHAR      # 글자당 시간은 획 수와 상관없이 char_sec
        self._wait(self.char_sec / n, check)

    def place(self, check):
        self._maybe_fail('place')
        self._wait(self.admin_sec['pen_place'], check)
        self.hand = False
        return '꽂음 (가짜 로봇)'

    def home(self, check):
        self._maybe_fail('home')
        self._wait(self.admin_sec['home'], check)

    def lift(self, mm, check):
        self._maybe_fail('lift')
        self._wait(self.admin_sec['lift'], check)

    def grip(self, close):
        self._maybe_fail('grip_close' if close else 'grip_open')
        time.sleep(self.admin_sec['grip_close' if close else 'grip_open'])
        if not close:
            self.hand = False

    def lift_if_touching(self):
        self.calls.append('lift_if_touching')

    def stop_motion(self):
        self.calls.append('stop_motion')
        self.log('[가짜] 정지')

    def pause_motion(self):
        self.calls.append('pause_motion')
        self.log('[가짜] 일시정지')

    def resume_motion(self):
        self.calls.append('resume_motion')
        self.log('[가짜] 재개')

    def wait_reconnect(self, timeout_s):
        self.calls.append('wait_reconnect')
        if self.reconnect_after is None or self.reconnect_after > timeout_s:
            time.sleep(min(timeout_s, 0.1))
            return False
        time.sleep(self.reconnect_after)
        return True
