"""붓펜 교체 점검 (calibrate.py pen_check, 12/18): 측정표로 굵기 → 0점 고침"""
import calibrate as C

ROWS = [{'depth_mm': 0.0, 'width_mm': 0.5}, {'depth_mm': 1.0, 'width_mm': 1.0},
        {'depth_mm': 2.0, 'width_mm': 2.0}]


def _copy_ws(root, ws_file):
    """실제 workspace.json 복사본. 붓펜 종류(pens·pen_type)는 빼서 robot.yaml 측정표로, 0점은 고정해서 시험 (12/18)"""
    import json
    ws = json.loads((root / 'config' / 'workspace.json').read_text())
    ws.pop('pens', None)
    ws.pop('pen_type', None)
    ws['pen_zero']['offset_mm'] = -0.15                # 시험 값은 이 0점 기준 (실제 0점이 바뀌어도 그대로)
    ws_file.write_text(json.dumps(ws))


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
    tilt = None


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


def test_no_ink_draws_deeper_second_row(monkeypatch, tmp_path):
    """첫 줄에 먹이 안 묻어 비워 두면 2줄에 더 깊게 (12/18 실기: −1.1~+0.8에서 하나도 안 묻음)"""
    import json
    import shutil
    import types
    from pathlib import Path
    import yaml
    root = Path(C.__file__).resolve().parents[1]
    ws_file = tmp_path / 'ws.json'
    _copy_ws(root, ws_file)
    cfg = yaml.safe_load((root / 'config' / 'robot.yaml').read_text())
    lines = []

    class R:
        tcp = 'x'
        def home(self): pass
        def end(self): pass
        def travel(self, *p): pass
        def force(self): return [0, 0, 0]
        def line(self, x, y, z, **k): lines.append(z)

    monkeypatch.setattr(C, 'connect', lambda *a, **k: R())
    monkeypatch.setattr(C, 'ensure_holding_pen', lambda *a, **k: False)
    answers = iter(['none', '4', '2.0'])                                # 2줄 4번째 = +0.9 +0.3
    monkeypatch.setattr('builtins.input', lambda *_: next(answers))
    ws = C.W.load(str(ws_file))
    a = types.SimpleNamespace(range=None, line_step=None, plan=False, tilt=None, grip_z=None,
                              skip_grip_check=True)
    assert C.cmd_pen_check(ws, cfg, a) is True
    assert ws['pen_zero']['offset_mm'] == 1.2                     # 2줄에서 읽은 값, 굵기 2.0 → 그대로
    assert json.dumps(ws)                                          # 저장 가능한 모양



def test_skip_or_empty_answer_draws_nothing_more(monkeypatch, tmp_path):
    """모르겠음(skip)·창 닫기('')는 더 긋지 않고 끝 (12/18 검토: 전에는 ''가 더 깊게 한 줄 더)"""
    import shutil
    import types
    from pathlib import Path
    import yaml
    root = Path(C.__file__).resolve().parents[1]
    ws_file = tmp_path / 'ws.json'
    _copy_ws(root, ws_file)
    cfg = yaml.safe_load((root / 'config' / 'robot.yaml').read_text())
    for ans in ('skip', ''):
        lines = []

        class R:
            tcp = 'x'
            def home(self): pass
            def end(self): pass
            def travel(self, *p): pass
            def force(self): return [0, 0, 0]
            def line(self, x, y, z, **k): lines.append(z)

        monkeypatch.setattr(C, 'connect', lambda *a, **k: R())
        monkeypatch.setattr('builtins.input', lambda *_: ans)
        ws = C.W.load(str(ws_file))
        before = ws['pen_zero']
        a = types.SimpleNamespace(range=None, line_step=None, plan=False, tilt=None, grip_z=None,
                                  skip_grip_check=True)
        assert C.cmd_pen_check(ws, cfg, a) is False
        assert ws['pen_zero'] == before and len(lines) == 3 * 20          # 1줄 20개만 (선마다 line 3번)


def test_connect_failure_still_puts_pen_back(monkeypatch, tmp_path):
    import shutil
    import types
    from pathlib import Path
    import pytest
    import yaml
    root = Path(C.__file__).resolve().parents[1]
    ws_file = tmp_path / 'ws.json'
    _copy_ws(root, ws_file)
    cfg = yaml.safe_load((root / 'config' / 'robot.yaml').read_text())
    back = []
    monkeypatch.setattr(C, 'ensure_holding_pen', lambda *a, **k: True)
    monkeypatch.setattr(C, 'put_back_pen', lambda a, picked, **k: back.append(picked))

    def boom(*a, **k):
        raise SystemExit('연결 실패')
    monkeypatch.setattr(C, 'connect', boom)
    a = types.SimpleNamespace(range=None, line_step=None, plan=False, tilt=None, grip_z=None,
                              skip_grip_check=False)
    with pytest.raises(SystemExit):
        C.cmd_pen_check(C.W.load(str(ws_file)), cfg, a)
    assert back == [True]
