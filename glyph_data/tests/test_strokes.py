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
    # Tegaki template counts, except team convention ㅈ 3, ㅊ 4 (ㅇ 1)
    assert standard_strokes('가') == 3
    assert standard_strokes('각') == 4
    assert standard_strokes('갈') == 6
    assert standard_strokes('자') == 5
    assert standard_strokes('차') == 6
    assert standard_strokes('짜') == 8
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


def _ji(dx=0):
    # ㅈ: bar, 삐침 from the bar's middle down-left, 파임 from the 삐침's middle down-right
    bar = line(120 + dx, -650, 420 + dx, -660)
    ppi = line(300 + dx, -655, 90 + dx, -330)
    pa = line(220 + dx, -500, 420 + dx, -340)
    return bar, ppi, pa


def test_reversed_ppi_is_x1_error():
    bar, ppi, pa = _ji()
    g = glyph(bar, ppi[::-1], pa, line(640, -820, 660, 100))
    status, err, rev, _ = check_glyph('지', g, standard_strokes('지'), None)
    assert any(e.startswith('X1') for e in err), err


def test_pa_before_ppi_is_x2_error_and_right_order_passes():
    bar, ppi, pa = _ji()
    stem = line(640, -820, 660, 100)
    status, err, _, _ = check_glyph('지', glyph(bar, pa, ppi, stem), standard_strokes('지'), None)
    assert any(e.startswith('X2') for e in err), err
    status, err, rev, _ = check_glyph('지', glyph(bar, ppi, pa, stem), standard_strokes('지'), None)
    assert err == [], (err, rev)


def test_double_consonant_second_letter_may_start_higher():
    # 짜: left ㅈ complete, then the right ㅈ starts at the top again (R4 skips ㄲㄸㅃㅆㅉ and clusters)
    l = _ji(); r = _ji(260)
    g = glyph(*l, *r, line(700, -820, 700, 100), line(700, -320, 860, -330))
    status, err, rev, _ = check_glyph('짜', g, standard_strokes('짜'), None)
    assert not any(e.startswith('R4') for e in err), err


def test_x3_pillar_crossing_and_fix():
    import importlib.util
    from pathlib import Path
    from gungseo_strokes.checker import pillar_crossings
    pillar = {'p': [[690, -800, 90], [690, -500, 90], [690, -200, 90], [690, 100, 60]], 'd': 0, 'a': 0}
    l_shape = {'p': [[150, -580, 70], [220, -400, 70], [240, -280, 70], [400, -300, 70]], 'd': 0, 'a': 0}
    carried = {'p': [[400, -300, 70], [600, -320, 70], [780, -320, 60], [850, -330, 80]], 'd': 0, 'a': 0}
    g = {'w': 910, 't': 1, 's': [l_shape, pillar, carried]}          # '나' as Tegaki made it
    assert pillar_crossings([s['p'] for s in g['s']]) == [(2, 1)]
    spec = importlib.util.spec_from_file_location('fx', Path(__file__).resolve().parents[1] / 'scripts/fix_pillar_crossing.py')
    fx = importlib.util.module_from_spec(spec); spec.loader.exec_module(fx)
    ng = fx.fix_glyph('나', g)
    S = [s['p'] for s in ng['s']]
    assert len(S) == 3 and pillar_crossings(S) == []
    assert S[0][-1][0] < 690 and S[0][0] == [150, -580, 70]            # ㄴ ends at the pillar
    assert S[1] == pillar['p']                                          # then the pillar
    assert S[2][0][0] == 690 and S[2][-1] == [850, -330, 80]            # tick starts at the pillar
    assert fx.fix_glyph('누', g) is None                                # no pillar vowel: untouched


def test_x4_hook_reversal_and_fix():
    import importlib.util
    from pathlib import Path
    from gungseo_strokes.checker import hook_reversals
    top = {'p': [[250, -660, 70], [450, -655, 70], [650, -690, 60]], 'd': 0, 'a': 0}
    hook = {'p': [[650, -530, 60], [450, -500, 70], [260, -500, 70], [250, -400, 70], [260, -300, 70], [460, -300, 70]], 'd': 0, 'a': 0}
    bottom = {'p': [[50, -100, 70], [450, -90, 70], [810, -110, 60]], 'd': 0, 'a': 0}
    g = {'w': 900, 't': 1, 's': [top, hook, bottom]}                    # '트' as Tegaki made it
    assert hook_reversals([s['p'] for s in g['s']]) == [(1, 2)]
    ring = [[500, -700, 60], [300, -690, 60], [250, -500, 60], [400, -350, 60], [600, -450, 60], [560, -680, 60]]
    assert hook_reversals([ring]) == []                                  # ㅇ loop: not counted
    spec = importlib.util.spec_from_file_location('fh', Path(__file__).resolve().parents[1] / 'scripts/fix_hook_stroke.py')
    fh = importlib.util.module_from_spec(spec); spec.loader.exec_module(fh)
    ng = fh.fix_glyph('트', g)
    S = [s['p'] for s in ng['s']]
    assert len(S) == 4 and hook_reversals(S) == []
    assert S[1] == [[260, -500, 70], [450, -500, 70], [650, -530, 60]]  # bar left -> right
    assert S[2][0] == [260, -500, 70] and S[2][-1] == [460, -300, 70]   # then ㄴ from its left end
    assert fh.fix_glyph('나', g) is None                                 # no ㄷㄸㅌㄹ: untouched


