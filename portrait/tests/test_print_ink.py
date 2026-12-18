"""print_ink: 획 엔진이 목표 진하기를 따라가고 동선이 획을 빠뜨리지 않는지 (모델·사진 없이)"""
import ctypes as C
import shutil
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import print_ink as P  # noqa: E402


@pytest.mark.skipif(not shutil.which('gcc'), reason='gcc 없음')
def test_engine_follows_tone():
    H, W = 320, 480
    T = np.tile(np.linspace(0, .9, W, dtype=np.float32), (H, 1))
    f = lambda v: np.full((H, W), v, np.float32)
    sg = np.clip(.4 * 2 / np.maximum(T, .02), 1.5, 10).astype(np.float32)
    arrs = [T.copy(), sg, f(0), f(1), f(8)]
    fp, out, ln, z = C.POINTER(C.c_float), np.zeros(3 * 200000, np.float32), np.zeros(5000, np.int32), np.ones((H, W), np.uint8)
    n = P.engine().run(W, H, *(a.ctypes.data_as(fp) for a in arrs), z.ctypes.data, 2., .62, 1.5, 7., 5000, 200000,
                       out.ctypes.data_as(fp), ln.ctypes.data, 60, 900)
    sts = np.split(out[:3 * ln[:n].sum()].reshape(-1, 3) / P.R, np.cumsum(ln[:n])[:-1])
    pic = 1 - P.render(sts, W / P.R, H / P.R).astype(float) / 255
    got = [pic[:, int(a * W):int((a + .25) * W)].mean() for a in (0, .25, .5, .75)]
    assert n > 20 and got == sorted(got)
    assert abs(got[1] - .34) < .18 and abs(got[2] - .56) < .18               # 중간 밝기는 목표보다 조금 진하게 나옴


def test_route_keeps_all_strokes():
    rng = np.random.default_rng(0)
    sts = [np.c_[rng.uniform(0, 50, (3, 2)), np.full(3, .2)] for _ in range(40)]
    out = P.route(sts)
    key = lambda q: min(tuple(q[0]), tuple(q[-1]))
    assert sorted(map(key, out)) == sorted(map(key, sts))


def test_stipple_denser_where_darker():
    D = np.zeros((200, 400), np.float32)
    D[:, :200], D[:, 200:] = .08, .3
    x = np.array(P.stipple(D))[:, 0]
    assert (x >= 200).sum() > 2 * (x < 200).sum() > 0
