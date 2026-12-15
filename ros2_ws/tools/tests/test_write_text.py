import math
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import workspace_lib as W  # noqa: E402
import write_text_tilt as T  # noqa: E402


def ws():
    f = W.frame_from_anchor((420.0, 108.0), [210, 148], 20, '+x', '-y')
    return {'workspace': {**f, 'plane': {'a': 0.0, 'b': 0.0, 'c': 30.0}}, 'pen': {'length_mm': 95.0}}


GLYPHS = {'ㅡ': {'s': [{'p': [[0, -880, 0], [500, -880, 55], [1000, -880, 110]]}]}}


def test_layout_top_left_and_press_mapping():
    st = T.plan_text(ws(), GLYPHS, 'ㅡㅡ', 40, 2.0, 3.6)
    assert len(st) == 2
    (x0, y0, z0, p0), _, (x2, y2, z2, p2) = st[0]
    assert (x0, y0) == pytest.approx((420.0, 108.0))          # em top-left = writing-area top-left (anchor)
    assert x2 - x0 == pytest.approx(40.0)
    assert (p0, p2) == (2.0, 3.6) and z0 == pytest.approx(28.0 + 95) and z2 == pytest.approx(26.4 + 95)   # TCP = fingertips, pen 95 mm below
    assert st[1][0][0] == pytest.approx(460.0)                # second cell


def test_row_col_wrap_and_space():
    cells = T.layout(ws(), 6, 40, row=1, col=3)              # 170 mm wide → 4 columns, line 46 mm
    assert [(r, c) for r, c, _, _ in cells] == [(1, 3), (1, 4), (2, 1), (2, 2), (2, 3), (2, 4)]
    assert cells[2][2:] == pytest.approx((20.0, 128.0 - 46.0))
    st = T.plan_text(ws(), GLYPHS, 'ㅡ ㅡ', 40, 2.0, 3.6, row=2, col=2)
    assert len(st) == 2                                         # the space leaves its cell empty
    assert st[0][0][:2] == pytest.approx((460.0, 108.0 - 46.0))
    assert st[1][0][0] == pytest.approx(540.0)


def test_too_wide_or_unknown_char_is_rejected():
    with pytest.raises(ValueError):
        T.plan_text(ws(), GLYPHS, 'ㅡ' * 9, 40, 2.0, 3.6)        # 2 rows × 4 columns fit in 108 mm
    with pytest.raises(ValueError):
        T.layout(ws(), 1, 40, col=5)
    with pytest.raises(KeyError):
        T.plan_text(ws(), GLYPHS, '가', 40, 2.0, 3.6)


def test_stroke_path_enters_and_leaves_in_the_air():
    st = [(100.0, 50.0, 20.0, 2.4), (100.2, 50.0, 19.8, 2.6), (110.0, 50.0, 19.5, 3.0), (110.0, 60.0, 19.6, 2.8)]
    entry, pts, exit_ = T.stroke_path(st, lead=3.0, lift=2.0)
    assert entry == pytest.approx((97.0, 50.0, 22.0))          # behind the start (first direction +x), above it
    assert exit_ == pytest.approx((110.0, 63.0, 21.6))         # past the end (last direction +y), above it
    assert pts == [p[:3] for p in st]


def test_resample_even_spacing_keeps_corners_and_ends():
    # an L (ㄱ-like): 10 mm right in 2 uneven gaps, then 6 mm down; z and press vary linearly
    st = [(0.0, 0.0, 10.0, 0.0), (0.3, 0.0, 9.97, 0.03), (10.0, 0.0, 9.0, 1.0), (10.0, -6.0, 9.0, 1.0)]
    out = T.resample(st, 2.0)
    assert out[0] == st[0] and out[-1] == pytest.approx(st[-1])
    assert any(p[:2] == pytest.approx((10.0, 0.0)) for p in out)          # corner kept
    g = [math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(out, out[1:])]
    assert g == pytest.approx([2.0] * 8)                                   # 10 + 6 mm in equal 2 mm steps
    mid = out[2]                                                           # 4 mm along the first leg
    assert mid == pytest.approx((4.0, 0.0, 9.6, 0.4))
    assert T.resample(st, 0) == st


