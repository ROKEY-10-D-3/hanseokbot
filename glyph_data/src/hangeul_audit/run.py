"""Run: PYTHONPATH=src python3 -m hangeul_audit.run --output outputs/baseline_v1"""
import argparse
from collections import Counter
import csv
from datetime import datetime, timezone
import hashlib
import json
import logging
import math
from pathlib import Path
import platform
import sys
import time
import numpy as np
import cairo
import scipy
from PIL import __version__ as pillow_version
from fontTools import version as fonttools_version
from fontTools.ttLib import TTFont
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from .geometry import glyph_bounds, make_grid, target_mask, sweep_mask, compare, path_metrics
from .report import preview, contact_sheets, write_html

ROOT=Path(__file__).resolve().parents[2]


def dump(path, value):
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8')


def write_csv(path, rows):
    if not rows:
        path.write_text('',encoding='utf-8'); return
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)


def digest(path): return hashlib.sha256(path.read_bytes()).hexdigest()


def validate(data, font):
    cmap=font.getBestCmap(); paths=[]; point_count=0; extra_g=set(); extra_s=set()
    for c,g in data.items():
        if len(c)!=1 or ord(c) not in cmap: raise ValueError(f'Missing mapping: {c}')
        extra_g.update(set(g)-{'w','t','s'})
        for s in g['s']:
            p=np.asarray(s['p'],dtype=float)
            if p.ndim!=2 or p.shape[1]!=3 or not len(p) or not np.isfinite(p).all() or (p[:,2]<0).any():
                raise ValueError(f'Invalid points: {c}')
            if s.get('n'): raise ValueError('Nib stamps unsupported in this circular baseline')
            extra_s.update(set(s)-{'p','d','a','r','n'})
            paths.append(s); point_count+=len(p)
    if extra_g or extra_s: raise ValueError(f'Unrecognized fields: {extra_g}, {extra_s}')
    return {'characters':len(data),'paths':len(paths),'points':point_count,
            'single_point_paths':sum(len(s['p'])==1 for s in paths),
            'characters_with_single_point_paths':sum(any(len(s['p'])==1 for s in g['s']) for g in data.values()),
            'zero_width_points':sum(p[2]==0 for s in paths for p in s['p']),
            'consecutive_duplicate_xy':sum(a[:2]==b[:2] for s in paths for a,b in zip(s['p'],s['p'][1:])),
            'paths_with_r':sum('r' in s for s in paths),'paths_with_n':sum('n' in s for s in paths),
            'r_values':dict(Counter(str(s['r']) for s in paths if 'r' in s))}


def sample_inside(mask, paths, grid, flip=False):
    p=np.concatenate(paths); x=p[:,0]; y=p[:,1]*(-1 if flip else 1)
    ix=np.floor((x-grid.x0)/grid.step).astype(int); iy=np.floor((y-grid.y0)/grid.step).astype(int)
    valid=(ix>=0)&(iy>=0)&(ix<grid.width)&(iy<grid.height)
    count=int(mask[iy[valid],ix[valid]].sum())
    return count,len(p)


