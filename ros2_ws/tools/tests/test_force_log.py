"""force_log.py (E5 1단계 힘 기록) and write_text_tilt step depths, no robot."""
import math
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import force_log as FL  # noqa: E402
import write_text_tilt as WT  # noqa: E402


def fake_stroke(k, press_n_per_mm=-2.0, noise=0.05):
    """Air entry (depth -1) → paper 0..2 mm → air exit; Fz = base + press × depth on paper, small alternating noise."""
    flog, base = [], [0.0, 0.0, 10.0]
    depths = [-1.0, -0.6, 0.0, 0.5, 1.0, 1.5, 2.0, 1.0, -0.6, -1.0]
    for i, d in enumerate(depths):
        fz = base[2] + (press_n_per_mm * d if d > 0 else 0.0) + (noise if i % 2 else -noise)
        flog.append((100.0 + 0.05 * i, 1.0, 2.0, -d, 0.0, 0.0, fz))      # z = -depth so depth_fn can invert it
    return FL.stroke_rows(k, flog, base, 0.03, lambda x, y, z: -z, 2.0)


def test_rows_roundtrip(tmp_path):
    rows = fake_stroke(1) + fake_stroke(2)
    p = FL.write_csv(tmp_path / 'f.csv', {'text': '이'}, rows)
    back = FL.read_csv(p)
    assert len(back) == 20 and back[10]['stroke'] == 2
    assert back[0]['t_s'] == 0.0 and math.isclose(back[6]['dfz'], -4.05, abs_tol=1e-3)


def test_summary_separates_pressing_from_air():
    s = FL.summarize(fake_stroke(1))
    assert s['air']['abs_p99'] < 0.1
    assert s['sign'] == -1 and s['sep'] > 3
    assert 'Fz가 − (아래로)' in FL.report(s) and '확실히 구분됨' in FL.report(s)


def test_summary_noise_buries_signal():
    s = FL.summarize(fake_stroke(1, press_n_per_mm=-0.02, noise=0.3))
    assert s['sep'] < 1.5 and '잡음에 묻힘' in FL.report(s)


def test_stroke_line_air_only():
    rows = [r for r in fake_stroke(1) if r['depth_mm'] < 0]
    assert '허공' in FL.stroke_line(1, rows)


def test_nan_readings_skipped():
    rows = fake_stroke(1)
    rows[3]['dfz'] = math.nan
    s = FL.summarize(rows)
    assert s['n_nan'] == 1 and s['n'] == 9


def test_step_depths():
    assert WT.step_depths('0,1,2', 2.2) == [0, 1, 2]
    assert WT.step_depths('0,2,3.5', 2.2, allow_deep=3.5)[-1] == 3.5
    for bad, deep in (('0,2.5', None), ('0,3.6', 3.5), ('1,0', None), ('-1,0', None), ('0,1', 6.0)):
        with pytest.raises(SystemExit):
            WT.step_depths(bad, 2.2, deep)


def test_step_points_going_down():
    ws = {'workspace': {'size_mm': [210.0, 148.0], 'margin_mm': 25}}
    pts = WT.step_points(ws, None, 8.0, 8)
    assert pts[0] == (175.0, 113.0) and pts[-1] == (175.0, 57.0)      # writing area top-right, 10 mm in; down 8 mm each
    assert WT.step_points(ws, (160.0, 113.0), 10.0, 8)[-1] == (160.0, 43.0)   # 12/15 second run: left column
    with pytest.raises(SystemExit):
        WT.step_points(ws, None, 15.0, 8)                                 # last dot would reach the bottom margin


def step_rows(k_per_mm, knee=2.2, k_deep=0.0, sd=0.05, back=0.1):
    """Per dot: base (drifting), press = base + k·depth (+ k_deep·(depth − knee) past the knee), after = base + back."""
    rows = []
    for i, d in enumerate((0, 0.5, 1, 1.5, 2, 2.5, 3, 3.5), 1):
        b = 1.5 - 0.2 * i
        dfz = k_per_mm * d + k_deep * max(0.0, d - knee)
        for way, fz, dd in (('base', b, -3.0), ('press', b + dfz, float(d)), ('after', b + back, -3.0)):
            rows.append({'way': way, 'dot': i, 'depth_cmd': dd, 'depth_mm': dd, 'z': 0.0, 'n': 20, 'fx': 0.0,
                         'fy': 0.0, 'fz': fz, 'fz_sd': sd, 'dfz': fz - b})
    return rows