def test_resample_straight_line_drops_dense_head():
    st = [(0.0, 0.0, 0, 0), (0.1, 0.0, 0, 0), (0.2, 0.0, 0, 0), (15.0, 0.0, 0, 0)]
    out = T.resample(st, 1.5)
    assert len(out) == 11 and T.gaps([out]) == pytest.approx((1.5, 1.5, 1.5))


def test_resample_never_below_one_mm():
    # movesx refuses constant speed for a segment < 1 mm (real robot 12/13): 1.0 step, wiggly curve, short corner leg
    st = [(0.0, 0.0, 0, 0), (9.7, 0.0, 0, 0), (9.7, -0.6, 0, 0), (12.0, -0.6, 0, 0)]
    for step in (0.5, 1.0, 1.5):
        out = T.resample(st, step)
        g = [math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(out, out[1:])]
        assert min(g) >= T.MIN_SEG_MM - 1e-9 and out[-1] == pytest.approx(st[-1])


def test_speed_summary_constant_and_jump():
    samples = [(0.01 * i, 0.4 * i, 0.0, 0.0) for i in range(101)]           # 40 mm/s for 1 s
    m = T.speed_summary(samples, 40.0)
    assert m['mean'] == pytest.approx(40.0) and m['p90'] == pytest.approx(40.0) and m['off20'] == 0
    fast = samples + [(1.0 + 0.01 * i, 40.0 + 1.2 * i, 0.0, 0.0) for i in range(1, 51)]   # then 120 mm/s
    m = T.speed_summary(fast, 40.0)
    assert m['max'] == pytest.approx(120.0) and 0.2 < m['off20'] < 0.5


def test_write_log_csv(tmp_path):
    p = tmp_path / 'logs' / 'w.csv'
    T.write_log(p, {'text': '가'}, [[(5.0, 1.0, 2.0, 3.0), (5.1, 1.5, 2.0, 3.0)]])
    lines = p.read_text(encoding='utf-8').splitlines()
    assert lines[0] == '# text: 가' and lines[1] == 'stroke,t_s,x,y,z' and lines[3].startswith('1,0.1000,1.500')


def test_grid_capacity_30mm_a5():
    assert T.grid([210, 148], 20, 30) == (5, 3)          # 15 cells: HMI limit (export_layout.py)
    assert T.grid([210, 148], 20, 25) == (6, 3)
    assert T.grid([210, 148], 20, 40) == (4, 2)


def test_export_layout_reads_robot_yaml(tmp_path):
    import yaml
    import export_layout as E
    cfg = yaml.safe_load((T.CONFIG / 'robot.yaml').read_text(encoding='utf-8'))
    info = E.layout_info(cfg)
    assert info['cell_mm'] == cfg['writing']['cell_mm']
    assert info['max_cells'] == info['cols'] * info['rows']
    assert E.layout_info(cfg, 40)['max_cells'] == 8


def test_drag_comp_circle_grows_to_trailing_radius():
    r, lag = 4.0, 2.0                                              # depth 1 mm, k 2 → lag 2 mm
    ring = [(r * math.cos(t), r * math.sin(t), 0.0, 1.0) for t in [k * 2 * math.pi / 40 for k in range(41)]]
    out = T.drag_comp(ring, 2.0, 0.0, ramp_mm=0.0, tan_mm=0.3)
    radii = [math.hypot(p[0], p[1]) for p in out[3:-3]]
    assert min(radii) > r and abs(sum(radii) / len(radii) - math.hypot(r, lag)) < 0.15
    g = [math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(out, out[1:])]
    assert min(g) >= T.MIN_SEG_MM - 1e-9
    assert T.drag_comp(ring, 0, 0.0) == ring


