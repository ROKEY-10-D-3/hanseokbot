"""도착 확인: 자리를 잡는 중이면 기다리고, 정말 다른 곳에 멈췄으면 E9 (12/16 실기 헛경보)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import fsm_core as F
import robot_io as RIO


def _io(poses):
    io = RIO.RealIO.__new__(RIO.RealIO)
    seq = iter(poses)
    last = [None]

    class R:
        def current(self):
            last[0] = next(seq, last[0])
            return last[0]
    io.r, io.stopped = R(), []
    io.stop_motion = lambda: io.stopped.append(1)
    io.robot_state_fault = lambda: None
    io.SETTLE_S = 0.1
    return io


def test_waits_while_settling():
    io = _io([(576.5, 21.2, 70.8), (576.65, 21.12, 71.1), (576.70, 21.11, 71.21)])      # 실기에서 읽은 값
    io._arrived((576.7, 21.1, 71.2), '공중 이동 시작', 0.4)
    assert not io.stopped


def test_still_stops_when_really_elsewhere():
    io = _io([(570.0, 21.2, 70.8)])
    with pytest.raises(F.RobotFault) as e:
        io._arrived((576.7, 21.1, 71.2), '공중 이동 시작', 0.5)
    assert io.stopped and not e.value.can_move
