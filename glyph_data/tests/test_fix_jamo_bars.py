import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from fix_jamo_bars import manual_edit, rebuild, split_pillar, split_ticks  # noqa: E402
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


def test_nieun_curl_left_below_bar_is_trimmed():
    # 궁서체 ㄴ: the ↓ curls left past where the bottom bar starts (티) -> ↓→, no ←
    s = [line((100, 0), (400, 0)), line((100, 150), (400, 150)),
         line((150, 160), (160, 330), (110, 345), (150, 320), (400, 330))]
    r = rebuild('ㅌ', s)
    assert r is not None and [J.code(a) for a in r] == ['→', '→', '↓→']


def test_vowel_tick_cut_off_consonant_and_ordered():
    # 룡: ㄹ bottom bar drawn on into the right ㅛ tick; left tick and the long bar come after
    lo = line((100, 300), (400, 300), (420, 480))
    S = [line((100, 0), (400, 0)), lo, line((250, 320), (250, 480)), line((0, 500), (800, 500))]
    out, ticks = split_ticks(S, 'ㅛ')
    assert len(out) == 5 and ticks == {3}
    assert out[2][:, 0].mean() < out[3][:, 0].mean()        # left tick before the cut-off right tick


def test_pillar_cut_at_batchim_and_crossing_tick_moved_after_pillar():
    # 탈: ㅌ bottom bar runs across the ㅏ pillar into the tick; the pillar runs on into 받침 ㄹ
    tbar = line((100, 300), (600, 300), (750, 300))
    pillar = line((600, 0), (600, 600), (600, 800))
    rtop = line((300, 600), (590, 600))
    out, vp = split_pillar([line((100, 0), (400, 0)), tbar, pillar, rtop], 'ㅏ', 'ㄹ')
    assert len(out) == 6
    assert out[1][:, 0].max() <= 605                         # ㅌ bar ends at the pillar
    assert out[2][-1, 1] < 620 and out[3][0, 0] >= 595       # pillar, then the tick
    assert vp == {2, 3}


def test_bieup_nieun_shape_becomes_two_verticals_two_bars():
    # ㅂ drawn as ㄴ (left ↓ + bottom →), then right ↓ with the middle bar ← back
    s = [line((100, 0), (100, 300), (400, 300)), line((400, 0), (400, 150), (100, 150))]
    r = rebuild('ㅂ', s)
    assert r is not None and [J.code(a) for a in r] == ['↓', '↓', '→', '→']


def test_manual_edit_cut_join_order():
    g = {'s': [{'p': line((0, 0), (0, 200), (0, 100), (100, 100)).tolist()}, {'p': line((300, 0), (300, 100)).tolist()},
               {'p': line((300, 110), (300, 200)).tolist()}]}
    ops = [('cut', (0, 200), (0, 100)), ('join', (300, 100), (300, 110)), ('order', [(300, 0), (0, 0), (0, 100)])]
    out = manual_edit(g, ops)
    assert [J.code(q['p']) for q in out['s']] == ['↓', '↓', '→']
    assert manual_edit(g, [('head', (999, 999))]) is None        # anchor not found -> no edit