def test_stroke_path_land_above_first_ink():
    st = [(100.0, 50.0, 20.0, 2.4), (110.0, 50.0, 19.5, 3.0)]
    ink = lambda x, y: 21.0 + 0.01 * x                        # TCP z with the tip at first-ink height
    entry, pts, exit_ = T.stroke_path(st, lead=2.0, lift=0.3, ink_z=ink)
    assert entry == pytest.approx((98.0, 50.0, 21.0 + 0.98 + 0.3))   # 0.3 mm above first ink, not above the pressed point
    assert exit_ == pytest.approx((112.0, 50.0, 21.0 + 1.12 + 0.3))
    assert pts == [p[:3] for p in st]


def test_warmup_strokes_in_top_margin_centre():
    w = ws()
    import workspace_lib as W
    (st,) = T.warmup_strokes(w, 3.0, length=20.0, top_mm=15.0)
    assert st[0][:2] == pytest.approx(W.paper_to_base(w, 95.0, 148 - 15.0))     # paper 210 wide → centred
    assert st[-1][:2] == pytest.approx(W.paper_to_base(w, 115.0, 148 - 15.0))
    assert all(p[3] == 3.0 for p in st)
    three = T.warmup_strokes(w, 3.0, length=20.0, top_mm=15.0, n=3, gap=5.0)
    assert len(three) == 3
    assert three[0][0][:2] == pytest.approx(W.paper_to_base(w, 105.0 - 35.0, 133.0))   # 3×20 + 2×5 = 70 wide
    assert three[2][-1][:2] == pytest.approx(W.paper_to_base(w, 105.0 + 35.0, 133.0))


def test_reverse_entry_lands_ahead_and_turns_back():
    w = {**ws(), 'pen_zero': None}
    import workspace_lib as W
    st = [(420.0 + x, 100.0, W.pen_z(w, 420.0 + x, 100.0, 3.0), 3.0) for x in range(0, 11)]
    out = T.reverse_entry(st, w, 2.0, dist=1.5, side=0.4, ratio=0.5)
    assert len(out) == len(st) + 1 and out[1:] == st
    ax, ay, az, ap_ = out[0]
    assert (ax, ay) == pytest.approx((421.5, 100.6))          # 1.5 ahead (+x), 0.4·1.5 to the left (+y)
    assert ap_ == pytest.approx(2.5) and az == pytest.approx(W.pen_z(w, ax, ay, 2.5))   # half the start depth
    short = st[:3]                                             # 2 mm < 2 × 1.5 → unchanged
    assert T.reverse_entry(short, w, 2.0, dist=1.5) == short
    assert T.reverse_entry(st, w, 2.0, dist=0) == st


def test_start_slope_caps_depth_near_the_start():
    w = {**ws(), 'pen_zero': None}
    import workspace_lib as W
    st = [(420.0 + x, 100.0, W.pen_z(w, 420.0 + x, 100.0, 4.0), 4.0) for x in range(0, 6)]   # depth 2 below ink 2.0
    out = T.start_slope(st, 2.0, 0.5)
    assert [p[3] - 2.0 for p in out] == pytest.approx([0.0, 0.5, 1.0, 1.5, 2.0, 2.0])
    for p in out:                                              # z still matches the new press on the plane
        assert p[2] == pytest.approx(W.pen_z(w, p[0], p[1], p[3]))
    assert [p[:2] for p in out] == [p[:2] for p in st]
    assert T.start_slope(st, 2.0, 0) == st


def test_stroke_path_entry_never_closer_than_min_segment():
    st = [(100.0, 50.0, 20.0, 2.4), (110.0, 50.0, 20.0, 2.4)]
    ink = lambda x, y: 20.0                                    # first point at first-ink height (start depth 0)
    entry, _, exit_ = T.stroke_path(st, lead=0.5, lift=0.5, ink_z=ink)
    assert math.dist(entry, st[0][:3]) >= T.MIN_SEG_MM - 1e-9 and entry[2] == pytest.approx(20.5)
    assert entry[1] == pytest.approx(50.0) and entry[0] < 100.0     # pushed back along −x, same height
    assert math.dist(exit_, st[-1][:3]) >= T.MIN_SEG_MM - 1e-9 and exit_[0] > 110.0


