import sys
from pathlib import Path

import math
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import draw_portrait as D  # noqa: E402
import workspace_lib as W  # noqa: E402

CFG = {'zero': {'max_depth_mm': 2.2}, 'writing': {'lut': 'none'}}
GLYPHS = {'가': {'s': [{'p': [[100, -800, 50], [900, -800, 110]]}, {'p': [[500, -880, 60], [500, 100, 110]]}]},
          '나': {'s': [{'p': [[100, -500, 80], [900, -500, 80]]}]}}


def ws():
    f = W.frame_from_anchor((420.0, 108.0), [210, 148], 20, '+x', '-y')
    return {'workspace': {**f, 'plane': {'a': 0.0, 'b': 0.0, 'c': 30.0}}, 'pen': {'length_mm': 95.0},
            'pen_zero': {'offset_mm': 1.0, 'max_depth_mm': 2.2, 'max_press_mm': 3.2}}


def job(strokes=None, cells=None):
    strokes = strokes or [[[30, 30, 0.5], [60, 30, 1.0], [90, 40, 2.0]], [[40, 80, 1.2], [40, 110, 1.2]]]
    cells = cells if cells is not None else [{'ch': '가', 'x': 160.0, 'y': 112.7, 'size': 15.0},
                                             {'ch': '나', 'x': 175.0, 'y': 112.7, 'size': 15.0}]
    return {'paper': {'w': 210, 'h': 148, 'margin': 20}, 'portrait': {'strokes': strokes},
            'name': {'text': '가나', 'cells': cells}, 'total': len(strokes) + len(cells)}


def test_progress_counts_strokes_then_name_chars():
    steps = D.plan(job(), ws(), CFG, glyphs=GLYPHS)
    marks = [n for _, n, _ in steps if n is not None]
    assert marks == [1, 2, 3, 4]                         # 2 portrait strokes, then 가, 나
    assert not any(up for _, _, up in steps)             # 12/15 기본 D1 현침: 움직이며 들기 (끝점 바로 위로 안 듦)
    hold = D.plan(job(), ws(), CFG, glyphs=GLYPHS, end='hold')
    assert any(up for _, _, up in hold)                  # 예전 D2(hold): 가's vertical stroke lifts straight up


def test_paper_mapping_and_depth_limits():
    steps = D.plan(job(), ws(), CFG, glyphs=GLYPHS, start_slope=0)
    first = steps[0][0]
    # paper (30, 30) top-left origin = 10 mm right / 10 mm down of the writing-area top-left (anchor 420, 108)
    assert first[0][:2] == pytest.approx((430.0, 98.0))
    for st, _, _ in steps:
        for _, _, z, press in st:
            assert 1.0 - 1e-9 <= press <= 3.2 + 1e-9        # between first ink and the max press
            assert z == pytest.approx(30.0 - press + 95.0)


def test_long_stroke_is_split_and_progress_once():
    long_ = [[21 + i * 0.5, 50, 1.0] for i in range(300)]   # 150 mm line → ~75 pts at 2 mm, 300 at 0.5 mm
    steps = D.plan(job([long_], []), ws(), CFG, glyphs=GLYPHS, resample=0.5)
    assert len(steps) > 1 and all(len(s) <= D.MAX_PTS for s, _, _ in steps)
    assert [n for _, n, _ in steps] == [None] * (len(steps) - 1) + [1]
    assert steps[0][0][-1][:2] == steps[1][0][0][:2]     # pieces join


def test_rejects_outside_area_and_missing_glyph():
    with pytest.raises(ValueError, match='여백에 닿음'):
        D.plan(job([[[5, 5, 1.0], [30, 30, 1.0]]]), ws(), CFG, glyphs=GLYPHS)
    with pytest.raises(ValueError, match='여백에 닿음'):        # 점은 안이지만 2 mm 선의 반폭이 여백(20)으로 나감
        D.plan(job([[[20.5, 50, 2.0], [30, 50, 2.0]]]), ws(), CFG, glyphs=GLYPHS)
    with pytest.raises(ValueError, match='글자 데이터에 없음'):
        D.plan(job(cells=[{'ch': '똠', 'x': 160.0, 'y': 112.7, 'size': 15.0}]), ws(), CFG, glyphs=GLYPHS)


class FakeRobot:
    def __init__(self):
        self.calls = []

    def travel(self, *a, **k): self.calls.append('travel')
    def line(self, *a, **k): self.calls.append('line')
    def spline(self, pts, **k): self.calls.append(('spline', len(pts)))


def test_run_reports_progress_and_stops():
    w = ws()
    steps = D.plan(job(), w, CFG, glyphs=GLYPHS)
    seen = []
    assert D.run(FakeRobot(), steps, w, on_progress=seen.append)
    assert seen == [1, 2, 3, 4]
    seen = []
    assert not D.run(FakeRobot(), steps, w, on_progress=seen.append, should_stop=lambda: len(seen) >= 1)
    assert seen == [1]