def test_r1_fewer_strokes_is_error():
    # 2026-12-13: 이어 쓴 획(획 수 부족)도 오류. '으' = ㅇ + ㅡ 2획인데 ㅡ만 1획.
    bar = [[150, -300, 60], [450, -300, 60], [750, -300, 60]]
    g = {'s': [{'p': bar}]}
    status, err, rev, _ = check_glyph('으', g, standard_strokes('으'), None)
    assert status == '오류' and any(e.startswith('R1 획 수 1<2') for e in err), (status, err, rev)


def _won():
    # 원: ㅇ, ㅡ, ㅜ 세로(받침 높이까지 내려옴), ㅓ 곁획, 기둥, 받침 ㄴ
    o = [[350 + 120 * np.cos(t), -700 + 100 * np.sin(t), 50] for t in np.linspace(-np.pi / 2, 1.5 * np.pi, 30)]
    bar = line(100, -450, 600, -460)
    leg = line(350, -455, 330, -100)
    tick = line(560, -350, 700, -350)
    stem = line(750, -850, 750, -150)
    nieun = line(300, -200, 300, 50) + line(300, 50, 700, 50)[1:]
    return o, bar, leg, tick, stem, nieun


def test_r3_low_vowel_leg_is_not_final():
    # 12/14: ㅝ의 ㅜ 세로가 받침 높이까지 내려와도 받침 획이 아님 (원 윈 R3 오탐)
    _, err, _, _ = check_glyph('원', glyph(*_won()), 6, None)
    assert not any(e.startswith('R3') for e in err)


def _mich(dot_first):
    # 및: ㅁ(왼 세로, ㄱ, 아래 가로), 기둥, 받침 ㅊ(점, 가로, 삐침, 파임)
    m = [line(100, -700, 110, -400), line(100, -700, 400, -700) + line(400, -700, 390, -420)[1:], line(110, -410, 390, -410)]
    stem = line(800, -850, 800, -330)
    dot = line(580, -330, 610, -290, n=6)
    cbar = line(430, -250, 760, -260)
    ppi = line(600, -255, 420, 50)
    pa = line(560, -150, 760, 40)
    seq = m + ([dot, stem] if dot_first else [stem, dot]) + [cbar, ppi, pa]
    return glyph(*seq)


def test_r3_final_chieut_dot_is_final():
    # 12/14: 받침 ㅊ 점은 받침 — 기둥 뒤에 와야 맞음(및 빛 많), 기둥보다 먼저 오면 오류
    _, ok, _, _ = check_glyph('및', _mich(dot_first=False), 8, None)
    _, bad, _, _ = check_glyph('및', _mich(dot_first=True), 8, None)
    assert not any(e.startswith('R3') for e in ok)
    assert any(e.startswith('R3') for e in bad)


def _ben(deg):
    """벤 = 실제 획 배치를 단순화한 8획. 3획(ㅂ 가운데 가로)의 기울기만 바꾼다."""
    r = np.radians(deg)
    return glyph(line(71, -590, 169, -256), line(290, -651, 354, -308),
                 line(159, -416, 159 + 120 * np.cos(r), -416 + 120 * np.sin(r)),
                 line(167, -285, 344, -311), line(360, -485, 553, -479),
                 line(550, -757, 542, -174), line(700, -815, 698, -120), line(350, -100, 725, -4))


def test_ben_slanted_bar_exception_is_narrow():
    has = lambda g, c='벤', n=3: [e for e in check_glyph(c, g, 8, None)[1] if e.startswith((f'R2 {n}획', f'X1 {n}획'))]
    assert has(_ben(-33)) == []                      # 벤 3획만 허용
    assert len(has(_ben(-33), '벨')) == 2            # 다른 글자는 그대로 오류
    assert len(has(_ben(-45))) == 2                  # −40°보다 가파르면 오류
    g = _ben(-33); g['s'][1], g['s'][2] = g['s'][2], g['s'][1]
    assert len(has(g, n=2)) == 2                     # 같은 모양이라도 다른 순번이면 오류
