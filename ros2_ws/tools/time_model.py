#!/usr/bin/env python3
"""쓰는 시간 어림 (로봇 없이): 글씨나 초상화가 설정에 따라 몇 초 걸릴지 표로 낸다. 로봇에 아무것도 보내지 않는다.

  python3 ros2_ws/tools/time_model.py "밝은 하루"                      # 설정별 비교표 (안 A~C)
  python3 ros2_ws/tools/time_model.py hmi/portraits/<파일>.json        # 초상화 작업 파일
  python3 ros2_ws/tools/time_model.py "밝은 하루" --speed 12 --smooth-air --air-speed 30    # 설정 하나 더
  python3 ros2_ws/tools/time_model.py --check                          # 실기 기록에 대 보고 오차

경로는 노드와 같은 robot_io.Writer가 만든다(진입·이탈·시작 경사·끝처리 포함). 시간 = 획 + 획 사이 + 획마다 고정값.
  획        길이/속도 + 속도/가속 + 0.05 s (실기 로그 12/13~12/16 획당 초과 중앙 0.04~0.12 s)
  획 사이   예전: 위로 → 옆으로 → 아래로 세 번 멈춤 / 부드러운 이동: 한 번에
  고정값    힘 기준 읽기·도착 확인·명령 응답. 실기 기록에 맞춘 어림값 (FIXED_*)
마지막 홈 이동·펜 집기·길들이기 선은 넣지 않는다. 글씨 품질은 이 계산으로 알 수 없다.
"""
import argparse
import itertools
import json
import math
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))

STROKE_EXTRA_S = 0.05
FIXED_OLD_S = 0.75       # 예전 이동 한 번의 고정 시간 [s]: 어림, 실기 '고양이 호랑' 획 사이 20번 54.9 s에 맞춤
FIXED_SMOOTH_S = 0.30    # 부드러운 이동: 어림, 같은 글 37.6 s(속도 15)에 맞춤
JOIN_POINT_S = 0.02      # 멈춤 없이 잇기: 출발 전에 로봇이 점 하나당 계산하는 시간 (가상, join_path.ARC_STEP_MM)
START_S = 5.0            # 쓰기 시작 → 첫 획 (홈에서 종이 위로 등): 어림, 노드 실기 6건의 차이 3.9~5.9 s가 글 길이와 무관해 넣음
ACROSS = (60.0, 120.0)   # 예전 옆 이동(movejx 30 °/s)의 손끝 속도·가속 어림 [mm/s, mm/s²]
NEAR_MM = 2.5            # 옆 거리가 이보다 짧으면 부드러운 이동도 예전 방식으로 감 (dsr_robot.AIR_MIN_ACROSS_MM)


@dataclass
class Setting:
    name: str
    speed: float = 6.0          # 획 속도 [mm/s]
    acc: float = 100.0
    smooth: bool = False        # 부드러운 이동 (--smooth-air)
    air_speed: float = 30.0
    air_acc: float = 100.0
    up_mm: float = 5.0          # 진입·이탈점에서 위로 드는 높이 (robot.yaml safe_height)
    approach: tuple = (10.0, 30.0)
    lateral: float = 0.0        # 굽은 곳 옆 가속 한계 [mm/s²], 0 = 속도를 안 줄임
    short_mm: float = 0.0       # 이보다 짧은 획은
    short_speed: float = 6.0    # 이 속도로


SETTINGS = [
    Setting('지금'),
    Setting('A 이동만 부드럽게', smooth=True),
    Setting('B A + 획 10', speed=10.0, smooth=True, lateral=50.0, short_mm=8.0),
    Setting('C A + 획 15', speed=15.0, smooth=True, lateral=50.0, short_mm=8.0),
]

# 실기에서 잰 값 (이름이 들어간 기록은 넣지 않음). (설명, 글, 설정, 무엇을 쟀나, 초)
MEASURED = [
    ('12/15 write_text', '고양이 호랑', Setting('', 6.0), 'draw', 65.3),
    ('12/15 write_text', '고양이 호랑', Setting('', 6.0), 'between', 54.9),
    ('12/15 write_text --smooth-air 15', '고양이 호랑', Setting('', 6.0, smooth=True, air_speed=15.0), 'between', 37.6),
    ('12/16 노드 (쓰기 전체)', '마이크', Setting('', 6.0), 'total', 68.6),
    ('12/16 노드 (쓰기 전체)', '라', Setting('', 6.0), 'total', 33.5),
    ('12/16 노드 (쓰기 전체)', '밝혀진 정답', Setting('', 6.0), 'total', 189.9),
]


