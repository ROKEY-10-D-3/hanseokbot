"""Reproduce and independently re-evaluate a supplied LLM comparison ZIP.

Usage: PYTHONPATH=src python3 scripts/review_check.py /home/jung/Downloads/check.zip
The supplied compare.py is inspected, hashed and copied, but NOT executed here.
Its reproduction is a separate explicitly audited command.
"""
import argparse
from collections import Counter
import csv
from datetime import datetime, timezone
import hashlib
import io
import json
import logging
import math
from pathlib import Path
import shutil
import zipfile
import numpy as np
from PIL import Image, ImageDraw
from fontTools.ttLib import TTFont
from hangeul_audit.geometry import glyph_bounds,make_grid,target_mask,sweep_mask,path_metrics,segment_contains
from hangeul_audit.report import preview

ROOT=Path(__file__).resolve().parents[1]
MEMBERS=['compare.py','stroke_order_report_650.json','compare_650.csv',
         'geometry_glyphData_650.json','DEVELOPMENT_PLAN_1week (1).md']


def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()


def dump(p,d): p.write_text(json.dumps(d,ensure_ascii=False,indent=2,allow_nan=False)+'\n')


def write_csv(p,rows):
    with p.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)


def nib_bounds(g):
    result=[]
    for s in g['s']:
        for k,dx,dy,major,minor,angle in s.get('n',[]):
            if k!=int(k) or k<0 or k>=len(s['p']): raise ValueError('Invalid nib point index')
            if not all(math.isfinite(v) for v in [dx,dy,major,minor,angle]) or major<=0 or minor<=0:
                raise ValueError('Invalid nib ellipse')
            x,y=s['p'][int(k)][:2]; x+=dx;y+=dy
            a=major/2;b=minor/2;c=math.cos(angle);d=math.sin(angle)
            hx=math.hypot(a*c,b*d);hy=math.hypot(a*d,b*c)
            result.append((x-hx,y-hy,x+hx,y+hy))
    return result


def ellipse_mask(g,grid):
    out=np.zeros((grid.height,grid.width),dtype=bool)
    for s in g['s']:
        for k,dx,dy,major,minor,angle in s.get('n',[]):
            x,y=s['p'][int(k)][:2];x+=dx;y+=dy
            a=major/2;b=minor/2;c=math.cos(angle);d=math.sin(angle)
            hx=math.hypot(a*c,b*d);hy=math.hypot(a*d,b*c)
            ix0=max(0,math.floor((x-hx-grid.x0)/grid.step));ix1=min(grid.width,math.ceil((x+hx-grid.x0)/grid.step)+1)
            iy0=max(0,math.floor((y-hy-grid.y0)/grid.step));iy1=min(grid.height,math.ceil((y+hy-grid.y0)/grid.step)+1)
            qx=grid.x0+(np.arange(ix0,ix1)[None,:]+0.5)*grid.step-x
            qy=grid.y0+(np.arange(iy0,iy1)[:,None]+0.5)*grid.step-y
            out[iy0:iy1,ix0:ix1]|=((qx*c+qy*d)/a)**2+((-qx*d+qy*c)/b)**2<=1
    return out


def areas(t,p,step):
    ta=int(t.sum());inter=int((t&p).sum());union=int((t|p).sum())
    extra=int((p&~t).sum());missing=ta-inter
    return {'iou':inter/union,'excess':extra/ta,'missing':missing/ta,
            'target_area_fu2':ta*step**2,'excess_area_fu2':extra*step**2,'missing_area_fu2':missing*step**2}


def arrays(g):
    p=[np.asarray(s['p'],float) for s in g['s']]
    if any(q.ndim!=2 or q.shape[1]!=3 or not np.isfinite(q).all() or (q[:,2]<0).any() for q in p):
        raise ValueError('Invalid path')
    return p


def audit(g):
    strokes=[s for x in g.values() for s in x['s']];pts=[p for s in strokes for p in s['p']]
    return {'characters':len(g),'paths':len(strokes),'points':len(pts),
            'single_point_paths':sum(len(s['p'])==1 for s in strokes),
            'zero_width_points':sum(p[2]==0 for p in pts),
            'duplicate_xy':sum(a[:2]==b[:2] for s in strokes for a,b in zip(s['p'],s['p'][1:])),
            'nib_paths':sum(bool(s.get('n')) for s in strokes),'nibs':sum(len(s.get('n',[])) for s in strokes),
            'stroke_fields':dict(Counter(k for s in strokes for k in s))}


