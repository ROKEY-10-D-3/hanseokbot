"""붓펜 종류 (굵은·얇은): 길이·0점·측정표를 종류마다 따로 두고 바꿔 끼움 (12/18)."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import workspace_lib as W  # noqa: E402

CFG = {'writing': {'lut': 'brush_lut/data/thick/lut.json'}}


def _ws():
    return {'pen': {'tilt': {'length_mm': 39.56}}, 'pen_zero': {'offset_mm': -0.15}}


def test_default_is_thick_and_robot_yaml_lut():
    ws = _ws()
    assert W.pen_type(ws) == 'thick'
    assert W.lut_path(CFG, ws) == 'brush_lut/data/thick/lut.json'


def test_switch_keeps_each_pens_values(tmp_path):
    ws = _ws()
    W.use_pen(ws, 'thin')                          # 얇은 붓은 아직 안 잼 → 지금 값 그대로
    assert ws['pen_type'] == 'thin' and ws['pens']['thick']['tilt']['length_mm'] == 39.56
    ws['pen']['tilt'] = {'length_mm': 37.54}       # 얇은 붓으로 잼
    ws['pen_zero'] = {'offset_mm': 0.1}
    ws['pens']['thin'] = {'lut': 'brush_lut/data/thin/lut.json'}
    p = tmp_path / 'workspace.json'
    W.save(p, ws)                                  # 저장하면 지금 종류에 기록
    ws = W.load(p)
    assert ws['pens']['thin']['tilt']['length_mm'] == 37.54 and ws['pens']['thin']['lut'].endswith('thin/lut.json')
    assert W.lut_path(CFG, ws) == 'brush_lut/data/thin/lut.json'
    W.use_pen(ws, 'thick')
    assert ws['pen']['tilt']['length_mm'] == 39.56 and ws['pen_zero']['offset_mm'] == -0.15
    assert W.lut_path(CFG, ws) == 'brush_lut/data/thick/lut.json'
    W.use_pen(ws, 'thin')
    assert ws['pen']['tilt']['length_mm'] == 37.54 and ws['pen_zero']['offset_mm'] == 0.1


def test_unknown_kind_rejected():
    import pytest
    with pytest.raises(ValueError):
        W.use_pen(_ws(), 'medium')


def test_real_thin_lut_is_monotonic():
    p = Path(__file__).resolve().parents[3] / 'brush_lut/data/2026-12-18_thin/lut.json'
    rows = json.loads(p.read_text())['h']
    w = [r['width_mm'] for r in rows]
    assert w == sorted(w) and all(r['depth_mm'] >= 0 for r in rows)
