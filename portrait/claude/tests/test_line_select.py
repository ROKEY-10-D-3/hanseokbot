"""line_select (v23): 후보에서 고르기만 하는지 (모델·사진 없이)."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import line_select as L  # noqa: E402

SH, FW, MM = (600, 600), 300., 96 / 1440


def P():
    return {'im': np.zeros((*SH, 3), np.uint8), 'fw': FW, 'mm': MM, 'lm': None, 'gray': np.zeros(SH, np.float32)}


def seg(y, part, a=50, b=500, power=.5):
    x = np.arange(a, b)
    return {'source': 0, 'layer': 'xdog', 'part': part, 'power': power, 'pix': np.column_stack([x, np.full(len(x), y)])}


def test_close_lines_keep_the_important_one():
    keep, drop = L.select([seg(100, 'hair'), seg(108, 'lid')], P(), L.Opt())
    assert [s['part'] for s in keep] == ['lid'] and any(d['part'] == 'hair' for d in drop)


def test_selected_pixels_are_subset_of_candidates():
    S = [seg(100, 'face'), seg(100, 'hair', 300, 590), seg(200, 'neck'), seg(300, 'hair', 50, 60)]
    E = {tuple(p) for s in S for p in s['pix']}
    keep, _ = L.select(S, P(), L.Opt())
    assert keep and all(tuple(p) in E for s in keep for p in s['pix'])


def test_gap_is_not_joined():
    m = np.zeros(SH, bool); m[100:108, 50:200] = m[100:108, 215:400] = True
    assert len(L.trace(m)) == 2


def test_vector_stays_near_and_check_rejects_new_line():
    o = L.Opt(); t = np.linspace(0, 6, 400)
    p = np.unique(np.rint(np.column_stack([50 + 70 * t, 300 + 60 * np.sin(t)])).astype(int), axis=0)
    q, w = L.vector({'pix': p, 'w': 1.2}, MM, o)
    assert L.gap_to(q, p.astype(float)) * MM <= o.tol and w.min() * MM >= o.lo - 1e-6
    new = np.array([[50., 50.], [400., 60.]])
    assert L.check([(q, w, 'face'), (new, np.ones(2), 'face')], [{'path': p}], SH, MM, o) == [1]