def test_dot_is_pressed_not_drawn():                     # 12/16: 얼굴 점 = 같은 자리 두 점 → 수직으로 눌렀다 들기
    w = ws()
    steps = D.plan(job([[[50, 50, 0.8], [50, 50, 0.8]]], []), w, CFG, glyphs=GLYPHS)
    (st, n, _), = steps
    assert len(st) == 1 and n == 1 and st[0][3] > w['pen_zero']['offset_mm']       # 첫 먹 높이보다 깊게
    moves = []

    class Rec(FakeRobot):
        def line(self, *a, **k): moves.append(a)
        def spline(self, *a, **k): raise AssertionError('점은 긋지 않음')
    seen = []
    assert D.run(Rec(), steps, w, on_progress=seen.append) and seen == [1]
    assert len({m[:2] for m in moves}) == 1 and min(m[2] for m in moves) == pytest.approx(st[0][2])
    lut = [{'depth_mm': 0.0, 'width_mm': 0.5}, {'depth_mm': 2.2, 'width_mm': 2.0}]
    (g,), = D.ink_preview(steps, w, lut, w['pen_zero']['offset_mm'])
    assert len(g) == 2 and g[0] == g[1] and g[0][2] > 0.5


def test_portrait_points_close_but_long_stroke_not_split():      # 12/16: 점 간격 1.05 mm, 긴 획은 중간에 들지 않게
    short = [[20 + 3 * math.cos(a / 8), 20 + 3 * math.sin(a / 8), 1.0] for a in range(26)]    # 반지름 3 mm 호 약 9.4 mm
    long_ = [[x, 40, 1.0] for x in range(20, 121)]                                            # 100 mm
    w = ws()
    sts, owner = D.portrait_strokes(w, job([short, long_], []), lambda v: 0.5)
    assert owner == [0, 1] and len(sts[0]) >= 8 and len(sts[1]) <= D.MAX_PTS
    assert min(math.dist(a[:2], b[:2]) for s in sts for a, b in zip(s, s[1:])) >= 1.0


@pytest.mark.parametrize('join,smooth', [(True, True), (False, True), (False, False)])
def test_cli_continuity_and_marks(join, smooth):
    from types import SimpleNamespace
    paths = list(range(5))
    drawing = D.F.Plan('가', [('#1', paths[:2]), ('#2', paths[2:3]), ('가', paths[3:])],
                       marks=[1, 2, 3], kind='portrait')
    calls, progress = [], []

    class IO:
        writer = SimpleNamespace(PORTRAIT_JOIN=join, PORTRAIT_SMOOTH=smooth)

        def join_for(self, kind):
            assert kind == 'portrait'
            return join

        def smooth_for(self, kind):
            assert kind == 'portrait'
            return smooth

        def write_joined(self, remaining, check, done, previous):
            if remaining[0] != 0:
                return 0, previous
            assert previous is None
            done()
            done()
            return 2, 'last'

        def write_stroke(self, stroke, check, previous=None, lift=True):
            calls.append((stroke, previous, lift))

    D.execute(IO(), drawing, lambda: None, progress.append)
    assert progress == [1, 2, 3]
    if join:
        assert calls == [(2, 'last', False), (3, 2, False), (4, 3, True)]
    elif smooth:
        assert calls == [(i, i-1 if i else None, i == 4) for i in paths]
    else:
        assert calls == [(i, None, True) for i in paths]


def test_cli_plan_never_opens_robot(monkeypatch, tmp_path, capsys):
    import json
    path = tmp_path / 'job.json'
    path.write_text(json.dumps(job(cells=[])))
    monkeypatch.setattr(D, 'run_cli', lambda *a: pytest.fail("opened robot"))
    monkeypatch.setattr(sys, 'argv', ['draw_portrait.py', str(path), '--plan', '--hover-mm', '30'])
    D.main()
    assert '획 잇기' in capsys.readouterr().out


def test_resume_keeps_split_group_and_original_marks(tmp_path):
    import json
    plan = D.F.Plan('', [('1', [1]), ('2', [2, 3]), ('3', [4])], [1, 2, 3], 'portrait')
    path = D.save_progress(tmp_path, D.plan_id(plan), 1)
    record = json.loads(path.read_text())
    rest = D.resume_plan(plan, record)
    assert rest.chars == plan.chars[1:] and rest.marks == [2, 3]
    for i in (-1, True, 3, 4):
        with pytest.raises(ValueError):
            D.resume_plan(plan, dict(record, completed_groups=i))
    plan.chars[0][1].append(9)
    with pytest.raises(ValueError):
        D.resume_plan(plan, record)


