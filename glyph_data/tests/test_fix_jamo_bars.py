import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from fix_jamo_bars import (_bar_first, _bieup_split, _fold_duplicates, _join_heads, _mieum_split,  # noqa: E402
                           manual_edit, rebuild, split_pillar, split_ticks)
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


def test_mieum_nieun_first_is_cut_and_reordered():
    # 궁서체 ㅁ: ㄴ (left vertical + bottom bar) first, then ㄱ  ->  answer [↓, →↓, →], same ink
    nieun = line((100, 0), (100, 200), (300, 200)); giyeok = line((100, 0), (300, 0), (300, 200))
    r = _mieum_split([nieun, giyeok])
    assert r is not None and [J.code(a) for a in r] == ['↓', '→↓', '→']


def test_mieum_bottom_bar_drawn_backwards_is_turned():
    # ㄱ runs on into the bottom bar right→left: cut at the ↓← corner, the bar is turned to →
    left = line((100, 0), (100, 200)); g = line((100, 0), (300, 0), (300, 200), (100, 200))
    r = _mieum_split([left, g])
    assert r is not None and [J.code(a) for a in r] == ['↓', '→↓', '→']
    assert r[2][0, 0] < r[2][-1, 0]


def test_bieup_split_keeps_ink_and_orders_bars_after_verticals():
    left = line((100, 0), (100, 300), (300, 300)); right = line((300, -20), (300, 300)); mid = line((100, 150), (300, 150))
    r = _bieup_split([left, right, mid])
    assert r is not None and [J.code(a) for a in r] == ['↓', '↓', '→', '→']
    assert r[2][:, 1].mean() < r[3][:, 1].mean()


def test_fold_duplicate_keeps_corner_width():
    host = line((0, 0), (300, 0), w=40.0); dup = line((280, 0), (300, 0), w=90.0)
    out = _fold_duplicates([host, dup])
    assert len(out) == 1 and out[0][:, 2].max() >= 90.0


def test_join_head_dot_onto_vertical():
    dot = line((0, 0), (5, 0)); vert = line((40, 0), (40, 300))
    out = _join_heads([dot, vert])
    assert len(out) == 1 and out[0][0, 0] == 0


def test_u_bar_pieces_joined_and_bar_before_tick():
    tick = line((150, 0), (150, 200)); a = line((0, 0), (150, 0)); b = line((150, 0), (300, 0))
    out = _bar_first([tick, a, b])
    assert len(out) == 2 and J.code(out[0]) == '→' and J.code(out[1]) == '↓'


def test_hieut_two_half_rings_become_one_ccw_ring_and_tail():
    from fix_jamo_bars import _hieut
    t = np.linspace(0, np.pi, 40)
    cx, cy, r = 200.0, 300.0, 80.0
    left = np.c_[cx - r * np.sin(t), cy - r * np.cos(t), np.full(40, 40.0)]           # top → left → bottom
    right = np.c_[cx + r * np.sin(t), cy - r * np.cos(t), np.full(40, 40.0)]          # top → right → bottom
    right = np.vstack([right, line((cx, cy + r), (cx, cy + r + 150), w=40.0)])        # + tail down (ㅗ 세로)
    out = _hieut([line((150, 100), (250, 100)), line((80, 180), (320, 180)), left, right])
    assert out is not None and len(out) == 4
    ring = out[2]
    assert abs(ring[0, 1] - (cy - r)) < 20                    # starts at the top
    assert ring[3, 0] < ring[0, 0]                            # goes left first (counter-clockwise on screen)
    assert J.code(out[3]) == '↓'


def test_short_slanted_dot_reads_as_one_direction():
    # ㅗ 점: a short ↘ stroke (53°) used to read '→' (the ↓ part < 60 fu was dropped); now the chord decides
    dot = line((474, -442), (537, -400), (541, -351))
    assert J.code(dot) == '↓'
    stair = line((313, -504), (346, -456), (403, -417), (409, -358))     # ㅚ 점 read '↓→↓' before
    assert J.code(stair) == '↓'