def test_stroke_path_exit_lead_zero_lifts_straight_up():
    st = [(100.0, 50.0, 20.0, 2.4), (110.0, 50.0, 18.5, 3.9)]          # end 1.5 mm below first ink
    ink = lambda x, y: 20.0
    entry, _, exit_ = T.stroke_path(st, lead=0.5, lift=0.5, ink_z=ink, exit_lead=0.0)
    assert exit_ == pytest.approx((110.0, 50.0, 20.5))                    # straight above the end, 0.5 above first ink
    assert entry[0] < 100.0                                               # entry unchanged (still lead behind)
    shallow = [(100.0, 50.0, 20.0, 2.4), (110.0, 50.0, 19.8, 2.6)]        # end only 0.2 deep → leg 0.7 < 1.05
    _, _, ex2 = T.stroke_path(shallow, lead=0.5, lift=0.5, ink_z=ink, exit_lead=0.0)
    assert ex2[:2] == pytest.approx((110.0, 50.0))                        # not pushed forward
    assert math.dist(ex2, shallow[-1][:3]) == pytest.approx(T.MIN_SEG_MM)  # raised instead


def test_stroke_path_exit_lead_default_is_lead():
    st = [(100.0, 50.0, 20.0, 2.4), (110.0, 50.0, 18.5, 3.9)]
    ink = lambda x, y: 20.0
    assert T.stroke_path(st, 0.5, 0.5, ink_z=ink) == T.stroke_path(st, 0.5, 0.5, ink_z=ink, exit_lead=None)
    _, _, ex = T.stroke_path(st, 0.5, 0.5, ink_z=ink, exit_lead=0.2)
    assert ex[:2] == pytest.approx((110.2, 50.0))


def test_mark_strokes_inward_L_at_writing_area_corners():
    w = ws()
    import workspace_lib as W
    marks, corners = T.mark_strokes(w, 3.0, arm=4.0)
    k = 20 + W.MARK_INSET_MM                                     # 12/15~: 꼭짓점이 여백선(20)보다 조금 안쪽 → 먹이 여백에 안 닿음
    assert corners == pytest.approx([(k, 148 - k), (210 - k, 148 - k), (210 - k, k), (k, k)])
    for st in marks:
        assert all(p[3] == 3.0 for p in st)
        segs = [math.dist(a[:2], b[:2]) for a, b in zip(st, st[1:])]
        assert min(segs) >= T.MIN_SEG_MM and sum(segs) == pytest.approx(8.0)
    t, b, r, l_ = 148 - k, k, 210 - k, k
    want = {0: [(l_, t - 4), (l_, t), (l_ + 4, t)], 1: [(r, t - 4), (r, t), (r - 4, t)],
            2: [(r, b + 4), (r, b), (r - 4, b)], 3: [(l_, b + 4), (l_, b), (l_ + 4, b)]}
    for k_, (start, corner, end) in want.items():                # arms point inward: never into the margin
        st = marks[k_]
        assert st[0][:2] == pytest.approx(W.paper_to_base(w, *start))
        assert st[2][:2] == pytest.approx(W.paper_to_base(w, *corner))
        assert st[-1][:2] == pytest.approx(W.paper_to_base(w, *end))


def test_clearance_distance_to_mark_segments():
    mark = [[(0.0, 0.0, 0, 0), (4.0, 0.0, 0, 0)]]
    assert T.clearance([[(2.0, 3.0, 0, 0), (9.0, 0.0, 0, 0)]], mark) == pytest.approx(3.0)


def test_align_center_places_one_char_in_the_middle():
    places, lines = T.center_places(ws(), 'ㅡ', 25.0, 28.75)
    assert lines == ['ㅡ']
    (ch, u, v, size), = places
    assert (ch, size) == ('ㅡ', 25.0)
    assert u + 12.5 == pytest.approx(105.0)                       # 가로 가운데
    assert v - 1.02 * 25 / 2 == pytest.approx(74.0)               # 먹 범위 세로 가운데 (v 위 방향)
    st = T.plan_text(ws(), GLYPHS, 'ㅡ', 25.0, 2.0, 3.6, places=places)
    assert st[0][0][:2] == pytest.approx((420.0 + u - 20.0, 108.0 - (128.0 - v)))   # anchor = 영역 좌상단 (20, 128)