def evaluate(c,raster,geo,gs,cmap,step):
    a=arrays(raster);b=arrays(geo);bounds=glyph_bounds(gs,cmap[ord(c)])
    nbs=nib_bounds(geo)
    allbounds=[bounds]+nbs
    union=(min(x[0] for x in allbounds),min(x[1] for x in allbounds),
           max(x[2] for x in allbounds),max(x[3] for x in allbounds))
    grid=make_grid(union,a+b,step)
    t=target_mask(gs,cmap[ord(c)],grid)
    pa=np.zeros_like(t);pb=np.zeros_like(t)
    for p in a:pa|=sweep_mask(p,grid)
    for p in b:pb|=sweep_mask(p,grid)
    pn=pb|ellipse_mask(geo,grid)
    row={'char':c,'step_fu':step}
    for prefix,mask in [('raster',pa),('geo_round',pb),('geo_nib',pn)]:
        row.update({prefix+'_'+k:v for k,v in areas(t,mask,step).items()})
    row['round_iou_gain']=row['geo_round_iou']-row['raster_iou']
    row['geo_nib_iou_gain']=row['geo_nib_iou']-row['raster_iou']
    row['initial_jamo_index']=(ord(c)-0xAC00)//588
    row['medial_jamo_index']=((ord(c)-0xAC00)%588)//28
    for prefix,paths in [('raster',a),('geo',b)]:
        row[prefix+'_length_fu']=path_metrics(paths)['path_length_fu']
    # Check actual analytic bounds, not just whether the last raster row is empty.
    bound_list=[bounds]+nbs
    for p in a+b:
        rr=p[:,2]/2
        bound_list.append((float(np.min(p[:,0]-rr)),float(np.min(p[:,1]-rr)),float(np.max(p[:,0]+rr)),float(np.max(p[:,1]+rr))))
    row['outside_supplied_fixed_frame']=any(x1 < -100 or y1 < -950 or x2 > 1000 or y2 > 250 for x1,y1,x2,y2 in bound_list)
    return row,(a,b,t,pa,pb,pn,grid)


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('zip',type=Path)
    ap.add_argument('--output',type=Path,default=ROOT/'outputs/check_review_v1')
    ap.add_argument('--step',type=float,default=2)
    args=ap.parse_args()
    if args.output.exists():ap.error('Output exists; preserve it and choose another directory')
    if not math.isfinite(args.step) or args.step<=0:ap.error('step must be finite and positive')
    out=args.output;out.mkdir(parents=True);(out/'supplied').mkdir();(out/'previews').mkdir()
    with zipfile.ZipFile(args.zip) as z:
        if z.testzip():raise ValueError('Corrupt ZIP')
        for n in MEMBERS:
            # Explicit flat allowlist; no extractall or executable source launch.
            (out/'supplied'/n).write_bytes(z.read(n))
    raster=json.loads((ROOT/'data/chosun_gs/glyphData.json').read_text())
    geo=json.loads((out/'supplied/geometry_glyphData_650.json').read_text())
    sor=json.loads((out/'supplied/stroke_order_report_650.json').read_text())
    if set(raster)!=set(geo) or set(raster)!={g['char'] for g in sor['glyphs']}:raise ValueError('Character sets differ')
    logging.getLogger('fontTools').setLevel(logging.ERROR)
    font_path=ROOT/'data/chosun_gs/chosun.ttf';font=TTFont(font_path);gs=font.getGlyphSet();cmap=font.getBestCmap()
    if font['head'].unitsPerEm!=1000:raise ValueError('Unexpected font units')
    rows=[];order={r['char']:r for r in sor['glyphs']};selected=set('가각갈말한복물수추스흑극를흐')
    for j,c in enumerate(sorted(raster)):
        row,state=evaluate(c,raster[c],geo[c],gs,cmap,args.step)
        row['geo_paths']=len(geo[c]['s']);row['reference_paths']=order[c]['reference']
        row['order_source']='dataset' if order[c]['applied'] else 'guided' if order[c]['guided'] else 'heuristic'
        row['order_warning_count']=len(order[c]['warnings']);row['order_warnings']=' | '.join(order[c]['warnings'])
        rows.append(row)
        if c in selected:
            a,b,t,pa,pb,pn,grid=state
            panels=[]
            for label,paths,mask,prefix in [('RASTER',a,pa,'raster'),('GEOMETRY ROUND',b,pb,'geo_round'),('GEOMETRY + STATIC NIBS',b,pn,'geo_nib')]:
                metric={'iou':row[prefix+'_iou'],'excess_ratio':row[prefix+'_excess'],'missing_ratio':row[prefix+'_missing']}
                img=preview(c,paths,t,mask,grid,metric,font_path);draw=ImageDraw.Draw(img)
                draw.rectangle((0,326,1120,364),fill='white')
                draw.text((8,335),label+' / same TTF and grid; input paths unchanged; no clipping.',fill='black')
                if prefix=='geo_nib':
                    draw.rectangle((560,46,840,64),fill='white');draw.text((568,46),'Round sweep + static ellipses',fill='black')
                panels.append(img)
            image=Image.new('RGB',(1120,1092),'white')
            for k,img in enumerate(panels):image.paste(img,(0,k*364))
            image.save(out/'previews'/f'U{ord(c):04X}.png')
        if (j+1)%50==0:print(f'{j+1}/{len(raster)} re-evaluated',flush=True)
    write_csv(out/'recomputed.csv',rows)
    supplied=list(csv.DictReader(io.StringIO((out/'supplied/compare_650.csv').read_text(encoding='utf-8-sig'))))
    aggregate={}
    for prefix in ['raster','geo_round','geo_nib']:
        aggregate[prefix]={k:{'mean':float(np.mean([r[prefix+'_'+k] for r in rows])),
                              'median':float(np.median([r[prefix+'_'+k] for r in rows])),
                              'min':float(min(r[prefix+'_'+k] for r in rows))} for k in ['iou','excess','missing']}
    cats=Counter()
    for g in sor['glyphs']:
        if not g['applied']:
            cats['guided' if g['guided'] else 'heuristic']+=1;continue
        w=' '.join(g['warnings']);left='leftover' in w;retr='retraced' in w
        label='leftover+retraced' if left and retr else 'leftover' if left else 'retraced' if retr else 'regrouped-other' if g['regrouped'] else 'no-warning' if not w else 'other-warning'
        cats['dataset:'+label]+=1
    fine=[]
    for c in sorted(selected):
        r,_=evaluate(c,raster[c],geo[c],gs,cmap,args.step/2)
        coarse=next(x for x in rows if x['char']==c)
        fine.append({'char':c,'coarse_step_fu':args.step,'fine_step_fu':args.step/2,
                     **{prefix+'_iou_delta':r[prefix+'_iou']-coarse[prefix+'_iou'] for prefix in ['raster','geo_round','geo_nib']}})
    write_csv(out/'resolution_check.csv',fine)
    summary={'created_utc':datetime.now(timezone.utc).isoformat(),'source_zip':str(args.zip),
             'source_zip_sha256':sha(args.zip),'font_sha256':sha(font_path),'raster_sha256':sha(ROOT/'data/chosun_gs/glyphData.json'),
             'supplied_sha256':{n:sha(out/'supplied'/n) for n in MEMBERS},
             'evaluation_code_sha256':{'review_check.py':sha(Path(__file__)),
                                       'geometry.py':sha(ROOT/'src/hangeul_audit/geometry.py'),
                                       'report.py':sha(ROOT/'src/hangeul_audit/report.py')},
             'provenance_limit':'Geometry generation TTF/hash, command and complete settings absent; current TTF used for this independent evaluation',
             'settings':{'step_fu':args.step,'fine_step_fu':args.step/2,'target_fill':'nonzero','curve_tolerance_px':0.05,
                         'coverage':'exact continuous linear center/radius sweep, binary grid-center evaluation',
                         'nibs':'static rotated ellipse union only; not calibrated physical brush model','clip':False},
             'characters':len(rows),'aggregate':aggregate,
             'geometry_audit':audit(geo),'raster_audit':audit(raster),'order_categories':dict(cats),
             'count_matches_actual':sum(len(geo[c]['s'])==order[c]['reference'] for c in geo),
             'order_report_paths_match_json':all(order[c]['extracted']==len(geo[c]['s']) for c in geo),
             'geometry_round_better_count':sum(r['round_iou_gain']>0 for r in rows),
             'geometry_round_worse':[{k:r[k] for k in ['char','raster_iou','geo_round_iou','round_iou_gain']} for r in rows if r['round_iou_gain']<0],
             'outside_supplied_frame':[r['char'] for r in rows if r['outside_supplied_fixed_frame']],
             'eu_medial':{prefix:float(np.mean([r[prefix+'_iou'] for r in rows if r['medial_jamo_index']==18])) for prefix in ['raster','geo_round','geo_nib']},
             'supplied_csv_aggregate':{k:float(np.mean([float(r[k]) for r in supplied])) for k in ['raster_iou','geo_round_iou','geo_nib_iou']},
             'resolution_max_abs_iou_delta':{prefix:max(abs(r[prefix+'_iou_delta']) for r in fine) for prefix in ['raster','geo_round','geo_nib']},
             'normal_quad_counterexample':{'a_xyr':[0,0,10],'b_xyr':[100,0,60],'q':[40,33],
                                            'exact_sweep_inside':bool(segment_contains(40,33,np.array([0,0,10]),np.array([100,0,60]))),
                                            'normal_quad_plus_end_disks_inside':False}}
    dump(out/'summary.json',summary)
    print(json.dumps(summary['aggregate'],ensure_ascii=False),flush=True)
    print('Round worse:',summary['geometry_round_worse'],flush=True)


if __name__=='__main__':main()
