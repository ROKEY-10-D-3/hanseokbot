"""둥근 공중 이동의 반지름은 제어기 하한(1 mm)보다 커야 한다: 가장 짧은 옆 거리·가장 낮은 들기에서도 (12/16 실기 알람 1205)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import options_lib as O
import time_model as TM
from dsr_robot import Robot


def test_smallest_blend_radius_is_accepted():
    low = O.SCHEMA['portrait_air_up_mm'][1]
    assert 0.45 * min(Robot.AIR_MIN_ACROSS_MM, low) > 1.05
    assert TM.NEAR_MM == Robot.AIR_MIN_ACROSS_MM
