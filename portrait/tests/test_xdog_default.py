"""기본 선화(v22.8)를 사이트에서 쓸 때: 따로 긋는 선이 미리보기·획에 같은 자리로 들어가고, 앞 사람 선이 남지 않음.
xdog_v22_* 는 xdog_portrait 함수를 바꿔 끼우므로 다른 테스트와 섞이지 않게 따로 띄운 프로세스에서 돈다."""
import subprocess
import sys
from pathlib import Path

CODE = """
import numpy as np, cv2
import xdog_default as D
X = D.X
big, seen_w = X.W, []
def fake(im, size, fast, scope):                      # 얼굴 계산 자리에: 턱선 하나가 나온 것처럼
    seen_w.append(X.W)
    m = np.zeros((size, size), bool); m[size // 2, size // 4:size // 2] = True
    D.V8._st['jaw'] = [np.c_[np.linspace(.3, .6, 40) * size, np.full(40, .8 * size)]]
    return im, m, [], size / 2, [0, size, 0, size], np.full((size, size), .4, np.float32)
D._draw = fake
im = np.full((640, 640, 3), 200, np.uint8)
pic, seen = D.live(im)
assert seen_w == [X.LIVE_W] and X.W == big            # 계산하는 동안만 크기를 맞춤
assert (pic[int(.8 * 640) - 3:int(.8 * 640) + 4].mean(2) < 140).any()      # 턱선이 미리보기에 보임
assert not D.V8._st                                   # 앞 사진 계산을 남기지 않음
st = D.convert(im, shown=seen, one=False, outline_mm=0)[2]
low = [q for q, _, _ in st if abs(q[:, 1].mean() / big - .8) < .01]
assert len(low) == 1 and abs(np.ptp(low[0][:, 0]) / big - .3) < .02        # 큰 그림에서도 같은 자리·길이, 한 번만
D.V8._st['jaw'] = [np.c_[np.linspace(100, 900, 40), np.full(40, 700.)]]    # 앞 사람 선이 남아 있어도
assert not X.ink_strokes(np.zeros((1440, 1440), bool), 1, 8, 30)           # 캐릭터·그림 획에 섞이지 않음
print('ok')
"""


def test_default_lines_follow_preview():
    r = subprocess.run([sys.executable, '-c', CODE], cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True, timeout=120)
    assert 'ok' in r.stdout, r.stderr[-1500:]
