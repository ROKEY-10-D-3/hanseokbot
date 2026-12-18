"""붓펜 교체 점검 (calibrate.py pen_check, 12/18): 측정표로 굵기 → 0점 고침"""
import calibrate as C

ROWS = [{'depth_mm': 0.0, 'width_mm': 0.5}, {'depth_mm': 1.0, 'width_mm': 1.0},
        {'depth_mm': 2.0, 'width_mm': 2.0}]


def test_lut_depth_interpolates_and_extends():
    assert C.lut_depth(ROWS, 1.5) == 1.5
    assert C.lut_depth(ROWS, 0.2) == 0.0
    assert abs(C.lut_depth(ROWS, 2.5) - 2.5) < 1e-9


def test_fix_direction_and_limit():
    assert C.pen_check_fix(ROWS, 2.0) == 0.0
    assert C.pen_check_fix(ROWS, 1.8) == 0.2            # 가늘게 나옴 → 더 깊게
    assert C.pen_check_fix(ROWS, 2.2) == -0.2           # 굵게 나옴 → 더 얕게
    assert C.pen_check_fix(ROWS, 0.5) == 0.5            # 한 번에 0.5 mm까지만
    assert C.pen_check_fix(ROWS, 9.0) == -0.5


CFG = {'gripper': {'pen_gap_mm': (6.5, 13.0), 'closed_empty_max_mm': 4.0, 'open_min_mm': 40.0}}


class A:
    vertical = False


def run_rec(calls, code=0):
    return lambda args: calls.append(args[:2]) or code


def test_holding_pen_is_kept_and_not_put_back():
    calls = []
    assert C.ensure_holding_pen(CFG, A(), read=lambda c: 9.3, run=run_rec(calls)) is False
    C.put_back_pen(A(), False, run=run_rec(calls))
    assert calls == []


def test_empty_gripper_picks_then_puts_back():
    calls, gaps = [], iter([52.0, 9.3])                     # 열림 → 집은 뒤 붓펜 폭
    picked = C.ensure_holding_pen(CFG, A(), read=lambda c: next(gaps), run=run_rec(calls))
    assert picked is True and calls == [['pen_station.py', 'pick']]
    C.put_back_pen(A(), picked, run=run_rec(calls))
    assert calls[-1] == ['pen_station.py', 'place']


def test_unreadable_width_follows_record_and_unknown_stops():
    calls = []
    held = lambda: {'state': 'held'}  # noqa: E731
    assert C.ensure_holding_pen(CFG, A(), read=lambda c: None, run=run_rec(calls), record=held) is False
    import pytest
    with pytest.raises(SystemExit):
        C.ensure_holding_pen(CFG, A(), read=lambda c: None, run=run_rec(calls), record=lambda: {'state': 'unknown'})
    with pytest.raises(SystemExit):                          # 붓펜이 아닌 폭
        C.ensure_holding_pen(CFG, A(), read=lambda c: 20.0, run=run_rec(calls))
    assert calls == []