def test_steps_report(tmp_path):
    p = FL.write_steps(tmp_path / 'force_steps_x.csv', {'n': 20}, step_rows(0.3, k_deep=4.0))
    back = FL.read_steps(p)
    assert back[1]['way'] == 'press' and back[1]['dot'] == 1
    txt = FL.steps_report(back, 2.2)
    assert '문턱 후보' in txt and '2.5 mm부터 힘으로' in txt
    assert '힘으로는 못 잡음' in FL.steps_report(step_rows(0.1, back=0.3), 2.2)   # no knee, deep within normal + 3 x noise
    shallow = [r for r in step_rows(0.3) if r['depth_cmd'] <= 2.2]
    assert '--allow-deep' in FL.steps_report(shallow, 2.2)


# ---------- E5 과도한 누름 감시 (쓰는 중) ----------
import dsr_robot as DR  # noqa: E402


def test_force_guard_needs_hold():
    g = DR.ForceGuard(base_fz=2.0, limit=2.5, hold_s=0.1, where='획 1')
    g.check(0.00, 5.0, (0, 0, 0))                 # one spike above: not yet
    g.check(0.05, 3.0, (0, 0, 0))                 # back under the limit → timer reset
    g.check(0.10, 5.0, (0, 0, 0))
    g.check(0.15, 5.0, (0, 0, 0))
    with pytest.raises(DR.OverPress) as e:
        g.check(0.21, 5.0, (1.0, 2.0, 3.0))       # above for 0.11 s
    assert e.value.dfz == pytest.approx(3.0) and '획 1' in str(e.value)


def test_force_guard_ignores_minus_side_and_nan():
    g = DR.ForceGuard(2.0, 2.5, 0.1, '획 1')
    for i in range(50):                            # moving: friction pulls the estimate down by several N
        g.check(i * 0.01, -3.0, (0, 0, 0))
    g.check(0.6, math.nan, (0, 0, 0))
    assert g.peak == pytest.approx(-5.0)


def test_force_guard_skips_fast_descent_but_not_steady_press():
    """12/20: 종이로 빠르게 내려가는 동안의 + 튐은 세지 않고, 같은 높이·천천히 내려갈 때의 누름은 멈춘다."""
    g = DR.ForceGuard(0.0, 1.2, 0.1, '획 1')
    for i in range(30):                            # 10 mm/s down, +1.6 N for 0.3 s: skipped
        g.check(i * 0.01, 1.6, (0, 0, 10.0 - 0.1 * i))
    assert g.skipped > 0 and g.peak == pytest.approx(1.6)
    with pytest.raises(DR.OverPress):              # steady depth (or 1 mm/s down), same force: stops after 0.1 s
        for i in range(30, 60):
            g.check(i * 0.01, 1.6, (0, 0, 7.0 - 0.001 * i))


def test_stroke_chars_and_press_test():
    glyphs = {'가': {'s': [{'p': [(0, 0, 1)]}, {'p': [(1, 1, 1)]}]}, '나': {'s': [{'p': [(0, 0, 1)]}, {'p': []}]}}
    places = [('가', 0, 0, 25), (' ', 0, 0, 25), ('나', 0, 0, 25)]
    char_of = WT.stroke_chars(glyphs, places)
    assert char_of == [0, 0, 1]                    # space skipped, empty glyph stroke skipped
    st = [[(0.0, 0.0, 10.0, -1.1 + 1.0)] for _ in range(3)]          # press = offset + depth 1.0
    out = WT.press_test(st, char_of, ['가', '나'], 2, 1.5, -1.1, 0.6)
    assert out[0] == st[0] and out[2][0][2] == pytest.approx(8.5) and out[2][0][3] == pytest.approx(1.4)
    assert WT.press_test(st, char_of, ['가', '나'], 2, 2.5, -1.1, 0.0)[2][0][3] == pytest.approx(2.4)   # 3.5 mm: allowed
    deep = [[(0.0, 0.0, 10.0, -1.1 + 1.2)] for _ in range(3)]
    with pytest.raises(SystemExit):
        WT.press_test(deep, char_of, ['가', '나'], 2, 2.5, -1.1, 0.0)       # 1.2 + 2.5 = 3.7 mm > 3.5
    with pytest.raises(SystemExit):
        WT.press_test(st, char_of, ['가', '나'], 3, 1.0, -1.1, 0.6)         # no 3rd character
    assert WT.press_test(deep, char_of, ['가', '나'], 2, 2.5, -1.1, 0.0, 4.5)[2][0][3] == pytest.approx(2.6)  # --press-max 4.5
    with pytest.raises(SystemExit):
        WT.press_test(deep, char_of, ['가', '나'], 2, 3.4, -1.1, 0.0, 4.5)       # 1.2 + 3.4 = 4.6 > 4.5
