"""Experiment (2026-12-12, not adopted): compare every glyph's writing order/direction with the hangul-writer
standard strokes (data/references/hangul-writer-650.strokes.json, print-form order).
Both glyphs normalised to their bounding box, the standard strokes moved onto ours by affine ICP, every
resampled point of ours labelled with the nearest standard stroke (dropped if ambiguous < 0.03 or far > 0.15).
O = going back to an earlier standard stroke after a later one (run >= 5 points = 50 fu), D = a run going
backwards along its standard stroke. Run from glyph_data/:
  python3 outputs/stroke_order_v2/tools/order_vs_hangul_writer.py GLYPHDATA.json [chars]
Result: 137 hand-checked glyphs -> 107 flagged (shape mismatch print vs 궁서체), so not used as a rule.
"""
import json, sys, numpy as np
sys.path.insert(0,'src')
from gungseo_strokes.checker import resample
STD=json.load(open('data/references/hangul-writer-650.strokes.json'))['glyphs']

def norm(strokes):
    a=np.concatenate([np.asarray(s,float)[:,:2] for s in strokes]); lo=a.min(0); sz=np.maximum(a.max(0)-lo,1)
    return [ (np.asarray(s,float)[:,:2]-lo)/sz for s in strokes ]

def align(std, ours, it=15):
    """affine ICP: move std strokes onto our strokes (both normalised)"""
    P=np.concatenate([resample(o*1000,10)/1000 for o in ours]); A=np.eye(3)
    Q0=[np.asarray(s) for s in std]
    for _ in range(it):
        Q=np.concatenate([s@A[:2,:2].T+A[:2,2] for s in Q0])
        Qr=np.concatenate([resample(s*1000,10)/1000 for s in [x@A[:2,:2].T+A[:2,2] for x in Q0]])
        # symmetric correspondences
        d1=np.linalg.norm(Qr[:,None]-P[None],axis=2); j=d1.argmin(1); i2=d1.argmin(0)
        src=np.r_[Qr, Qr[i2]]; dst=np.r_[P[j], P]
        # solve dst = M src + t (in current frame) then compose
        X=np.c_[src, np.ones(len(src))]; sol,*_=np.linalg.lstsq(X,dst,rcond=None)
        M=np.eye(3); M[:2,:2]=sol[:2].T; M[:2,2]=sol[2]
        A=M@A
    return [s@A[:2,:2].T+A[:2,2] for s in Q0]

def labels(ours, std, step=0.01, amb=0.03, far=0.15):
    """for each of our strokes: list of (std stroke, t) per resampled point; None if ambiguous/far"""
    S=[]
    for s in std:
        q=resample(s*1000, 10)/1000; L=np.r_[0,np.cumsum(np.linalg.norm(np.diff(q,axis=0),axis=1))]
        S.append((q, L/max(L[-1],1e-9)))
    out=[]
    for p in ours:
        q=resample(p*1000,10)/1000; lab=[]
        for pt in q:
            ds=[(np.linalg.norm(sq-pt,axis=1)) for sq,_ in S]
            best=sorted(((d.min(),i,int(d.argmin())) for i,d in enumerate(ds)))
            d0,i0,j0=best[0]
            if d0>far or (len(best)>1 and best[1][0]-d0<amb): lab.append(None)
            else: lab.append((i0, S[i0][1][j0]))
        out.append(lab)
    return out

def violations(c, g, min_run=5):
    ours=[s['p'] for s in g['s']]; std=STD.get(c)
    if not std: return None
    allp=norm([*ours]); stdn=align(norm(std), allp)
    labs=labels(allp, stdn)
    seq=[]  # (our stroke, std idx, t) runs
    for k,lab in enumerate(labs):
        for l in lab:
            if l: seq.append((k,)+l)
    # compress into runs of same std idx
    runs=[]
    for k,i,t in seq:
        if runs and runs[-1][0]==k and runs[-1][1]==i: runs[-1][2].append(t)
        else: runs.append([k,i,[t]])
    runs=[r for r in runs if len(r[2])>=min_run]
    errs=[]
    for k,i,ts in runs:
        if np.polyfit(np.arange(len(ts)),ts,1)[0]*len(ts) < -0.25: errs.append(f'D {k+1}획이 표준 {i+1}획을 거꾸로'); break
    mx=-1; mk=None
    for k,i,ts in runs:
        if i<mx: errs.append(f'O {k+1}획이 표준 {i+1}획으로 되돌아감(표준 {mx+1}획 뒤)'); break
        if i>mx: mx=i
    return errs
if __name__=='__main__':
    f=sys.argv[1]; chars=sys.argv[2] if len(sys.argv)>2 else None
    d=json.load(open(f)); n=0; bad={}
    for c,g in d.items():
        if not('가'<=c<='힣') or (chars and c not in chars): continue
        v=violations(c,g)
        if v is None: continue
        n+=1
        if v: bad[c]=v
    print(f, '검사',n,'위반',len(bad))
    if chars:
        for c in chars: print(c, bad.get(c,'OK'))
