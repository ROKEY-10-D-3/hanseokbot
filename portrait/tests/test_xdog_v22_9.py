"""v22.9: 안광 자리에 먹이 들어가지 않고, 사진에 밝은 점이 없으면 안광을 만들지 않음. 다른 테스트와 섞이지 않게 따로 띄운 프로세스."""
import subprocess
import sys
from pathlib import Path

CODE = """
import numpy as np, cv2
import xdog_v22_9 as N
o, r = np.array([100., 100.]), 5.
q = np.c_[np.linspace(60, 140, 30), np.full(30, 101.)]; far = np.c_[np.linspace(60, 140, 30), np.full(30, 200.)]
st = N.keep_lights([(q, np.full(30, 8.), 'line'), (far, np.full(30, 8.), 'line')], [o], r)
assert all((np.linalg.norm(a - o, axis=1) >= r + w / 2 - 1e-6).all() for a, w, _ in st)
assert any(a is far for a, _, _ in st)                       # 먼 획은 그대로
lm = np.zeros((478, 2)); lm[0] = 0, 0; lm[1] = 1000, 0
for e, c, x in ((N.EYES[0], 468, 300), (N.EYES[1], 473, 700)):
    a = np.linspace(np.pi, 3 * np.pi, 17)[:-1]; lm[e] = np.c_[x + 90 * np.cos(a), 300 + 40 * np.sin(a)]
    lm[c] = x, 300; lm[c + 1:c + 5] = np.array([[35, 0], [0, 35], [-35, 0], [0, -35]]) + (x, 300)
im = np.full((600, 1000, 3), 220, np.uint8)
for x in (300, 700): cv2.circle(im, (x, 300), 35, (40, 40, 40), -1)
m = np.zeros((600, 1000), bool)
assert N.lights(im, lm, m, 96)[0] == []                      # 밝은 점이 없으면 없음
cv2.circle(im, (305, 292), 7, (255, 255, 255), -1)
got = N.lights(im, lm, m, 96)[0]
assert len(got) == 1 and np.linalg.norm(got[0] - (305, 292)) < 12
assert N.zone(lm, m.shape)[300, 300]
lm[N.EYES[0], 1] = 300
assert not N.zone(lm, m.shape)[300, 300]                     # 감은 눈은 건드리지 않음
print('ok')
"""


def test_eye_light():
    r = subprocess.run([sys.executable, '-c', CODE], cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True, timeout=120)
    assert 'ok' in r.stdout, r.stderr[-1500:]
