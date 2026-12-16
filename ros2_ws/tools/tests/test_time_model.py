"""time_model: 쓰는 시간 어림이 실기 기록과 크게 어긋나지 않는지, 설정이 맞는 방향으로 움직이는지 (로봇 없이)."""
import math
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import time_model as M  # noqa: E402


def line(x0, n=21, y=0.0):
    return ((x0 - 1, y, 1.0), [(x0 + i, y, 0.0) for i in range(n)], (x0 + n, y, 1.0))


def ring(r, n=24):
    p = [(r * math.cos(2 * math.pi * i / n), r * math.sin(2 * math.pi * i / n), 0.0) for i in range(n + 1)]
    return ((r, -1, 1.0), p, (r, 1, 1.0))


def test_move_trapezoid():
    assert M.move(60, 6, 100) == pytest.approx(10.06)
    assert M.move(0.04, 6, 100) == pytest.approx(0.04)          # 속도에 못 미치는 짧은 이동
    assert M.move(0, 6, 100) == 0


def test_tight_radius_and_lateral_limit():
    assert M.tight_radius(ring(3.0)) == pytest.approx(3.0, rel=0.02)
    assert M.tight_radius(line(0)) > 100
    s = M.Setting('', speed=20.0, lateral=50.0)
    assert M.stroke_speed(line(0), s) == 20.0
    assert M.stroke_speed(ring(3.0), s) == pytest.approx(math.sqrt(150), rel=0.02)
    assert M.stroke_speed(ring(0.2), s) == 6.0                  # 지금 속도보다 느리게 하지는 않음


def test_short_strokes_stay_slow():
    s = M.Setting('', speed=15.0, short_mm=8.0)
    assert M.stroke_speed(line(0, n=4), s) == 6.0 and M.stroke_speed(line(0), s) == 15.0


def test_smooth_air_only_when_far_enough():
    s, old = M.Setting('', smooth=True), M.Setting('')
    a, far, near = line(0), line(40), line(23.5)
    assert M.between(a, far, s) < M.between(a, far, old)
    assert M.between(a, near, s) == M.between(a, near, old)


def test_matches_real_runs():
    rows = M.check()
    assert len(rows) == len(M.MEASURED)
    for note, text, key, real, got, err in rows:
        assert abs(err) < 12, (note, text, key, real, got)


def test_table_and_cli(capsys):
    M.main(['하루', '--speed', '12', '--smooth-air'])
    out = capsys.readouterr().out
    assert '어림값' in out and '지금' in out and '직접 준 설정' in out


def test_portrait_seconds_follows_options():                  # 12/16: 초상화 설정(options.json portrait_*)대로
    import robot_io as R
    import time_model as M
    cfg, ws = R.load_setup()
    m, (pw, ph) = ws['workspace']['margin_mm'], ws['workspace']['size_mm']
    sts = [[[m + 10 + 6 * i, m + 10, 1.0], [m + 10 + 6 * i, m + 40, 1.0]] for i in range(6)]
    job = {'paper': {'w': pw, 'h': ph, 'margin': m}, 'portrait': {'strokes': sts}, 'name': {'text': '', 'cells': []}, 'total': 6}

    def sec(**o):
        w = R.Writer(cfg, ws, glyphs={}, opts=o)
        return M.portrait_seconds([s for _, g in w.plan_portrait(job).chars for s in g], w)
    slow = sec(speed=6.0)
    fast = sec(speed=6.0, portrait_speed=12.0)
    air = sec(speed=6.0, portrait_speed=12.0, portrait_smooth_air=True)
    assert slow > fast > air > 10
