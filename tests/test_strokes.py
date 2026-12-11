"""Regression tests for gungseo_strokes (synthetic glyphs, no generated outputs needed)."""
import numpy as np
import pytest

from gungseo_strokes.hangul import decompose, standard_strokes
from gungseo_strokes.checker import check_glyph
from gungseo_strokes.reference import f2, f3
from gungseo_strokes.postprocess import process


def line(x1, y1, x2, y2, w=60, n=20):
    return [[x1 + (x2 - x1) * t, y1 + (y2 - y1) * t, w] for t in np.linspace(0, 1, n)]


def glyph(*strokes):
    return {'w': 910, 's': [{'p': s} for s in strokes]}


def test_decompose_and_standard_counts():
    assert decompose('각') == ('ㄱ', 'ㅏ', 'ㄱ')
    assert decompose('가') == ('ㄱ', 'ㅏ', '')
    # Tegaki template convention: ㅈ 2, ㅊ 3, ㅇ 1
    assert standard_strokes('가') == 3
    assert standard_strokes('각') == 4
    assert standard_strokes('갈') == 6
    assert standard_strokes('자') == 4
    assert standard_strokes('차') == 5
    assert standard_strokes('왜') == 1 + 2 + 3
    with pytest.raises(ValueError):
        decompose('A')


def test_correct_ui_passes():
    # 으: ㅇ ring counter-clockwise from the top (y down), then ㅡ left→right
    t = np.linspace(0, 2 * np.pi, 40)
    ring = [[455 - 150 * np.sin(a), -650 - 150 * np.cos(a), 60] for a in t]
    g = glyph(ring, line(100, -250, 820, -260))
    status, err, rev, _ = check_glyph('으', g, standard_strokes('으'), None)
    assert err == [] and status == '통과', (err, rev)


def test_reversed_horizontal_is_error():
    t = np.linspace(0, 2 * np.pi, 40)
    ring = [[455 - 150 * np.sin(a), -650 - 150 * np.cos(a), 60] for a in t]
    g = glyph(ring, line(820, -260, 100, -250))
    status, err, _, _ = check_glyph('으', g, 2, None)
    assert status == '오류' and any(e.startswith('R2') for e in err)


def test_upward_vertical_is_error():
    g = glyph(line(200, -700, 300, -700), line(700, 50, 700, -800))  # 이-like stem drawn bottom→top
    status, err, _, _ = check_glyph('이', g, 2, None)
    assert any(e.startswith('R2') for e in err)


def test_stem_running_back_into_horizontal_is_error_and_split_by_f2():
    # stem down, then turns back left along a bar (각: ㅏ stem + reversed final bar)
    p = line(690, -800, 690, -300, n=30) + line(690, -280, 300, -260, n=25)[1:]
    status, err, _, _ = check_glyph('가', glyph(line(100, -700, 400, -700), p), 3, None)
    assert any(e.startswith('R2b') for e in err)
    pieces = f2(np.asarray(p))
    assert len(pieces) == 2
    assert pieces[1][-1, 0] > pieces[1][0, 0]  # horizontal piece now runs left→right


def test_f3_reverses_whole_reversed_stroke():
    a = np.asarray(line(800, -300, 100, -300))
    assert f3(a)[0, 0] < f3(a)[-1, 0]


def test_final_before_vowel_is_order_error():
    ga = [line(100, -800, 400, -800), line(400, -800, 300, -550)]  # ㄱ (shape only)
    final = line(150, 0, 800, 0)                                     # 받침 bar
    stem = line(700, -850, 700, -350)
    tick = line(700, -600, 850, -600)
    g = glyph(ga[0], final, stem, tick)
    status, err, _, _ = check_glyph('긍', g, 4, None)
    assert any(e.startswith('R3') for e in err)


def test_postprocess_cuts_short_retrace_only():
    out = line(100, -400, 500, -400, n=40)
    back = line(500, -400, 460, -400, n=5)[1:]          # 40 fu out-and-back spike
    cont = line(460, -400, 460, -100, n=30)[1:]
    g = glyph(out + back + cont)
    p = process(g, drop=False, cut=True)['s'][0]['p']
    assert len(p) < len(out + back + cont)
    xs = [q[0] for q in p]
    assert max(xs) < 500 + 1e-6