@pytest.mark.parametrize('code,movable,stopped,state,gap,drift,enable,expect', [
    ('E5', True, True, 1, 9., 0., True, True),
    ('E5', True, True, 1, 9., 0., False, False),
    ('E5', True, True, 1, 9., 497.5, True, False),
    ('E5', True, True, 1, None, 0., True, False),
    ('E5', True, True, 1, 61.8, 0., True, False),
    ('E5', True, True, 6, 9., 0., True, False),
    ('E5', True, False, 1, 9., 0., True, False),
    ('E5', False, True, 1, 9., 0., True, False),
    ('E9', True, True, 1, 9., 0., True, False),
    ('E3', False, True, 1, 9., 0., True, False),
    ('E6', True, True, 1, 9., 0., True, False),
])
def test_press_stop(monkeypatch, code, movable, stopped, state, gap, drift, enable, expect):
    from types import SimpleNamespace as NS
    monkeypatch.setattr(D.time, 'sleep', lambda t: None)
    w = NS(ws=ws(), safe=5., dmax=2., ink_z=lambda x, y: 30.)
    x, y = W.paper_to_base(w.ws, 55., 60.)
    positions = iter([(x, y, 29.), (x + drift, y, 29.), (x, y, 35.)])
    calls = []
    robot = NS(D=NS(get_robot_state=lambda: state, check_motion=lambda: 0),
               _gap=NS(read=lambda: gap), _pen_range=(6., 13.), current=lambda: next(positions),
               line=lambda *p, **kw: calls.append(p) or 0, AIR_ARRIVE_MM=.5)
    io = NS(writer=w, r=robot, authority_fault=lambda: None, stop_motion=lambda: calls.append('stop') or stopped)
    D.handle_stop(io, D.F.RobotFault(code, can_move=movable), enable)
    assert calls == (['stop', (x, y, 35.)] if expect else ['stop'])


def test_deeper_portrait_preserves_land_and_name():
    sample = job()
    sample["portrait"]["strokes"][0][-1][2] = 1.5
    a = D.plan(sample, ws(), CFG, glyphs=GLYPHS)
    b = D.plan(sample, ws(), CFG, glyphs=GLYPHS, extra_depth_mm=.1)
    assert a[0][0][0] == b[0][0][0]
    assert a[0][0][-1][2] - b[0][0][-1][2] == pytest.approx(.1)
    assert a[2:] == b[2:]
    for depth in (-.1, float('nan'), 2.3):
        with pytest.raises(ValueError):
            D.plan(sample, ws(), CFG, glyphs=GLYPHS, extra_depth_mm=depth)


def test_cap_extra_limits_only_added_pressure():
    sample = job()
    setup = ws()
    a = D.plan(sample, setup, CFG, glyphs=GLYPHS)
    b = D.plan(sample, setup, CFG, glyphs=GLYPHS, extra_depth_mm=.6, cap_extra=True)
    assert a[0][0][0] == b[0][0][0]
    assert max(pt[3] for st, _, _ in b[:2] for pt in st) == pytest.approx(3.2)
    assert b[1][0][-1][3] == pytest.approx(a[1][0][-1][3]+.6)
    assert a[2:] == b[2:]
    setup['pen_zero']['max_press_mm'] = 3.
    with pytest.raises(ValueError):
        D.plan(sample, setup, CFG, glyphs=GLYPHS, extra_depth_mm=.6, cap_extra=True)


def test_resume_cli_restores_capped_depth_and_absolute_progress(monkeypatch, tmp_path):
    import json
    sample = job(cells=[])
    path = tmp_path / 'job.json'
    path.write_text(json.dumps(sample))
    writer = D.planner.Writer(*D.planner.load_setup(), opts=D.planner.load_opts())
    writer.advance_pad = False
    base = writer.plan_portrait(sample)
    adjusted = writer.plan_portrait(sample, extra_depth_mm=.6, cap_extra=True)
    progress = D.save_progress(tmp_path, D.plan_id(base), 1, .6, True)
    monkeypatch.setattr(sys, 'argv', ['draw_portrait.py', str(path), '--resume', str(progress)])
    monkeypatch.setattr(D, '__file__', str(path))  # 테스트 전용 잠금 파일
    monkeypatch.setattr(D, 'check_other_cli', lambda: None)
    captured = []
    monkeypatch.setattr(D, 'run_cli', lambda w, plan, hover, **opts: captured.append((plan, opts)))
    D.main()
    plan, opts = captured.pop()
    assert plan.marks == [2] and plan.chars == adjusted.chars[1:]
    assert opts['completed'] == 1 and opts['signature'] == D.plan_id(base)
    assert opts['extra_depth_mm'] == .6 and opts['cap_extra']
    sys.argv.extend(['--extra-depth-mm', '0'])
    D.main()
    assert captured.pop()[0].chars == base.chars[1:]
