"""모든 시험 공통: 붓펜 상태 기록(pen_state.json·brush_side.json)을 진짜 파일 대신 임시 폴더에 쓴다.
로봇 PC에서 pytest를 돌려도 그 PC의 붓펜 상태 기록이 바뀌지 않게 (12/15, 로봇 노드가 기록을 남기기 시작함)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pen_state as PST  # noqa: E402


@pytest.fixture(autouse=True)
def _pen_state_in_tmp(tmp_path, monkeypatch):
    sf, df = tmp_path / 'pen_state.json', tmp_path / 'brush_side.json'
    save, load, flip, side = PST.save, PST.load, PST.flip_side, PST.load_side
    monkeypatch.setattr(PST, 'STATE_FILE', sf)
    monkeypatch.setattr(PST, 'SIDE_FILE', df)
    monkeypatch.setattr(PST, 'save', lambda state, by, note='', path=None: save(state, by, note, path or sf))
    monkeypatch.setattr(PST, 'load', lambda path=None: load(path or sf))
    monkeypatch.setattr(PST, 'flip_side', lambda by, path=None: flip(by, path or df))
    monkeypatch.setattr(PST, 'load_side', lambda path=None: side(path or df))