def move(length, vel, acc):
    """멈춰 있다 출발해 멈추는 이동 시간 [s] (사다리꼴 속도)."""
    return length / vel + vel / acc if length > vel * vel / acc else 2 * math.sqrt(max(0.0, length) / acc)


def length(stroke):
    entry, pts, exit_ = stroke
    p = [entry, *pts, exit_]
    return sum(math.dist(a, b) for a, b in zip(p, p[1:]))


def tight_radius(stroke, q=10):
    """획의 굽은 정도: 지나는 점 세 개씩 잰 곡률 반지름 [mm]의 아래쪽 q% (점 하나짜리 꺾임에 덜 끌려감). 곧으면 큰 값."""
    p = np.array(stroke[1], float)[:, :2]
    out = []
    for a, b, c in zip(p, p[1:], p[2:]):
        ab, ac = b - a, c - a
        area = abs(ab[0] * ac[1] - ab[1] * ac[0]) / 2
        if area > 1e-6:
            out.append(np.linalg.norm(ab) * np.linalg.norm(c - b) * np.linalg.norm(ac) / (4 * area))
        else:
            out.append(1e3)
    return float(np.percentile(out, q)) if out else 1e3


def stroke_speed(stroke, s):
    v = s.speed
    if s.short_mm and length(stroke) < s.short_mm:
        v = min(v, s.short_speed)
    if s.lateral:
        v = min(v, max(min(s.speed, 6.0), math.sqrt(s.lateral * tight_radius(stroke))))
    return v


def between(a, b, s):
    """획 a 끝(이탈점) → 획 b 시작(진입점) [s]."""
    across = math.dist(a[2][:2], b[0][:2])
    if s.smooth and across >= NEAR_MM:
        return move(2 * s.up_mm + across, s.air_speed, s.air_acc) + FIXED_SMOOTH_S
    return 2 * move(s.up_mm, *s.approach) + move(across, *ACROSS) + FIXED_OLD_S


def estimate(strokes, s):
    """→ {strokes, length_mm, draw, between, total} [s]. total에는 시작 이동·첫 내려오기·마지막 들기도 들어간다."""
    draw = sum(move(length(k), v, s.acc) + STROKE_EXTRA_S for k in strokes for v in [stroke_speed(k, s)])
    gaps = sum(between(a, b, s) for a, b in zip(strokes, strokes[1:]))
    ends = START_S + 2 * move(s.up_mm, *s.approach) + FIXED_OLD_S if strokes else 0.0
    return {'strokes': len(strokes), 'length_mm': sum(map(length, strokes)), 'draw': draw, 'between': gaps,
            'total': draw + gaps + ends}


def joined_seconds(strokes, up, vel, ink):
    """멈춤 없이 잇는 첫 묶음 (robot_io.write_joined) → (획 수, 초). 획 앞 제동 거리부터 획 끝까지 획 속도, 나머지는 공중 속도."""
    import join_path as J
    v = ink(strokes[0])
    path = J.join(list(itertools.takewhile(lambda k: ink(k) == v, strokes)), up, tol=J.DRAW_TOL_MM)
    if path is None:
        return 0, 0.0
    fast = max(vel, v)
    ahead = J.brake_mm(fast, v)
    free = sum(max(0.0, b[0] - a[1] - 1.0 - ahead) for a, b in zip(path.strokes, path.strokes[1:]))
    return len(path.strokes), path.dist[-1] / v - free * (1 / v - 1 / fast) + JOIN_POINT_S * len(path.points) + FIXED_SMOOTH_S


