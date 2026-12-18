"""매핑(calibrate.py workspace·check) 전 그리퍼 확인 E18: 붓펜을 쥐면 place 후, 열려 있으면 닫고 시작, 다른 물체면 멈춤,
폭을 못 읽으면 붓펜 상태 기록·사람 확인 (2026-12-15)."""
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import calibrate as C  # noqa: E402

CFG = yaml.safe_load((Path(__file__).resolve().parents[2] / 'config/robot.yaml').read_text())


def fake(gaps, rc=None):
    """read() returns gaps in order; run() records commands and returns rc[cmd] (default 0)."""
    seq, calls = list(gaps), []
    read = lambda cfg: seq.pop(0)                                  # noqa: E731
    def run(args):
        calls.append(' '.join(args))
        return (rc or {}).get(args[0], 0)
    return read, run, calls


def run_check(gaps, a=None, rc=None, rec='unknown'):
    read, run, calls = fake(gaps, rc)
    asked, saved = [], []
    st = C.ensure_empty_gripper(CFG, a or SimpleNamespace(), read, run, ask_fn=asked.append,
                                record=lambda: {'state': rec, 'time': None}, save=lambda *x: saved.append(x[0]))
    return st, calls, asked, saved


def test_states():
    assert [C.grip_state(g, CFG) for g in (2.7, 9.4, 20.0, 51.4, None)] == \
        ['closed_empty', 'holding', 'other', 'open', 'unknown']


def test_empty_closed_starts_at_once():
    st, calls, asked, saved = run_check([2.7])
    assert st == 'closed_empty' and calls == [] and asked == [] and saved == ['empty']


def test_holding_places_first_then_closes():
    st, calls, _, saved = run_check([9.5, 51.0, 2.8])              # holding → place opens → close
    assert st == 'closed_empty' and calls == ['pen_station.py place', 'gripper.py close'] and saved == ['empty']


def test_old_vertical_attr_is_ignored_place_is_plain():
    _, calls, _, _ = run_check([9.5, 51.0, 2.8], a=SimpleNamespace(vertical=True))      # 12/18: no --vertical any more
    assert calls[0] == 'pen_station.py place'


def test_open_is_closed():
    st, calls, _, _ = run_check([51.4, 2.7])
    assert st == 'closed_empty' and calls == ['gripper.py close']


def test_something_else_stops_without_placing():
    with pytest.raises(SystemExit) as e:
        run_check([20.0])                                          # not a pen (6.5~13), not closed, not open
    assert '붓펜이 아닌' in str(e.value)


def test_failed_place_stops_before_mapping():
    read, run, calls = fake([9.5], rc={'pen_station.py': 1})
    with pytest.raises(SystemExit):
        C.ensure_empty_gripper(CFG, SimpleNamespace(), read, run, record=lambda: {'state': 'held'}, save=lambda *x: None)
    assert calls == ['pen_station.py place']


def test_still_holding_after_close_stops():
    with pytest.raises(SystemExit):
        run_check([51.4, 9.0])


def test_unknown_width_and_record_held_places():
    st, calls, asked, saved = run_check([None, None, None], rec='held')
    assert calls == ['pen_station.py place', 'gripper.py close'] and asked == [] and st == 'unknown' and saved == ['empty']


def test_unknown_width_otherwise_asks_the_person_then_closes():
    for rec in ('empty', 'unknown'):
        st, calls, asked, saved = run_check([None, None], rec=rec)
        assert asked and calls == ['gripper.py close'] and st == 'unknown' and saved == ['empty']