def analyze(c,g,gs,cmap,step,tolerance):
    paths=[np.asarray(s['p'],dtype=float) for s in g['s']]
    name=cmap[ord(c)]; bounds=glyph_bounds(gs,name); grid=make_grid(bounds,paths,step)
    target=target_mask(gs,name,grid,tolerance)
    coverage=np.zeros(target.shape,dtype=np.uint16)
    for p in paths: coverage+=sweep_mask(p,grid)
    swept=coverage>0
    row={'char':c,'codepoint':f'U{ord(c):04X}','paths':len(paths),'points':sum(map(len,paths)),
         'single_point_paths':sum(len(p)==1 for p in paths),
         'zero_width_points':sum(int((p[:,2]==0).sum()) for p in paths),
         'priority_paths':sum('r' in s for s in g['s']),
         'ttf_composite':bool(gs.glyfTable[name].isComposite()) if hasattr(gs,'glyfTable') else False}
    row.update(compare(target,swept,step)); row.update(path_metrics(paths))
    row['multi_path_overlap_ratio']=int((coverage>1).sum())/int(target.sum())
    good,n=sample_inside(target,paths,grid); flipped,_=sample_inside(target,paths,grid,True)
    row.update({'source_centers_inside':good,'flipped_y_centers_inside':flipped,
                'source_centers_inside_ratio':good/n,'flipped_y_centers_inside_ratio':flipped/n,
                'grid_width':grid.width,'grid_height':grid.height})
    value=ord(c)-0xAC00
    if 0<=value<11172:
        row.update({'initial_jamo_index':value//588,'medial_jamo_index':(value%588)//28,'final_jamo_index':value%28})
    else: row.update({'initial_jamo_index':-1,'medial_jamo_index':-1,'final_jamo_index':-1})
    # Fixed split for future development/validation; no fitting has occurred yet.
    row['split']='validation' if int(hashlib.sha256(c.encode()).hexdigest(),16)%5==0 else 'development'
    tags=[]
    if row['single_point_paths']: tags.append('single-point')
    if row['zero_width_points']: tags.append('zero-width')
    if row['priority_paths']: tags.append('priority-r')
    if row['target_holes_4']: tags.append('holes')
    if row['target_components_8']>1: tags.append('separated-ink')
    if row['multi_path_overlap_ratio']>0.02: tags.append('path-overlap')
    if row['turn_ge90_count']: tags.append('sharp-turn')
    if row['width_slope_gt075_count']: tags.append('steep-width')
    tags.append('final-consonant' if row['final_jamo_index']>0 else 'no-final')
    row['tags']=';'.join(tags)
    return row,paths,target,swept,grid


def select_representatives(rows, limit):
    selected={}; lookup={r['char']:r for r in rows}
    def add(r,reason):
        selected.setdefault(r['char'],{'char':r['char'],'codepoint':r['codepoint'],'split':r['split'],'reasons':[]})['reasons'].append(reason)
    for c in '가각갈말한복물':
        if c in lookup: add(lookup[c],'user-priority debugging case')
    ordered=sorted(rows,key=lambda r:(r['iou'],r['char']))
    for q in [0,0.1,0.25,0.5,0.75,0.9,1]:
        add(ordered[round(q*(len(rows)-1))],f'IoU quantile {q}')
    for field in ['excess_ratio','missing_ratio','boundary_max_fu','single_point_paths','max_turn_deg','max_abs_width_slope','target_holes_4','paths','multi_path_overlap_ratio']:
        add(max(rows,key=lambda r:r[field]),'maximum '+field)
    def features(r):
        return set(r['tags'].split(';'))|{f'initial:{r["initial_jamo_index"]}',f'medial:{r["medial_jamo_index"]}',f'final:{r["final_jamo_index"]}'}
    covered=set().union(*(features(lookup[c]) for c in selected))
    while len(selected)<min(limit,len(rows)):
        remaining=[r for r in rows if r['char'] not in selected]
        r=max(remaining,key=lambda r:len(features(r)-covered))
        new=features(r)-covered
        if not new: break
        add(r,'additional feature coverage: '+', '.join(sorted(new)))
        covered|=new
    return {'method':'deterministic extremes + quantiles + greedy categorical coverage; not statistically representative',
            'purpose':'geometry/structure review and resolution checking, not evidence of general accuracy',
            'requested_limit':limit,'count':len(selected),'covered_features':sorted(covered),'glyphs':list(selected.values())}


def distribution(values):
    a=np.asarray(values,dtype=float)
    return {'mean':float(a.mean()),'median':float(np.median(a)),'p05':float(np.percentile(a,5)),
            'p95':float(np.percentile(a,95)),'min':float(a.min()),'max':float(a.max())}


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--input',type=Path,default=ROOT/'data/chosun_gs')
    ap.add_argument('--output',type=Path,default=ROOT/'outputs/baseline_v1')
    ap.add_argument('--font',type=Path,help='Explicit TTF; default resolve by manifest SHA-256')
    ap.add_argument('--step',type=float,default=4)
    ap.add_argument('--fine-step',type=float,default=2)
    ap.add_argument('--mm-per-em',type=float,default=25)
    ap.add_argument('--curve-tolerance-px',type=float,default=0.05)
    ap.add_argument('--representatives',type=int,default=36)
    ap.add_argument('--chars',default='',help='Optional smoke-run subset; default all characters')
    args=ap.parse_args()
    if not all(math.isfinite(v) and v>0 for v in [args.step,args.fine_step,args.mm_per_em,args.curve_tolerance_px]):
        ap.error('step, fine-step, mm-per-em and curve tolerance must be finite positive values')
    if args.fine_step>=args.step: ap.error('fine-step must be smaller than step')
    if args.representatives<1: ap.error('representatives must be positive')
    if args.output.exists(): ap.error('output already exists; choose a new run directory to preserve results')
    logging.getLogger('fontTools').setLevel(logging.ERROR)
    manifest=json.loads((args.input/'manifest.json').read_text())
    expected=manifest['files']['unknown.ttf']['sha256']
    matches=[p for p in args.input.glob('*.ttf') if digest(p)==expected]
    font_path=args.font or (matches[0] if len(matches)==1 else None)
    if font_path is None: ap.error('Cannot resolve one input font by manifest hash; provide --font')
    if digest(font_path)!=expected: ap.error('Font hash differs from source manifest')
    for name in ['glyphData.json','bundle.ts']:
        if digest(args.input/name)!=manifest['files'][name]['sha256']: ap.error(f'{name} hash differs from source manifest')
    data=json.loads((args.input/'glyphData.json').read_text()); font=TTFont(font_path)
    audit=validate(data,font); gs=font.getGlyphSet(); cmap=font.getBestCmap(); upem=font['head'].unitsPerEm
    if args.chars:
        absent=set(args.chars)-set(data)
        if absent: ap.error('characters absent from input: '+''.join(sorted(absent)))
        data={c:data[c] for c in sorted(set(args.chars))}
    out=args.output; out.mkdir(parents=True); (out/'previews').mkdir(); (out/'outlines').mkdir()
    started=time.perf_counter(); rows=[]; failures=[]; grids={}
    for j,c in enumerate(sorted(data)):
        try:
            row,paths,target,swept,grid=analyze(c,data[c],gs,cmap,args.step,args.curve_tolerance_px)
            row['target_area_mm2']=row['target_area_fu2']*(args.mm_per_em/upem)**2
            row['excess_area_mm2']=row['excess_area_fu2']*(args.mm_per_em/upem)**2
            row['missing_area_mm2']=row['missing_area_fu2']*(args.mm_per_em/upem)**2
            row['path_length_mm']=row['path_length_fu']*args.mm_per_em/upem
            preview(c,paths,target,swept,grid,row,font_path).save(out/'previews'/f'{row["codepoint"]}.png')
            pen=SVGPathPen(gs); gs[cmap[ord(c)]].draw(TransformPen(pen,(1,0,0,-1,0,0)))
            x0,y0=grid.x0,grid.y0; w=grid.width*grid.step; h=grid.height*grid.step
            (out/'outlines'/f'{row["codepoint"]}.svg').write_text(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{x0} {y0} {w} {h}"><path fill="black" fill-rule="nonzero" d="{pen.getCommands()}"/></svg>')
            rows.append(row); grids[c]=grid.__dict__
        except Exception as e:
            failures.append({'char':c,'error':repr(e)})
        if (j+1)%50==0 or j+1==len(data):
            print(f'{j+1}/{len(data)} analyzed; failures={len(failures)}',flush=True)
    dump(out/'failures.json',failures); dump(out/'input_audit.json',audit)
    errors={r['char']:r['error'] for r in failures}
    write_csv(out/'status.csv',[{'char':c,'status':'failed' if c in errors else 'baseline_only_order_unvalidated',
                               'error':errors.get(c,'')} for c in sorted(data)])
    if not rows: raise RuntimeError('All glyphs failed; inspect failures.json')
    write_csv(out/'diagnostics.csv',rows)
    representatives=select_representatives(rows,args.representatives)
    dump(out/'representatives.json',representatives)
    lookup={r['char']:r for r in rows}; resolution=[]
    for item in representatives['glyphs']:
        c=item['char']; coarse=lookup[c]
        fine,*_=analyze(c,data[c],gs,cmap,args.fine_step,args.curve_tolerance_px)
        r={'char':c,'coarse_step_fu':args.step,'fine_step_fu':args.fine_step}
        for key in ['iou','excess_ratio','missing_ratio','boundary_mean_fu','target_area_fu2']:
            r['coarse_'+key]=coarse[key]; r['fine_'+key]=fine[key]; r['delta_'+key]=fine[key]-coarse[key]
        resolution.append(r)
    write_csv(out/'resolution_check.csv',resolution)
    # Preserve source points and all original timing/priority fields without treating them as robot instructions.
    exported=[]
    for c in sorted(data):
        for i,s in enumerate(data[c]['s']):
            for j,(x,y,w) in enumerate(s['p']):
                exported.append({'char':c,'source_path_index':i,'source_point_index':j,'x_fu':x,'y_fu':y,'width_fu':w,
                                 'radius_fu':w/2,'x_mm':x*args.mm_per_em/upem,'y_mm':y*args.mm_per_em/upem,
                                 'width_mm':w*args.mm_per_em/upem,'source_d':s['d'],'source_a':s['a'],
                                 'source_t':data[c]['t'],'source_r':s.get('r',0),
                                 'source_path_start':j==0,'order_validated':False,'provenance':'original_raster'})
    write_csv(out/'source_points.csv',exported)
    code_files=sorted(Path(__file__).parent.glob('*.py'))
    summary={'created_utc':datetime.now(timezone.utc).isoformat(),'requested_count':len(data),'success_count':len(rows),'failed_count':len(failures),
             'status':'unmodified_raster_baseline_only','input_audit':audit,
             'settings':{'step_fu':args.step,'fine_step_fu':args.fine_step,'units_per_em':upem,'mm_per_em':args.mm_per_em,
                         'step_mm_at_requested_scale':args.step*args.mm_per_em/upem,'curve_tolerance_px':args.curve_tolerance_px,
                         'curve_tolerance_fu':args.curve_tolerance_px*args.step,'fill':'nonzero','antialias':'none',
                         'coverage':'analytic linearly varying disks, grid-center classification','clip_to_target':False,
                         'y_transform':'TTF (x,y) -> (x,-y); Raster unchanged','seed':'no randomness',
                         'coordinate_origin':'font baseline; x right, y down','timing_priority_policy':'preserved, ignored in static union'},
             'input_sha256':{p.name:digest(p) for p in [font_path,args.input/'glyphData.json',args.input/'bundle.ts']},
             'code_sha256':{p.name:digest(p) for p in code_files},
             'versions':{'python':platform.python_version(),'numpy':np.__version__,'scipy':scipy.__version__,'fontTools':fonttools_version,'cairo':cairo.cairo_version_string(),'pycairo':cairo.version,'Pillow':pillow_version},
             'metrics':{k:distribution([r[k] for r in rows]) for k in ['iou','excess_ratio','missing_ratio','boundary_mean_fu','path_length_fu']},
             'alignment':{'source_centers_inside_ratio':sum(r['source_centers_inside'] for r in rows)/sum(r['points'] for r in rows),
                          'flipped_y_centers_inside_ratio':sum(r['flipped_y_centers_inside'] for r in rows)/sum(r['points'] for r in rows)},
             'tag_counts':dict(Counter(t for r in rows for t in r['tags'].split(';'))),
             'worst_iou':[{'char':r['char'],'iou':r['iou']} for r in sorted(rows,key=lambda r:r['iou'])[:10]],
             'resolution_check':{'characters':len(resolution),'max_abs_iou_delta':max(abs(r['delta_iou']) for r in resolution),
                                 'median_abs_iou_delta':float(np.median([abs(r['delta_iou']) for r in resolution]))},
             'runtime_seconds_before_report':time.perf_counter()-started}
    dump(out/'summary.json',summary); dump(out/'grids.json',grids)
    contact_sheets(rows,out,font_path); write_html(rows,summary,out)
    contact_sheets([lookup[item['char']] for item in representatives['glyphs']],out,font_path,prefix='representatives')
    write_report(out,summary,representatives)
    print(json.dumps({'output':str(out),'success':len(rows),'failed':len(failures),'iou':summary['metrics']['iou'],
                      'alignment':summary['alignment'],'resolution':summary['resolution_check']},ensure_ascii=False),flush=True)
    if failures: sys.exit(1)


def write_report(out,s,reps):
    m=s['metrics']; settings=s['settings']
    report=f'''# 전체 문자 초기 진단 결과

- 요청 {s['requested_count']}자, 성공 {s['success_count']}자, 실패 {s['failed_count']}자. 미보정 Raster 기준선.
- IoU 평균 {m['iou']['mean']:.6f}, 중앙값 {m['iou']['median']:.6f}, p05 {m['iou']['p05']:.6f}, 최저 {m['iou']['min']:.6f}.
- 외부 초과/목표 면적 평균 {m['excess_ratio']['mean']:.3%}, 내부 미충족/목표 면적 평균 {m['missing_ratio']['mean']:.3%}.
- 원본 점 중심의 목표 내부 비율 {s['alignment']['source_centers_inside_ratio']:.3%}; Y 반전 시 {s['alignment']['flipped_y_centers_inside_ratio']:.3%}. 이는 좌표 부호의 일관성 검사이며 획별 정답 검증은 아님.
- 대표군 {reps['count']}자에서 격자 {settings['step_fu']} → {settings['fine_step_fu']} fu 비교: IoU 변화 절댓값 최대 {s['resolution_check']['max_abs_iou_delta']:.6f}, 중앙값 {s['resolution_check']['median_abs_iou_delta']:.6f}.

## 계산 정의
- TTF: fontTools BasePen으로 복합 글리프 전개, 2차 Bézier를 3차로 변환하여 Cairo에 전달. 곡선 flattening tolerance={settings['curve_tolerance_px']} pixel ({settings['curve_tolerance_fu']} fu at base grid). Nonzero winding fill로 구멍 처리. 힌팅 없음.
- 격자: {settings['step_fu']} fu/pixel, 이진 판정. Cairo antialias 없음. 외곽선 및 모든 원의 합집합 경계에 최소 max(20 fu, 4 pixels) 여백. grids.json에 문자별 격자 기록. 이동 영역을 목표 외곽선으로 자르지 않음.
- 펜 영역: 각 선분에서 c(t), r(t)를 선형 보간. 격자 중심 q에 대해 min(|q-c(t)|²-r(t)²) ≤ 0인지를 이차식으로 계산. 이동 샘플 간격에 따른 누락 없음. 입력의 꺾인 선을 그대로 사용하며 원래 곡선을 복원한 것이 아님.
- 면적: 해당 픽셀 수 × step² (fu²). 초과=S∖T, 미충족=T∖S. 비율은 각각 |T|로 나눔. IoU=|T∩S|/|T∪S|. 경계 픽셀 양자화 오차가 남으므로 연속 영역의 정확 면적과 구별.
- 경계 거리: 4이웃 침식으로 얻은 양쪽 경계 픽셀 중심 사이 최근접 Euclidean 거리. 양 방향 표본을 합친 평균/p95/최대. 연속 외곽선 Hausdorff 거리의 정확값이 아님.
- 길이: 경로 내부 선분 길이 합; 펜 들고 이동하는 거리는 제외. 방향 변화: 인접 비영 선분의 0~180도 각; 90도 이상 개수. 폭 급변: |Δwidth|/선분 길이 > 0.75 개수. 이 기준은 진단 휴리스틱이며 원래 점 간격에 의존.
- 위상: 잉크 8연결 성분, 배경 4연결 구멍. 해상도에 따른 변화 가능. 여러 경로가 덮는 픽셀 면적/목표 면적을 중첩 비율로 표시. 획 교차 자체를 오류로 간주하지 않음.
- mm 환산: {settings['mm_per_em']} mm/em, scale=L/{settings['units_per_em']}. 면적에는 scale², 길이에는 scale 적용. 잉크 높이가 L mm라는 뜻은 아님.

## 필드·출처
- p=[x,y,width], r은 그리기 우선순위. 현재 8개 경로의 r=-1은 단어 단위 애니메이션에서 뒤로 미루는 계층. 이 정적 합집합에서는 r/d/a/t를 사용하지 않으며 source_points.csv에 보존. 올바른 한글 획순으로 인정하지 않음.
- 공식 타입: https://raw.githubusercontent.com/gkurt/tegaki/main/packages/renderer/src/types.ts
- 실제 스케줄러: https://raw.githubusercontent.com/gkurt/tegaki/main/packages/renderer/src/lib/timeline.ts
- 두 출처는 작업 시 열람한 main 기준이며 ZIP의 생성 당시 버전은 미상. 출처 코드를 프로젝트에 복제하지 않음.

## 검토 방법과 한계
- index.html에서 문자/태그 검색과 IoU 정렬. 각 그림은 TTF / 원본 경로·시작·방향 / 원형 이동 영역 / 오차 순서. 빨강=초과, 파랑=미충족, 회색=일치.
- 모든 단일점 경로 보존. 원본 순서·방향은 표시만 하며 정답으로 판정하지 않음. 형상 오차만으로 자모 간 연결 오류를 확정할 수 없음.
- representatives.json은 극값·분위수·자모/태그 범주를 덮는 검토군. 통계적 대표 표본 아님. 표본 밖 해상도 안정성까지 주장하지 않음.
- split은 문자 해시로 고정한 향후 개발/검증 구분. 이번에는 학습·튜닝·최적화 없음. 전체 기준 통계를 공개했으므로 엄밀한 맹검 평가를 주장하지 않음.
- 외곽선 clipping, 곡선 복원, 획순 자동 복원, 경로/폭 보정, 실제 붓/로봇 명령은 구현 범위 아님. 측정하지 않은 힘/Z/자세 없음.
- 아직 참조 획 구조와 보정 결과가 없으므로 전후 개선율도 없음. 전체 초기 오차가 다음 개발의 기준임.

## 다음 결정
1. 전체 태그·오차 분포와 대표군 그림을 검토하여 참조 획 구조가 필요한 유형을 지정.
2. 대표군에 출처·수동 개입을 기록한 참조 작성, 구조 정리만 한 결과를 별도 평가.
3. 폭만 보정 → 중심선+폭 보정 순서로 같은 기준선과 비교. 획끝·꺾임의 잔여 오차로 모델 확장 판단.
'''
    (out/'REPORT.md').write_text(report,encoding='utf-8')


if __name__=='__main__': main()