def portrait_seconds(strokes, w, first=True):
    """노드가 그릴 초상화 획 [(진입, 점들, 이탈) + .speed] → 예상 시간 [s]. 설정은 robot_io.Writer w에서 (options.json portrait_*).
    first: 시작 이동·첫 내려오기·마지막 들기도 넣음."""
    up, vel, acc = w.PORTRAIT_AIR
    s = Setting('', w.SPEED, w.ACC, w.PORTRAIT_SMOOTH, vel, acc, up if w.PORTRAIT_SMOOTH else w.safe, w.APPROACH)

    def gap(a, b):
        x = math.dist(a[2][:2], b[0][:2])
        if s.smooth and x < NEAR_MM:                      # robot_io._near_transfer: 같은 속도·높이로 위 → 옆 → 아래
            return 2 * move(up, vel, acc) + move(x, vel, acc) + FIXED_OLD_S
        return between(a, b, s)
    ink = lambda k: getattr(k, 'speed', None) or w.SPEED
    draw = lambda k: move(length(k), ink(k), w.ACC) + STROKE_EXTRA_S
    t = 0.0
    if getattr(w, 'PORTRAIT_JOIN', False):
        i = 0
        while i < len(strokes):
            n, sec = joined_seconds(strokes[i:], up, vel, ink)
            t += (sec if n else draw(strokes[i])) + (gap(strokes[i - 1], strokes[i]) if i else 0.0)
            i += n or 1
    else:
        t = sum(map(draw, strokes)) + sum(gap(a, b) for a, b in zip(strokes, strokes[1:]))
    return t + (START_S + 2 * move(w.safe, *w.APPROACH) + FIXED_OLD_S if first and strokes else 0.0)


def load_strokes(what, writer=None):
    """글 또는 초상화 작업 파일(.json) → 노드가 만드는 획 [(진입, 점들, 이탈), ...]."""
    if writer is None:
        import robot_io as R
        cfg, ws = R.load_setup()
        writer = R.Writer(cfg, ws, opts=R.load_opts(lambda m: None))
    plan = writer.plan_portrait(json.loads(Path(what).read_text())) if str(what).endswith('.json') else writer.plan(what)
    return [k for _, ks in plan.chars for k in ks]


def clock(t):
    return f'{int(round(t)) // 60}:{int(round(t)) % 60:02d}'


def table(strokes, settings):
    n = estimate(strokes, settings[0])
    out = [f"획 {n['strokes']}개, 길이 {n['length_mm']:.0f} mm (진입·이탈 포함). 모두 어림값",
           f"{'긋기':>7} {'획 사이':>6} {'전체':>6}  설정"]
    for s in settings:
        e = estimate(strokes, s)
        out.append(f"{e['draw']:7.1f}s {e['between']:7.1f}s {clock(e['total']):>7}  {s.name}")
    return '\n'.join(out)


def check(writer=None):
    """실기 기록과 비교 → [(설명, 글, 항목, 실측, 어림, 오차 %)]."""
    rows = []
    for note, text, s, key, real in MEASURED:
        got = estimate(load_strokes(text, writer), s)[key]
        rows.append((note, text, key, real, got, 100 * (got - real) / real))
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(description='쓰는 시간 어림 (로봇은 움직이지 않음)')
    ap.add_argument('what', nargs='?', help='글 또는 초상화 작업 파일(.json)')
    ap.add_argument('--check', action='store_true', help='실기 기록에 대 보고 오차를 냄')
    ap.add_argument('--speed', type=float, help='획 속도 [mm/s]를 주면 이 설정을 표에 더함')
    ap.add_argument('--acc', type=float, default=100.0)
    ap.add_argument('--smooth-air', action='store_true')
    ap.add_argument('--air-speed', type=float, default=30.0)
    ap.add_argument('--air-acc', type=float, default=100.0)
    ap.add_argument('--up-mm', type=float, default=5.0, help='획 사이에 더 드는 높이 [mm]')
    ap.add_argument('--lateral', type=float, default=0.0, help='굽은 획 옆 가속 한계 [mm/s²] (0 = 안 씀)')
    ap.add_argument('--short-mm', type=float, default=0.0, help='이보다 짧은 획은 6 mm/s로 (0 = 안 씀)')
    a = ap.parse_args(argv)
    if a.check:
        for note, text, key, real, got, err in check():
            name = {'draw': '긋기', 'between': '획 사이', 'total': '전체'}[key]
            print(f'{err:+6.1f}%  실측 {real:6.1f}s  어림 {got:6.1f}s  {name} · {text} · {note}')
    if a.what:
        sets = list(SETTINGS)
        if a.speed:
            sets.append(Setting('직접 준 설정', a.speed, a.acc, a.smooth_air, a.air_speed, a.air_acc, a.up_mm,
                                lateral=a.lateral, short_mm=a.short_mm))
        print(table(load_strokes(a.what), sets))
    if not (a.check or a.what):
        ap.error('글, 작업 파일, --check 중 하나가 필요합니다')


if __name__ == '__main__':
    main()
