"""options_lib.py — 글씨 옵션 파일 ros2_ws/config/options.json 읽기·검사·저장 (2026-12-15)

명령줄 옵션으로 바꾸던 write_text 기본값을 JSON 파일 하나로 모은다. PyQt 관리자 '보정·설정' 탭이 이 파일을 고치고,
write_text.py는 이 값을 기본값으로 쓴다(명령줄에 같은 옵션을 주면 명령줄이 이김).
로봇 노드(hanseokbot_node, PR #20)도 load_options()를 부르면 같은 값을 쓴다.

  - 값마다 범위를 정해 두고(SCHEMA), 범위 밖·모르는 이름은 버리고 경고만 남긴다(기본값 사용).
  - 저장할 때 예전 파일은 config/history/options_v<버전>_<시각>.json으로 남긴다(workspace.json과 같은 방식).
  - 붓펜 0점·길이 같은 '측정값'은 여기 두지 않는다: 원본은 workspace.json(calibrate.py가 씀).
"""
from __future__ import annotations

import json
import os
import shutil
import time
from pathlib import Path

CONFIG = Path(__file__).resolve().parent.parent / 'config'
OPTIONS_JSON = CONFIG / 'options.json'

# 이름: (종류, 최소, 최대, 기본값, 화면 이름, 설명) — 기본값은 write_text.py argparse 기본값과 같아야 함 (tests)
SCHEMA = {
    'speed':        ('float', 1.0, 30.0, 6.0, '획 속도 [mm/s]', '느릴수록 고움 (12/13 채택 6)'),
    'acc':          ('float', 20.0, 400.0, 100.0, '획 가속도 [mm/s²]', ''),
    'depth_min':    ('float', 0.0, 2.2, 0.0, '가장 가는 획 깊이 [mm, 0점 기준]', '0 = 먹이 처음 묻는 곳'),
    'depth_max':    ('float_or_none', 0.3, 2.2, None, '가장 굵은 획 깊이 [mm, 0점 기준]', '비우면 측정 한계(zero.max_depth_mm)'),
    'lead_mm':      ('float', 0.0, 3.0, 0.5, '공중 진입·이탈 거리 [mm]', ''),
    'lift_mm':      ('float', 1.0, 10.0, 3.0, '진입·이탈점 높이 [mm]', ''),
    'start_slope':  ('float', 0.0, 2.0, 0.5, '시작 깊이 경사 [mm/mm]', '0 = 끔'),
    'end':          ('choice', ('needle', 'hold', 'off'), None, 'needle', '세로획 끝처리 방식',
                     'needle = D1 현침(기본, 12/15) · hold = D2 수로(예전 기본) · off = 끔'),
    'needle_mm':    ('float', 2.0, 15.0, 8.0, 'D1 현침 길이 [mm]', '끝에서 깊이를 0까지 줄이는 길이 (짧은 획은 길이의 절반)'),
    'end_hold':     ('float', 0.0, 1.0, 0.8, 'D2 수로 K', 'hold일 때만: 끝 쪽 최대 깊이 × K 유지 (0 = 끔)'),
    'resample':     ('float', 0.5, 5.0, 1.5, '점 재분할 간격 [mm]', ''),
    'ring_slope':   ('float', 0.0, 2.0, 1.0, '닫힌 획(ㅇ) 시작 경사 [mm/mm]', '0 = 시작 깊이 경사와 같게'),
    'curve_k':      ('float', 0.0, 0.6, 0.0, '곡선 누름 줄이기 K', 'ㅇ처럼 계속 도는 곳 깊이 × (1 − K). 0 = 끔 (12/15 실기 0.3: ㅇ 2.0 → 1.5 mm)'),
    'cell_mm':      ('float_or_none', 15.0, 40.0, None, '글자 칸 크기 [mm]', '비우면 robot.yaml writing.cell_mm'),
    'warmup':       ('bool', None, None, False, '길들이기 선 긋기', '쓰기 전 쓰기 영역 안에 짧은 선'),
    'warmup_depth': ('float', 0.3, 2.2, 1.6, '길들이기 선 깊이 [mm]', ''),
    'vertical':     ('bool', None, None, False, '예전 수직 잡기', '끄면 기울여 깊게 잡기(기본)'),
}