def test_align_center_refuses_overflow():
    with pytest.raises(ValueError):
        T.center_places(ws(), 'ㅡ' * 19, 25.0, 28.75)


def test_plan_reports_missing_glyph_in_one_line():
    import subprocess
    r = subprocess.run([sys.executable, str(Path(T.__file__)), '가닳 나', '--align', 'center', '--plan'],
                       capture_output=True, text=True)
    assert r.returncode != 0 and 'Traceback' not in r.stderr
    assert '글자 데이터에 없음: 닳' in r.stderr


def test_cli_default_is_center_and_top_left_keeps_old_grid():
    import subprocess
    def plan(*args):
        r = subprocess.run([sys.executable, str(Path(T.__file__)), '봇', '--plan', *args], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
        return [l for l in r.stdout.splitlines() if l.startswith("  '봇'")][0]
    assert '오른쪽 92.5 mm' in plan()                              # 가운데: (210 − 25) / 2
    assert '오른쪽 25.0 mm, 아래 25.0 mm' in plan('--align', 'top_left')   # 예전: 왼쪽 위 칸 (여백 25, 12/15~)
    r = subprocess.run([sys.executable, str(Path(T.__file__)), '봇', '--plan', '--row', '2'], capture_output=True, text=True)
    assert r.returncode != 0 and 'top_left' in r.stderr


SA_STEM = [0.0, 0.77, 1.54, 1.96, 1.94, 1.93, 1.91, 1.9, 1.88, 1.87, 1.85, 1.82, 1.72, 1.45, 0.82, 0.15, 0.0]   # 사 ㅏ 기둥


def test_vertical_stroke_only_down_and_near_vertical():
    w = ws()
    sx, sy = W.paper_to_base(w, 50.0, 100.0)
    down = lambda du, dv: [(sx, sy, 0, 0), (*W.paper_to_base(w, 50.0 + du, 100.0 - dv), 0, 0)]  # noqa: E731
    assert T.vertical_stroke(down(2.5, 23.0), w)                 # ㅏ 기둥 (+6°)
    assert not T.vertical_stroke(down(-6.0, 11.3), w)            # ㅅ 왼쪽 삐침 (−28°)
    assert not T.vertical_stroke(down(4.5, 3.9), w)              # ㅅ 오른쪽 획
    assert not T.vertical_stroke(down(19.0, 0.0), w)             # ㅡ
    assert not T.vertical_stroke(down(0.0, -10.0), w)            # going up
    assert not T.vertical_stroke(down(0.0, 3.0), w)              # shorter than 5 mm
    gx, gy = W.paper_to_base(w, 58.0, 100.0)                     # ㄱ: 8 mm right, then 14 mm down (chord 0.73 × path)
    ex, ey = W.paper_to_base(w, 57.0, 86.0)
    assert not T.vertical_stroke([(sx, sy, 0, 0), (gx, gy, 0, 0), (ex, ey, 0, 0)], w)


def test_hold_end_keeps_the_tail_deep_and_z_follows():
    off = -1.1
    st = [(0.0, -1.5 * k, -(off + d), off + d) for k, d in enumerate(SA_STEM)]
    out = T.hold_end(st, off, 0.8)
    d = [round(p[3] - off, 3) for p in out]
    assert d[:13] == SA_STEM[:13]                                # body untouched
    assert min(d[13:]) >= 0.8 * max(SA_STEM[10:]) - 1e-9         # tail held at 0.8 × the tail's deepest
    assert all(math.isclose(o[2] - s[2], s[3] - o[3]) for o, s in zip(out, st))
    assert T.hold_end(st, off, 0) == st


def test_end_default_needle_and_hold_still_available():
    import subprocess
    r = subprocess.run([sys.executable, str(Path(T.__file__)), '사', '--plan'], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert '세로획 끝처리(D1 현침): 1/4획' in r.stdout                  # 12/15 D2 → D1 기본
    r = subprocess.run([sys.executable, str(Path(T.__file__)), '사', '--plan', '--end', 'hold'], capture_output=True, text=True)
    assert '세로획 끝처리(D2): 1/4획' in r.stdout and r.stdout.count('[세로획 끝처리]') == 1   # 예전 D2는 --end hold
    r = subprocess.run([sys.executable, str(Path(T.__file__)), '사', '--plan', '--end', 'hold', '--end-hold', '0'],
                       capture_output=True, text=True)
    assert '[세로획 끝처리]' not in r.stdout


def _ws25():
    w = ws()
    w['workspace']['margin_mm'] = 25.0                           # 기준점은 20 mm 안쪽, 쓰기 여백은 25 (12/15)
    return w


def test_base_to_paper_inverts_paper_to_base_and_writing_area():
    w = _ws25()
    for u, v in ((0, 0), (25, 123), (185, 25), (105, 74)):
        assert W.base_to_paper(w, *W.paper_to_base(w, u, v)) == pytest.approx((u, v))
    assert W.writing_area(w) == (25.0, 25.0, 185.0, 123.0)


def test_ink_outside_flags_only_inked_points_in_the_margin():
    w, off = _ws25(), -1.1
    pt = lambda u, v, d: (*W.paper_to_base(w, u, v), 0.0, off + d)              # noqa: E731
    inside = [[pt(30, 100, 1.0), pt(40, 100, 1.5)]]
    assert T.ink_outside(w, {'글자': inside}, off) == []
    edge = [[pt(25.3, 100, 1.0)]]                                               # centre inside, ink disc (0.6) over the line
    bad = T.ink_outside(w, {'글자': edge}, off)
    assert len(bad) == 1 and bad[0][4] == pytest.approx(0.3, abs=1e-6)
    air = [[pt(20, 100, 0.0), pt(10, 100, -0.5)]]                               # not pressed (depth <= 0): no ink, no flag
    assert T.ink_outside(w, {'진입': air}, off) == []


def test_warmup_goes_inside_the_area_top_then_bottom_never_the_margin():
    w, off = _ws25(), -1.1
    warm, top, gap = T.place_warmup(w, [], off + 1.6, 20.0, 1)
    assert top == pytest.approx(25 + T.WARMUP_EDGE_MM)                          # 위쪽 가장자리 2 mm 안
    assert T.ink_outside(w, {'길들이기': warm}, off) == []
    row1 = [[(*W.paper_to_base(w, u, 148 - 27.5), 0.0, off + 1.0) for u in (60, 80, 100, 120, 140)]]
    warm, top, gap = T.place_warmup(w, row1, off + 1.6, 20.0, 1)                # 첫 줄 글자가 가까우면 아래쪽 가장자리
    assert top == pytest.approx(148 - 25 - T.WARMUP_EDGE_MM) and gap >= T.WARMUP_CLEAR_MM
    with pytest.raises(SystemExit):
        T.place_warmup(w, [], off + 1.6, 20.0, 1, top_mm=15.0)                 # 여백 안 위치는 거부


def test_curve_ease_cuts_depth_on_circle_not_on_line():
    """곡선 누름 줄이기 (12/15): 반지름 4.8 mm 원(≈ ㅇ)은 깊이 × (1 − k), 직선은 그대로, z는 누름만큼."""
    import math
    import write_text_tilt as T
    off = -0.15
    circle = [(4.8 * math.cos(t / 40 * 2 * math.pi), 4.8 * math.sin(t / 40 * 2 * math.pi), 70.0, off + 2.0)
              for t in range(41)]
    line = [(float(i), 0.0, 70.0, off + 2.0) for i in range(20)]
    c = T.curve_ease(circle, off, 0.3)
    mid = c[20]
    assert mid[3] - off == pytest.approx(2.0 * 0.7, abs=0.05)
    assert mid[2] - 70.0 == pytest.approx(circle[20][3] - mid[3])
    assert all(p[3] == q[3] for p, q in zip(T.curve_ease(line, off, 0.3), line))
    assert T.curve_ease(circle, off, 0.0) == circle


def test_curve_ease_leaves_single_corner():
    """한 곳에서만 꺾이는 모서리(ㄱ·획 머리)는 그대로 (계속 도는 곳만 줄임)."""
    import write_text_tilt as T
    off = -0.15
    corner = [(float(i), 0.0, 70.0, off + 2.0) for i in range(10)] + [(9.0, -float(i), 70.0, off + 2.0) for i in range(1, 10)]
    assert all(abs(p[3] - q[3]) < 1e-9 for p, q in zip(T.curve_ease(corner, off, 0.3), corner))


def test_pad_warmup_top_left_rows_cycle(tmp_path):
    """연습지 길들이기 선 (12/15): 본 종이 왼쪽 연습지의 왼쪽 위에만, 줄은 매번 아래로, rows 뒤 처음으로. --plan은 줄을 안 씀."""
    import write_text_tilt as T
    ws = {'workspace': {'origin': [463.64, -20.34], 'x_axis': [1.0, 0.0], 'size_mm': [210.0, 148.0], 'margin_mm': 25,
                        'plane': {'a': 0.0, 'b': 0.0, 'c': 30.0}}, 'pen': {'length_mm': 39.56}}
    pad = {'u_left_mm': -210, 'v_top_mm': 148, 'inset_mm': 15, 'max_u_mm': 100, 'rows': 2, 'pitch_mm': 5}
    st = tmp_path / 'pad.json'
    w0, r0 = T.pad_warmup(ws, pad, 0.85, 20.0, advance=False, state=st)
    w1, r1 = T.pad_warmup(ws, pad, 0.85, 20.0, state=st)
    w2, r2 = T.pad_warmup(ws, pad, 0.85, 20.0, state=st)
    w3, r3 = T.pad_warmup(ws, pad, 0.85, 20.0, state=st)
    assert (r0, r1, r2, r3) == (0, 0, 1, 0)
    xs = [p[0] for p in w1[0]]
    assert min(xs) == pytest.approx(463.64 - 210 + 15) and max(xs) == pytest.approx(463.64 - 210 + 35)
    assert w1[0][0][1] == pytest.approx(-20.34 + 148 - 15) and w2[0][0][1] == pytest.approx(-20.34 + 148 - 20)
    assert T.load_pad({'warmup_pad': {'u_left_mm': None}}) is None
    with pytest.raises(SystemExit):
        T.pad_warmup(ws, pad, 0.85, 20.0, n=5, state=st)


def test_ring_keeps_cut_to_both_ends_and_starts_steeper():
    """닫힌 획(ㅇ): 누름 줄이기가 양 끝까지 유지되고 시작 경사만 가파름. 열린 획은 그대로 (12/15)."""
    off, R_ = -0.15, 3.5
    ring = [(R_ * math.cos(a), R_ * math.sin(a), 70.0, off + 1.6) for a in [2 * math.pi * i / 16 for i in range(17)]]
    assert T.is_ring(ring) and not T.is_ring(ring[:12])
    c = T.curve_ease(ring, off, 0.3)
    assert all(abs((p[3] - off) - 1.6 * 0.7) < 0.02 for p in c)                          # 끝에서 다시 깊어지지 않음
    assert all(abs((p[2] + p[3]) - (q[2] + q[3])) < 1e-9 for p, q in zip(c, ring))        # z는 누름을 따라감
    assert T.curve_ease(ring, off, 0.3, ring=False)[-1][3] == ring[-1][3]                 # 예전 동작 (compare_log)
    assert T.slope_for(ring, 0.5, 1.0) == 1.0 and T.slope_for(ring, 0.5, 0.0) == 0.5
    assert T.slope_for(ring[:12], 0.5, 1.0) == 0.5
