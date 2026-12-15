"""pen_state.py: 붓펜을 쥐고 있는지 판단 (폭 우선, 없으면 기록) + pick·place 전 검사 (12/15 예외 처리)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pen_state as PST  # noqa: E402

R = (5.0, 30.0)


def test_gap_decides_held_or_empty():
    assert PST.from_gap(None, R) is None
    assert PST.from_gap(2.7, R) == 'empty'          # 빈손으로 닫힘 (12/12 실측)
    assert PST.from_gap(9.0, R) == 'held'
    assert PST.from_gap(52.0, R) == 'empty'         # 열림


def test_gap_wins_over_the_record_and_record_is_the_fallback():
    rec = {'state': 'held', 'time': '2026-12-15 10:00:00', 'by': 'state 명령(사람)'}
    assert PST.decide(2.7, R, rec)[0] == 'empty'
    st, src = PST.decide(None, R, rec)
    assert st == 'held' and '기록' in src


def test_check_blocks_pick_when_held_place_when_empty_and_unknown():
    assert 'pick 하지 않음' in PST.check('pick', 'held', 'x')
    assert PST.check('pick', 'empty', 'x') is None
    assert 'place 하지 않음' in PST.check('place', 'empty', 'x')
    assert PST.check('place', 'held', 'x') is None
    for step in ('pick', 'place'):
        assert '모름' in PST.check(step, 'unknown', 'x')


def test_save_and_load_roundtrip(tmp_path):
    f = tmp_path / 'state' / 'pen_state.json'
    assert PST.load(f)['state'] == 'unknown'        # 기록 없음
    PST.save('held', '시험', '메모', path=f)
    d = PST.load(f)
    assert (d['state'], d['by'], d['note']) == ('held', '시험', '메모') and d['time']
    f.write_text('{"state": "이상한값"}')
    assert PST.load(f)['state'] == 'unknown'


def test_dropped_only_on_a_reading_outside_the_pen_range():
    r = (6.5, 13.0)
    assert not PST.dropped(None, r)                 # 못 읽으면 판단 안 함
    assert not PST.dropped(9.4, r)                  # 12/15 실측: 기울여 잡은 붓펜
    assert PST.dropped(2.7, r) and PST.dropped(52.1, r)
    e = PST.PenDropped(2.7, '획 3 전')
    assert 'E6' in str(e) and e.gap_mm == 2.7


class _FakeStation:
    """pen_station.run()에 넣는 가짜 로봇: 그리퍼 폭을 정해진 순서로 돌려줌."""

    def __init__(self, gaps):
        self.gaps, self.done = list(gaps), []

    def gap(self, pad, timeout=2.0):
        return self.gaps.pop(0) if self.gaps else 9.4

    def gripper(self, close, wait_s=0.5):
        self.done.append('close' if close else 'open')

    def move(self, xyz, v, a):
        self.done.append(('move', xyz[2]))

    def home(self, held=None):
        self.done.append('home')

    def where(self):
        return [0, 0, 0]


def _run(gaps, step, monkeypatch):
    import pytest
    import yaml
    import pen_station as PT
    saved = []
    monkeypatch.setattr(PST, 'save', lambda *a, **k: saved.append(a))
    ps = yaml.safe_load((Path(__file__).resolve().parents[2] / 'config/robot.yaml').read_text())['pen_station']
    st = _FakeStation(gaps)
    pen = {'pad': 5.0, 'range': (6.5, 13.0)}
    steps = [s for s in PT.plan(step, (300.0, 200.0, 105.9), ps) if s[0] != 'insert']
    with pytest.raises(SystemExit) if any(g is not None and not 6.5 <= g <= 13.0 for g in gaps) else _nullctx():
        PT.run(st, steps, (300.0, 200.0, 105.9), ps, pen=pen)
    return st, saved


class _nullctx:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_pick_stops_when_the_pen_slips_out_while_lifting(monkeypatch):
    # 닫은 뒤 9.4(쥠) → 80 mm 들어 올린 뒤 2.7(빠짐) → E6로 멈춤, 기록은 empty
    st, saved = _run([9.4, 2.7], 'pick', monkeypatch)
    assert saved[0][0] == 'held' and saved[-1][0] == 'empty'
    assert 'home' in st.done[:1] and st.done.count('home') == 1               # 마지막 홈까지 안 감


def test_pick_ok_when_the_pen_stays(monkeypatch):
    st, saved = _run([9.4, 9.3, 9.4, 9.5], 'pick', monkeypatch)
    assert [s[0] for s in saved] == ['held'] and st.done[-1] == 'home'


# ---------- E2: write_text(_tilt) 실행 시 붓펜을 안 쥐었으면 로봇을 움직이기 전에 멈춤 ----------
def _open_robot(monkeypatch, gap, record_state, hover=0.6):
    import types
    import pytest  # noqa: F401
    import write_text_tilt as WT
    made = {}

    class FakeRobot:
        def __init__(self, *a, **k):
            made['robot'] = self
            self.closed = False

        def watch_pen(self, pad, rng, wait=2.0):
            return gap

        def close(self):
            self.closed = True
    monkeypatch.setitem(sys.modules, 'dsr_robot', types.SimpleNamespace(Robot=FakeRobot))
    monkeypatch.setattr(PST, 'load', lambda *a, **k: {'state': record_state, 'time': '12:00', 'by': 'test'})
    a = types.SimpleNamespace(ori=[90, 150, 90], hover_mm=hover)
    cfg = {'robot': {'id': 'dsr01'}, 'gripper': {'pad_mm': 5, 'pen_gap_mm': [6.5, 13.0]}}
    return WT, a, cfg, made


def test_write_refuses_when_the_gripper_is_empty(monkeypatch):
    import pytest
    WT, a, cfg, made = _open_robot(monkeypatch, gap=2.7, record_state='held')     # width wins over a stale record
    with pytest.raises(SystemExit) as e:
        WT.open_robot(a, cfg)
    assert 'E2' in str(e.value) and made['robot'].closed


def test_write_refuses_on_record_when_the_width_is_unreadable(monkeypatch):
    import pytest
    for rec in ('empty', 'unknown'):
        WT, a, cfg, made = _open_robot(monkeypatch, gap=None, record_state=rec)
        with pytest.raises(SystemExit):
            WT.open_robot(a, cfg)


def test_write_goes_on_when_holding_or_hover_test(monkeypatch):
    WT, a, cfg, made = _open_robot(monkeypatch, gap=9.4, record_state='empty')
    assert WT.open_robot(a, cfg) is made['robot']
    WT, a, cfg, made = _open_robot(monkeypatch, gap=2.7, record_state='empty', hover=30.0)   # air test, no pen needed
    assert WT.open_robot(a, cfg) is made['robot']


def test_write_text_alias_runs_the_same_check():
    import write_text
    import write_text_tilt
    assert write_text.open_robot is write_text_tilt.open_robot


# ---------- 돌려 꽂기 (place --flip, 12/15) ----------
def test_flip_ori_turns_about_the_vertical_axis():
    import pen_station as PT
    assert PT.flip_ori([90, 150, 90]) == [-90.0, 150.0, 90.0]
    assert PT.flip_ori([90, 150, 90], -90) == [0.0, 150.0, 90.0]
    assert PT.flip_ori([-90, 150, 90]) == [90.0, 150.0, 90.0]           # back again
    assert PT.flip_ori([0, 180, 0]) == [180.0, 180.0, 0.0]


def test_place_flip_plan_turns_at_the_waiting_height():
    import yaml
    import pen_station as PT
    ps = yaml.safe_load((Path(__file__).resolve().parents[2] / 'config/robot.yaml').read_text())['pen_station']
    g = (300.0, 200.0, 105.9)
    steps = PT.plan('place', g, ps, flip=[90.0, 150.0, 90.0])
    acts = [s[0] for s in steps]
    assert acts == ['home', 'move', 'turn', 'turn', 'move', 'insert', 'move', 'home']
    up = (300.0, 200.0, 105.9 + ps['approach_mm'])
    assert steps[2][1] == (up, [0.0, 150.0, 90.0]) and steps[3][1] == (up, [-90.0, 150.0, 90.0])
    assert [s[0] for s in PT.plan('place', g, ps)] == ['home', 'move', 'move', 'insert', 'move', 'home']   # no flip


def test_run_keeps_the_turned_orientation(monkeypatch):
    import yaml
    import pen_station as PT
    monkeypatch.setattr(PST, 'save', lambda *a, **k: None)
    ps = yaml.safe_load((Path(__file__).resolve().parents[2] / 'config/robot.yaml').read_text())['pen_station']
    st = _FakeStation([9.4] * 10)
    st.ori, seen = [90.0, 150.0, 90.0], []
    st.move = lambda xyz, v, a: seen.append(list(st.ori))
    steps = [s for s in PT.plan('place', (300.0, 200.0, 105.9), ps, flip=[90.0, 150.0, 90.0]) if s[0] != 'insert']
    PT.run(st, steps[:5], (300.0, 200.0, 105.9), ps, pen={'pad': 5.0, 'range': (6.5, 13.0)})
    assert seen == [[90.0, 150.0, 90.0], [0.0, 150.0, 90.0], [-90.0, 150.0, 90.0], [-90.0, 150.0, 90.0]]


def test_side_record_toggles(tmp_path):
    f = tmp_path / 'side.json'
    assert PST.load_side(f)['side'] == 'front'
    assert PST.flip_side('t', f)['side'] == 'back'
    d = PST.flip_side('t', f)
    assert d['side'] == 'front' and d['flips'] == 2
