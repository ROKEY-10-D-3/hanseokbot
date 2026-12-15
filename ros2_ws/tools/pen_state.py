"""붓펜을 그리퍼가 쥐고 있는지 (예외 처리 E2 펜 없음·E14 재시작 시 펜 상태의 첫 단계, 2026-12-15).

판단 순서
  1. 그리퍼 폭을 읽을 수 있으면 폭으로: 닫혔는데 고무 사이가 robot.yaml gripper.pen_gap_mm 범위면 'held',
     그보다 좁으면(빈손으로 닫힘) 'empty', 넓으면(열림) 'empty'.
     폭은 OnRobot 드라이버(/onrobot_joint_states)가 떠 있어야 읽힘 — 12/15 실기 브링업에서는 드라이버가 없어 못 읽음
  2. 못 읽으면 기록 파일(ros2_ws/state/pen_state.json, git 제외)로: pick·place·gripper open이 성공할 때마다 씀
  3. 둘 다 없거나 기록이 'unknown'이면 판단 못 함 → 집기·꽂기를 막고, 사람이 보고 정해 줌
       python3 ros2_ws/tools/pen_station.py state held     # 쥐고 있음
       python3 ros2_ws/tools/pen_station.py state empty    # 안 쥐고 있음 (거치대에 꽂혀 있음)
"""
from __future__ import annotations

import json
import time
from pathlib import Path

STATE_FILE = Path(__file__).resolve().parent.parent / 'state' / 'pen_state.json'
SIDE_FILE = STATE_FILE.with_name('brush_side.json')        # 붓 방향 (돌려 꽂기, 12/15)
STATES = ('held', 'empty', 'unknown')
LABEL = {'held': '붓펜을 쥐고 있음', 'empty': '붓펜을 안 쥐고 있음', 'unknown': '모름'}


def load(path=STATE_FILE):
    """→ {'state', 'time', 'by', 'note'}; no file → state 'unknown'."""
    try:
        d = json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {'state': 'unknown', 'time': None, 'by': None, 'note': '기록 없음'}
    if d.get('state') not in STATES:
        d['state'] = 'unknown'
    return d


def save(state, by, note='', path=STATE_FILE):
    if state not in STATES:
        raise ValueError(state)
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    d = {'state': state, 'time': time.strftime('%Y-%m-%d %H:%M:%S'), 'by': by, 'note': note}
    p.write_text(json.dumps(d, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    return d


def from_gap(gap_mm, pen_gap_mm):
    """Gap between the rubber pads [mm] → 'held' / 'empty', or None when there is no reading.
    pen_gap_mm = (lo, hi): a held pen keeps the closed fingers between lo and hi; below lo the fingers closed on
    nothing, above hi the gripper is open (nothing held either)."""
    if gap_mm is None:
        return None
    lo, hi = pen_gap_mm
    return 'held' if lo <= gap_mm <= hi else 'empty'


def decide(gap_mm, pen_gap_mm, record):
    """→ (state, source text). The gap wins when it can be read; otherwise the record."""
    g = from_gap(gap_mm, pen_gap_mm)
    if g is not None:
        return g, f'그리퍼 폭 {gap_mm:.1f} mm (붓펜 범위 {pen_gap_mm[0]:g}~{pen_gap_mm[1]:g} mm)'
    when = f", {record['time']} {record.get('by') or ''}".rstrip() if record.get('time') else ''
    return record['state'], f"기록 파일 (폭은 못 읽음{when})"


class PenDropped(RuntimeError):
    """E6 붓펜 낙하·빠짐: 쥐고 있던 붓펜이 없어짐 (그리퍼 폭이 붓펜 범위 밖으로 바뀜)."""

    def __init__(self, gap_mm, where):
        super().__init__(f'붓펜이 빠짐 (E6, {where}): 고무 사이 폭 {gap_mm:.1f} mm — 붓펜 범위 밖')
        self.gap_mm, self.where = gap_mm, where


def dropped(gap_mm, pen_gap_mm):
    """True when a reading exists and says the pen is no longer held (fingers closed further = pen fell out,
    or opened). No reading → False (cannot tell)."""
    return gap_mm is not None and from_gap(gap_mm, pen_gap_mm) != 'held'


def check(step, state, source):
    """Before pick / place → None when OK, else the error text (the robot must not move)."""
    how = ('    사람이 보고 상태를 정해 주세요: python3 ros2_ws/tools/pen_station.py state held|empty')
    if state == 'unknown':
        return f'붓펜 상태를 모름 ({source}) — {step} 하지 않음\n{how}'
    if step == 'pick' and state == 'held':
        return (f'이미 붓펜을 쥐고 있음 ({source}) — pick 하지 않음 (열면 붓펜이 떨어짐)\n'
                f'    먼저 꽂으세요: python3 ros2_ws/tools/pen_station.py place\n{how}')
    if step == 'place' and state == 'empty':
        return (f'붓펜이 없음 ({source}) — place 하지 않음\n'
                f'    먼저 집으세요: python3 ros2_ws/tools/pen_station.py pick\n{how}')
    return None


# ---------- 붓 방향 (돌려 꽂기, 2026-12-15) ----------
# 한글 획은 대부분 오른쪽·아래로 가서 붓털이 한쪽으로 휜다. place --flip은 그리퍼를 붓펜 축 둘레로 180° 돌려 꽂아서
# 다음 pick부터 붓의 반대쪽이 쓰는 방향을 향한다. 붓펜이 지금 어느 면인지(앞 = 처음 꽂힌 그대로 / 뒤 = 180°)를 기록.
SIDES = ('front', 'back')
SIDE_LABEL = {'front': '앞면 (처음 방향)', 'back': '뒷면 (180° 돌림)'}


def load_side(path=SIDE_FILE):
    """→ {'side': 'front'|'back', 'flips': n, 'time', 'by'}; no file → front, 0 flips."""
    try:
        d = json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {'side': 'front', 'flips': 0, 'time': None, 'by': None}
    if d.get('side') not in SIDES:
        d['side'] = 'front'
    d.setdefault('flips', 0)
    return d


def flip_side(by, path=SIDE_FILE):
    """The pen was placed turned 180° → the other side faces the writing direction from the next pick on."""
    d = load_side(path)
    new = {'side': 'back' if d['side'] == 'front' else 'front', 'flips': int(d['flips']) + 1,
           'time': time.strftime('%Y-%m-%d %H:%M:%S'), 'by': by}
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(new, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    return new
