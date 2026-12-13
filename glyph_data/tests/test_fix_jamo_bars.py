import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from fix_jamo_bars import rebuild  # noqa: E402
import jamo_answer as J  # noqa: E402


def line(*pts, w=60.0, step=10.0):
    out = []
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        n = max(1, int(np.hypot(x1 - x0, y1 - y0) / step))
        out += [[x0 + (x1 - x0) * k / n, y0 + (y1 - y0) * k / n, w] for k in range(n)]
    out.append([*pts[-1], w])
    return np.array(out, float)


def test_rieul_one_stroke_becomes_giyeok_bar_nieun():
    # ㄹ in one stroke: → ↓ ← (middle bar right→left) ↓ →
    one = line((100, 0), (400, 0), (400, 150), (100, 150), (100, 300), (400, 300))
    r = rebuild('ㄹ', [one])
    assert r is not None and [J.code(a) for a in r] == ['→↓', '→', '↓→']


def test_digeut_nieun_first_becomes_bar_then_nieun():
    nieun = line((100, 20), (100, 300), (400, 300))
    bar = line((100, 0), (400, 0))
    r = rebuild('ㄷ', [nieun, bar])                  # 대: ㄴ written before ㅡ
    assert r is not None and [J.code(a) for a in r] == ['→', '↓→']


def test_tieut_three_strokes():
    s = [line((100, 0), (400, 0)), line((100, 150), (400, 150), (380, 160)), line((100, 160), (100, 300), (400, 300))]
    r = rebuild('ㅌ', s)
    assert r is not None and [J.code(a) for a in r] == ['→', '→', '↓→']
