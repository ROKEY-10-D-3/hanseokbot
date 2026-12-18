"""v22.10: 뜬 눈의 눈동자는 안광을 비운 고리 한 획으로, 덮이는 토막은 빼고 눈꺼풀은 둔다. 감은 눈·눈동자가 안 보이는 눈은 그대로. 따로 띄운 프로세스."""
import subprocess
import sys
from pathlib import Path

CODE = """
import numpy as np, cv2
import xdog_v22_10 as D
N, X = D.N, D.X
lm = np.zeros((478, 2)); lm[0] = 0, 0; lm[1] = 1000, 0; lm[10] = 500, 0; lm[152] = 500, 600
for e, c, x in ((N.EYES[0], 468, 300), (N.EYES[1], 473, 700)):
    a = np.linspace(np.pi, 3 * np.pi, 17)[:-1]; lm[e] = np.c_[x + 90 * np.cos(a), 300 + 40 * np.sin(a)]
    lm[c] = x, 300; lm[c + 1:c + 5] = np.array([[35, 0], [0, 35], [-35, 0], [0, -35]]) + (x, 300)
im = np.full((600, 1000, 3), 220, np.uint8)
mm = .05
assert D.eyes(im, lm, mm) == []                              # 눈동자가 안 보이면(흰자와 밝기 같음) 만들지 않음
for x in (300, 700): cv2.circle(im, (x, 300), 35, (40, 40, 40), -1)
bit = np.c_[np.linspace(290, 310, 9), np.full(9, 303.)]; lid = np.c_[np.linspace(215, 385, 30), np.full(30, 258.)]
N.convert = lambda *a, **k: (im, None, [(bit, np.full(9, 14.), 'line'), (lid, np.full(30, 14.), 'line')], [], mm)
X.locate = lambda c: lm


def ink(p, strokes, mm):                                      # 로봇이 잇는 곡선대로 칠한 먹 [px]
    m = np.zeros(im.shape[:2], np.uint8)
    for q, w in strokes:
        assert np.linalg.norm(np.diff(q, axis=0), axis=1).min() * mm >= 1.05      # 로봇이 점을 버리지 않는 간격
        assert w.min() * mm >= .5 and w.max() * mm <= 1.95
        z, v = D.curve(q * mm, w * mm)
        for a, b, k in zip(z, z[1:], v[1:]): cv2.line(m, tuple(int(t) for t in a / mm), tuple(int(t) for t in b / mm), 1, max(1, round(k / mm)))
    return m > 0


got = D.eyes(im, lm, mm)
assert len(got) == 2 and all(g[3] is None for g in got)      # 사진에 밝은 점이 없으면 안광을 만들지 않음
for iris, p, d, light in got:
    m = ink(p, D.fill(iris, p, light, mm), mm)
    assert (m & iris).sum() > .88 * iris.sum() and (m & ~iris).sum() < .25 * iris.sum()      # 보이는 영역만큼만
    assert m[int(p[1]) - 3:int(p[1]) + 4, int(p[0]) - 3:int(p[0]) + 4].all()                  # 가운데가 안광처럼 비지 않음
st = D.convert(im)[2]
assert not any(q is bit for q, _, _ in st) and any(np.ptp(q[:, 0]) > 150 for q, _, _ in st)    # 눈동자 토막은 빼고 눈꺼풀은 남김
assert len(D.convert(im, scope=X.PICTURE)[2]) == 2            # 캐릭터·그림에는 넣지 않음
for x in (300, 700): cv2.circle(im, (x + 8, 292), 5, (255, 255, 255), -1)                 # 사진에 안광
for (iris, p, d, light), x in zip(D.eyes(im, lm, mm), (300, 700)):
    assert np.linalg.norm(light[0] - (x + 8, 292)) < 2 and 3 < light[1] < 8                # 사진의 자리·크기 그대로
    m = ink(p, D.fill(iris, p, light, mm), mm)
    assert not m[int(light[0][1]), int(light[0][0])] and (m & iris).sum() > .75 * iris.sum()
both = np.r_[np.c_[np.linspace(340, 302, 20), np.linspace(300, 302, 20)], np.c_[np.linspace(298, 230, 20), np.full(20, 303.)]]
left = D.outside((both, np.full(40, 14.), 'line'), (300, 300), 34, 1.2 / mm)
assert len(left) == 1 and left[0][0][:, 0].max() < 268 and left[0][0][:, 0].min() < 232     # 이어진 눈꺼풀은 남김
for k in (.4, .7, 1.4):                                       # 눈이 작든 크든 그릴 수 있음
    for iris, p, d, light in D.eyes(im, lm, mm * k): ink(p, D.fill(iris, p, light, mm * k), mm * k)
lm[N.EYES[0], 1] = 300
assert len(D.eyes(im, lm, mm)) == 1                          # 감은 눈
print('ok')
"""


def test_pupils_follow_photo():
    r = subprocess.run([sys.executable, '-c', CODE], cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True, timeout=120)
    assert 'ok' in r.stdout, r.stderr[-1500:]
