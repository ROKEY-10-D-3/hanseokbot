"""join_path.py — 글씨 여러 획을 멈추지 않고 한 번에 쓰는 길 계산 (2026-12-16, options.json text_join)

획 사이를 둥근 공중 길로 이어 amovesx 한 번으로 보내고, 쓰는 동안 로봇 전체 속도 비율을 바꿔
종이 위는 느리게·공중은 빠르게 움직인다 (robot_io.RealIO.write_joined). 여기는 계산만 하고 로봇을 부르지 않는다.
가상 로봇 확인: docs/2026-12-16/TROUBLESHOOTING.md ⑥. 실기 확인 전.
"""
from __future__ import annotations

import math
from typing import NamedTuple

MAX_POINTS = 95        # amovesx는 한 번에 100점까지
MIN_STEP_MM = 1.02     # 점 사이가 1 mm보다 짧으면 등속을 거절함 (두산 알람 3213)
ARC_STEP_MM = 2.4      # 공중 길 점 간격. 로봇이 출발 전에 점 하나당 약 0.02초 계산해서(가상) 적을수록 빨리 출발
ROUND = 3.2            # 초타원 지수: 2 = 반원, 클수록 수직으로 들고 내림 (반원은 비스듬히 닿아 12/15에 뺌)
RAMP_S = 0.35          # 속도 비율이 다 바뀌는 시간 (가상 측정: 바꾸는 양과 상관없이 약 0.35초)
REACT_S = 0.10         # 위치를 읽고 명령이 먹히기까지 여유


class Joined(NamedTuple):
    points: list       # 첫 점 = 첫 획 진입점 위(멈춘 채 기준 힘을 재는 곳), 끝 점 = 마지막 획 이탈점 위
    strokes: list      # 획마다 (느린 구간 시작 거리, 끝 거리) [mm, 길을 따라]
    dist: list         # 점마다 시작부터의 거리 [mm]


def up(p, mm):
    return (p[0], p[1], p[2] + mm)


def arc(a, b, height):
    """a에서 b로 둥글게 넘는 길의 가운데 점들 (a·b 빼고). 양 끝은 거의 수직."""
    e, n, pts = 2 / ROUND, 48, []
    for k in range(n + 1):
        t = math.pi * k / n
        c = math.cos(t)
        x = (1 - math.copysign(abs(c) ** e, c)) / 2
        z = max(math.sin(t), 0.0) ** e
        pts.append(tuple(a[i] + (b[i] - a[i]) * x + (height * z if i == 2 else 0.0) for i in range(3)))
    s = lengths(pts)
    m = max(3, int(s[-1] / ARC_STEP_MM))
    return [at(pts, s, s[-1] * k / m) for k in range(1, m)]


def lengths(pts):
    s = [0.0]
    for a, b in zip(pts, pts[1:]):
        s.append(s[-1] + math.dist(a, b))
    return s


def at(pts, s, d):
    for k in range(len(pts) - 1):
        if d <= s[k + 1] or k == len(pts) - 2:
            f = (d - s[k]) / max(s[k + 1] - s[k], 1e-9)
            return tuple(u + (v - u) * f for u, v in zip(pts[k], pts[k + 1]))


def thin(pts):
    """획 점 사이를 MIN_STEP_MM 이상으로. 첫 점과 끝 점은 남긴다."""
    out = [pts[0]]
    for p in pts[1:-1]:
        if math.dist(p, out[-1]) >= MIN_STEP_MM:
            out.append(p)
    while len(out) > 1 and math.dist(out[-1], pts[-1]) < MIN_STEP_MM:
        out.pop()
    return out + [pts[-1]]


def join(strokes, height, limit=MAX_POINTS) -> Joined | None:
    """앞에서부터 점 수가 되는 만큼 이은 길. 두 획도 못 이으면 None (그 획은 예전 방식으로).
    진입·이탈점(첫 먹 높이 위 0.5 mm)은 획 첫·끝 점과 1 mm보다 가까워 점으로 넣지 않고 공중 길이 대신 지나간다."""
    pts, spans = [], []
    for entry, ink, exit_ in strokes:
        if len(ink) < 2 or math.dist(ink[0], ink[-1]) + sum(lengths(ink)[-1:]) < 2 * MIN_STEP_MM:
            break                                     # 점처럼 짧은 획은 잇지 않음
        ink = thin(ink)
        if pts:
            air = [p for p in arc(pts[-1], ink[0], height)]
            while air and math.dist(air[-1], ink[0]) < MIN_STEP_MM:
                air.pop()
            while air and math.dist(air[0], pts[-1]) < MIN_STEP_MM:
                air.pop(0)
        else:
            air = [up(entry, MIN_STEP_MM)]
        if len(pts) + len(air) + len(ink) + 1 > limit:
            break
        pts += air
        spans.append((len(pts), len(pts) + len(ink) - 1))
        pts += ink
        last = exit_
    if len(spans) < 2:
        return None
    pts.append(up(last, MIN_STEP_MM))
    s = lengths(pts)
    return Joined(pts, [(s[i], s[j]) for i, j in spans], s)


class Tracker:
    """지금 위치가 길의 어디쯤인지. 글자는 자기 길과 겹치고 가까이 지나가므로, 마지막으로 본 곳에서
    그동안 갈 수 있는 거리 안만 찾는다 (뒤로는 안 감)."""

    def __init__(self, path: Joined):
        self.path, self.k, self.s = path, 0, 0.0

    def update(self, p, reach):
        """→ (길을 따라 간 거리, 길에서 벗어난 거리). reach = 지난번 뒤로 갈 수 있는 최대 거리 [mm]"""
        pts, s = self.path.points, self.path.dist
        best = None
        for k in range(self.k, len(pts) - 1):
            if s[k] > self.s + reach:
                break
            a, b = pts[k], pts[k + 1]
            n2 = sum((v - u) ** 2 for u, v in zip(a, b))
            f = min(1.0, max(0.0, sum((q - u) * (v - u) for q, u, v in zip(p, a, b)) / n2))
            d = math.dist(p, [u + (v - u) * f for u, v in zip(a, b)])
            if best is None or d < best[0] - 1e-6:
                best = (d, k, s[k] + f * (s[k + 1] - s[k]))
        self.k, self.s = best[1], max(self.s, best[2])
        return self.s, best[0]


def brake_mm(v, low):
    """속도 v에서 low까지 늦추는 동안 가는 거리 [mm]"""
    return v * REACT_S + (v + low) / 2 * RAMP_S + 1.0


def slow(path: Joined, s, v, low):
    """거리 s에서 지금 속도 v로 갈 때 느리게 가야 하는지: 획 위와 이탈점까지, 그리고 다음 획 앞 제동 거리 안."""
    ahead = brake_mm(v, low)
    return any(a - ahead <= s <= b + 1.0 for a, b in path.strokes)
