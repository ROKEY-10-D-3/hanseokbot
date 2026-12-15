"""꽂기 시험 모음 요약 (place --trial, 2026-12-15): 사람이 표시한 결과별로 센서 특징이 어떻게 다른지.

  python3 ros2_ws/tools/pen_station.py place --trial --offset 2,0 --force 10   # 시험 한 번 → logs/place_trials.csv 한 줄
  python3 ros2_ws/tools/place_trials.py                                         # 모은 시험 요약
  python3 ros2_ws/tools/place_trials.py --file 다른.csv

결과(label): ok 제대로 들어감 / rim 가장자리·윗면에 걸림 / slide 비켜 미끄러짐 / wrong 다른 곳에 꽂힘 / other
특징 (pen_station.place_features):
  travel_mm   힘 제어로 내려간 거리 (뚜껑 입구 3 mm 위에서 시작 → 끝까지 들어가면 약 18 mm)
  stop_dz     멈춘 높이 − 잡는 높이 [mm] (0 근처 = 바닥까지, +18 근처 = 입구에서 막힘)
  max_dfz     아래 힘 최대 상승 [N]
  dfx/dfy     옆 힘 최대 변화 [N] (구멍과 어긋나 옆으로 밀릴 때)
  dxy_max_mm  손끝이 옆으로 밀려난 최대 거리 [mm] (순응 강성 xy 3000 N/m)
→ 결과끼리 특징이 갈리면 그 경계로 실패를 감지하고 (예: rim = 입구에서 막힘·옆 힘 작음), 복구(들어 올려
  나선형으로 xy를 옮겨 다시 넣기)를 붙인다. 자동 판정 seated인데 사람이 ok가 아니라고 한 시험이 가장 중요한 패턴.
"""
from __future__ import annotations

import argparse
import csv
import math
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT = HERE.parent / 'logs' / 'place_trials.csv'
FEATS = ('travel_mm', 'stop_dz', 'max_dfz', 'dfx_max', 'dfy_max', 'dxy_max_mm', 'dur_s')
ORDER = ('ok', 'rim', 'slide', 'wrong', 'other')


def read(path):
    with open(path, encoding='utf-8') as fh:
        rows = list(csv.DictReader(fh))
    for r in rows:
        for c in FEATS + ('offset_x', 'offset_y', 'force_n', 'peak_n'):
            try:
                r[c] = float(r[c])
            except (KeyError, TypeError, ValueError):
                r[c] = math.nan
    return rows


def rng(vals):
    v = [x for x in vals if math.isfinite(x)]
    if not v:
        return '-'
    m = sum(v) / len(v)
    return f'{m:6.2f} ({min(v):.1f}~{max(v):.1f})'


def report(rows):
    if not rows:
        return '시험 기록 없음'
    out = [f'시험 {len(rows)}개']
    out.append('결과별 특징 (평균, 최소~최대):')
    out.append(f"  {'결과':<6} {'수':>3}  " + '  '.join(f'{f:>20}' for f in FEATS))
    labels = sorted({r['label'] for r in rows}, key=lambda x: ORDER.index(x) if x in ORDER else 9)
    for lb in labels:
        g = [r for r in rows if r['label'] == lb]
        out.append(f'  {lb:<6} {len(g):>3}  ' + '  '.join(f'{rng(r[f] for r in g):>20}' for f in FEATS))
    out.append('비킨 거리별 결과 (|offset| mm → 결과 개수):')
    by = {}
    for r in rows:
        d = math.hypot(r['offset_x'], r['offset_y']) if math.isfinite(r['offset_x']) else math.nan
        by.setdefault(round(d, 1), []).append(r['label'])
    for d in sorted(by):
        cnt = {lb: by[d].count(lb) for lb in labels}
        out.append(f'  {d:4.1f} mm: ' + ', '.join(f'{lb} {n}' for lb, n in cnt.items() if n))
    for fl, name in (('True', '돌려 꽂기'), ('False', '그냥 꽂기')):
        g = [r for r in rows if r.get('flip') == fl]
        if not g:
            continue
        out.append(f'{name} — 비킨 위치별 (많이 내려갈수록 구멍에 가까움, 18 mm 근처 = 끝까지 들어감):')
        for r in sorted(g, key=lambda r: -r['travel_mm'] if math.isfinite(r['travel_mm']) else 0):
            out.append(f"  offset ({r['offset_x']:+4.1f}, {r['offset_y']:+4.1f})  내려감 {r['travel_mm']:5.1f} mm  "
                       f"멈춘 높이 {r['stop_dz']:+5.1f}  {r['label']:<5} {r.get('note') or ''}".rstrip())
    miss = [r for r in rows if r.get('auto') == 'seated' and r['label'] != 'ok']
    out.append(f"자동 판정 성공인데 사람은 실패: {len(miss)}개" + ('' if not miss else ' → ' + ', '.join(
        f"{r['time'][11:]} {r['label']} (offset {r['offset_x']:g},{r['offset_y']:g}, stop_dz {r['stop_dz']:.1f})"
        for r in miss[:6])))
    fails = [r for r in rows if r.get('auto') != 'seated' and r['label'] == 'ok']
    if fails:
        out.append(f'자동 판정 실패인데 사람은 들어감: {len(fails)}개 (판정 기준이 너무 엄격)')
    return '\n'.join(out)


def main():
    ap = argparse.ArgumentParser(description='꽂기 시험 모음(place --trial) 요약')
    ap.add_argument('--file', default=str(DEFAULT), help=f'기본 {DEFAULT}')
    a = ap.parse_args()
    if not Path(a.file).exists():
        raise SystemExit(f'{a.file} 없음: 먼저 pen_station.py place --trial ...')
    print(report(read(a.file)))


if __name__ == '__main__':
    main()
