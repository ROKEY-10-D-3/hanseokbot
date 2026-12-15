import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import compare_log as C  # noqa: E402
import write_text_tilt as T  # noqa: E402
from test_write_text import ws as _ws  # noqa: E402


def ws():
    return {**_ws(), 'pen_zero': {'offset_mm': 2.0}}


def test_read_log_round_trip(tmp_path):
    p = tmp_path / 'w.csv'
    T.write_log(p, {'text': '가', 'drag_k': 1.0, 'depth': '0.0~None'}, [[(0.0, 1, 2, 3), (0.1, 1, 2, 2.5)]])
    meta, logs = C.read_log(p)
    assert meta['text'] == '가' and meta['drag_k'] == '1.0' and meta['depth'] == '0.0~None'
    assert logs[1][1] == pytest.approx((0.1, 1, 2, 2.5))


def test_analyse_follows_command_exactly():
    w = ws()
    flat = {**w, 'pen_zero': None}
    import workspace_lib as W
    # straight 10 mm stroke at press 3.0 (1 mm below first ink 2.0); the log replays it, entering from 3 mm above
    s = [(420.0 + x, 100.0, W.pen_z(flat, 420.0 + x, 100.0, 3.0), 3.0) for x in range(11)]
    air = W.pen_z(flat, 420.0, 100.0, 0.0)
    log = [(0.0, 420.0, 100.0, air), (0.1, 420.0, 100.0, s[0][2])]
    log += [(0.2 + 0.05 * i, p[0], p[1], p[2]) for i, p in enumerate(s)]
    r = C.analyse([s], {1: log}, w, 2.0)
    assert max(abs(e) for e in r['ex']) == pytest.approx(0.0, abs=1e-9)
    assert max(r['depth']) == pytest.approx(1.0)
    assert max(r['dev']) == pytest.approx(0.0, abs=1e-9)
    assert r['vz'][0] > 0                                     # descending at the first-ink crossing


def test_analyse_contact_before_start_and_past_end():
    w = ws()
    flat = {**w, 'pen_zero': None}
    import workspace_lib as W
    z = lambda x, press: W.pen_z(flat, x, 100.0, press)
    s = [(420.0 + x, 100.0, z(420.0 + x, 3.0), 3.0) for x in range(11)]      # 10 mm along +x, 1 mm deep
    # tip already 0.5 mm deep 0.6 mm before the start, still 0.3 mm deep 0.4 mm past the end, then in the air
    log = [(0.0, 419.4, 100.0, z(419.4, 2.5))] + [(0.1 + 0.05 * i, p[0], p[1], p[2]) for i, p in enumerate(s)]
    log += [(1.0, 430.4, 100.0, z(430.4, 2.3)), (1.1, 431.0, 100.0, z(431.0, 0.0))]
    r = C.analyse([s], {1: log}, w, 2.0)
    assert r['head'] == [pytest.approx(0.6)]
    assert r['tail'] == [pytest.approx(0.4)]
