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
