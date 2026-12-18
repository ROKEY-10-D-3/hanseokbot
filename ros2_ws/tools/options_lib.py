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
    'speed':        ('float', 1.0, 30.0, 6.0, '획 속도 [mm/s]', '느릴수록 고움. 지금 값은 options.json'),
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
    'warmup':       ('bool', None, None, False, '길들이기 선 긋기', '쓰기 전 연습지(robot.yaml warmup_pad)에 짧은 선'),
    'warmup_depth': ('float', 0.3, 2.2, 1.6, '길들이기 선 깊이 [mm]', ''),
    # 멈춤 문턱 (E5). 1.2의 근거: 12/15 쓰기 3회(0.1 s 이어진 최대) 보통 획 30개 최대 +0.69 N, 0점 아래 3.5 mm +0.70~0.91,
    # 일부러 4.0~4.3 mm +1.11~2.17 (9획 중 8획이 1.2 넘음). 끄는 값은 없음. 이어지는 시간은 robot.yaml force_guard.hold_s
    'force_limit':  ('float', 1.0, 2.5, 1.2, '과도한 누름 한계 [N]', '쓰는 중 붓을 누르는 힘이 이 값을 넘으면 멈춤. 시험으로 정한 값 1.2'),
    'smooth_air':   ('bool', None, None, False, '글씨 획 사이 부드러운 이동',
                     '위 → 옆 → 아래를 멈추지 않고 한 번에. 다음 글씨부터 적용. 아래 「멈춤 없이 잇기」를 켜면 그쪽이 우선'),
    # 글씨 작업만 (12/16). 로봇 노드와 write_text --text-join
    'text_join':       ('bool', None, None, False, '글씨 획 멈춤 없이 잇기',
                        '여러 획을 둥근 공중 길로 이어 한 번에 씀. 종이 위는 획 속도, 공중은 아래 속도 (획 속도 6으로 실기 1회)'),
    'text_join_speed': ('float', 10.0, 40.0, 30.0, '이어 쓸 때 공중 속도 [mm/s]', '가상에서 45는 미리 줄이느라 더 느렸음'),
    'text_join_up_mm': ('float', 3.0, 10.0, 4.0, '이어 쓸 때 드는 높이 [mm]', '판이 뜨면 높일 것'),
    # 붓 초상화 그림 획에만 (12/16, 이름 글자는 위 글씨 값). write_text에는 없는 옵션
    'portrait_speed':  ('float_or_none', 1.0, 30.0, None, '그림 획 속도 [mm/s]', '비우면 글씨 획 속도와 같음'),
    'portrait_min_mm': ('float', 0.52, 1.0, 0.58, '그림에서 가장 가는 획 굵기 [mm]',
                        '붓펜 측정표에서 0.52 = 깊이 0(닿기 직전). 작을수록 가늘지만 끊길 수 있음'),
    'portrait_thin':  ('bool', None, None, False, '붓보다 가는 선도 그리기',
                       '켜면 미리보기의 가는 선을 굵게 올리거나 빼지 않고 그대로 그림(위 가장 가는 획 굵기는 안 씀). '
                       '붓이 닿을 듯 말 듯한 깊이라 종이에서는 끊기거나 더 굵을 수 있음. 새로 찍는 사진부터'),
    'portrait_depth_min': ('float', 0.0, 0.6, 0.0, '그림 가는 선 최소 깊이 [mm, 0점 기준]',
                           '이보다 얕게 지나가는 그림 선만 이만큼 누름. 획 수·모양, 굵은 선, 이름 글자는 그대로. 0 = 끔. '
                           '깊을수록 가는 선이 굵어짐 (측정표: 0.2 = 약 0.65 mm). 다음 그림부터'),
    'portrait_outline': ('bool', None, None, True, '얼굴 맨 바깥선 한 번에 두껍게',
                         '어깨 → 얼굴 → 머리 → 반대쪽 어깨를 한 획으로 잇고 조금 두껍게. 미리보기에도 그렇게 보임. 끄면 사진에서 딴 선 그대로. 새로 찍는 사진부터'),
    'portrait_limit_s': ('float_or_none', 60.0, 900.0, None, '초상화 한 장 목표 시간 [s]',
                         '이름까지. 넘으면 옷 → 잔머리 순으로 획을 뺌(눈·코·입은 남김). 비우면 다 그림. 어림 계산'),
    # 아래는 그림 작업 전체(이름 글자까지)의 획 사이 이동. 글씨 작업은 위 smooth_air가 따로 정함
    'portrait_smooth_air': ('bool', None, None, False, '그림 획 사이 부드러운 이동', '멈추지 않고 한 번에 다음 획으로 (12/16 실기 92획). 아래 세 값은 켰을 때만'),
    'portrait_join':       ('bool', None, None, False, '그림 획 멈춤 없이 잇기',
                            '여러 획을 둥근 공중 길로 이어 한 번에 그림. 아래 이동 속도·높이를 씀. 켜면 부드러운 이동보다 우선 (실기 확인 전)'),
    'portrait_air_speed':  ('float', 10.0, 60.0, 30.0, '그림 획 사이 이동 속도 [mm/s]', '글씨 실기 확인은 30까지'),
    'portrait_air_acc':    ('float', 50.0, 300.0, 100.0, '그림 획 사이 이동 가속도 [mm/s²]', ''),
    # 하한 2.5: 이탈·진입점이 첫 먹 높이 위 0.5 mm라 붓 끝은 종이 위 3.0 mm = 눌렸던 붓이 펴지는 최대 깊이 2.2 mm + 여유 0.8.
    # 평면 오차(RMS 0.014 mm)는 작지만 종이 교체판이 뜨는 양은 잰 적이 없어(12/16 사용자) 이보다 낮추지 않는다
    'portrait_air_up_mm':  ('float_or_none', 2.5, 10.0, None, '그림 획 사이 드는 높이 [mm]', '비우면 robot.yaml safe_height. 판이 뜨면 낮추지 말 것'),
    'portrait_side_acc':   ('float_or_none', 30.0, 400.0, None, '그림 곡선 옆 가속 한계 [mm/s²]',
                            '비우면 끔. 많이 휜 획만 느리게: 속도 = √(한계 × 곡률 반지름), 글씨 획 속도보다 느려지지는 않음'),
}
PORTRAIT_ONLY = tuple(k for k in SCHEMA if k.startswith('portrait_'))


# 없앤 옵션: 예전 파일(history·이전 options.json)에 남아 있어도 경고 없이 버린다.
# vertical = 예전 수직 잡기 (12/18 없앰, 붓펜은 늘 robot.yaml tilt_grip으로 기울여 잡음)
REMOVED = ('vertical',)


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
        if k in REMOVED:
            continue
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