def defaults() -> dict:
    return {k: v[3] for k, v in SCHEMA.items()}


def check(name, value):
    """(값, 오류 문구 또는 None). 범위 밖이면 오류."""
    if name not in SCHEMA:
        return None, f'모르는 옵션 {name}'
    kind, lo, hi, _, label, _ = SCHEMA[name]
    if kind == 'choice':                           # lo = 고를 수 있는 값들
        if value in lo:
            return value, None
        return None, f"{label}: {value!r}는 {'/'.join(lo)} 중 하나가 아님"
    if kind == 'bool':
        if isinstance(value, bool):
            return value, None
        return None, f'{label}: 참/거짓이어야 함'
    if value is None or value == '':
        if kind == 'float_or_none':
            return None, None
        return None, f'{label}: 값이 비어 있음'
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None, f'{label}: 숫자가 아님 ({value!r})'
    if not lo <= v <= hi:
        return None, f'{label}: {v:g}는 범위 {lo:g}~{hi:g} 밖'
    return v, None


def validate(values: dict):
    """(쓸 수 있는 값만, 오류 목록)"""
    ok, errs = {}, []
    for k, v in (values or {}).items():
        val, err = check(k, v)
        if err:
            errs.append(err)
        else:
            ok[k] = val
    return ok, errs


def load_options(path=None, warn=print) -> dict:
    """기본값 + 파일 값(검사 통과한 것만). 파일이 없으면 기본값."""
    path = Path(path or OPTIONS_JSON)
    out = defaults()
    if not path.exists():
        return out
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError) as e:
        warn(f'경고: {path.name}를 읽지 못해 기본값을 씀 ({e})')
        return out
    ok, errs = validate(data.get('write_text') or {})
    for e in errs:
        warn(f'경고: {path.name} {e} → 기본값')
    out.update(ok)
    return out


def changed(values: dict) -> dict:
    """기본값과 다른 것만 (화면·로그 표시용)"""
    d = defaults()
    return {k: v for k, v in values.items() if k in d and v != d[k]}


def save_options(values: dict, path=None, history=True, note='') -> Path:
    """검사 → 예전 파일을 history에 → 저장. 범위 밖이면 ValueError (아무것도 안 씀)."""
    path = Path(path or OPTIONS_JSON)
    ok, errs = validate(values)
    if errs:
        raise ValueError('; '.join(errs))
    old = {}
    if path.exists():
        try:
            old = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            old = {}
        if history:
            hist = path.parent / 'history'
            hist.mkdir(parents=True, exist_ok=True)
            stamp = (old.get('updated') or time.strftime('%Y-%m-%dT%H:%M:%S')).replace(':', '')
            shutil.copy(path, hist / f'options_v{old.get("version", 0)}_{stamp}.json')
    data = {
        'note': '글씨 기본 옵션. PyQt 관리자 보정·설정 탭 또는 직접 편집. 명령줄 옵션이 이 값보다 우선. 범위는 ros2_ws/tools/options_lib.py SCHEMA',
        'version': int(old.get('version', 0)) + 1,
        'updated': time.strftime('%Y-%m-%dT%H:%M:%S'),
        'changed_by': note,
        'write_text': {k: ok.get(k, v) for k, v in defaults().items()},
    }
    # 임시 파일에 쓰고 바꿔치기: 노드가 글씨마다 이 파일을 읽으므로 반쯤 쓰인 파일을 읽지 않게 (12/15 QA)
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False) + '\n', encoding='utf-8')
    os.replace(tmp, path)
    return path
