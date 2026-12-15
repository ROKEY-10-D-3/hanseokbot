"""v15 획순 + v3 형상 맞춤 = 후보 smooth_v16 (2026-12-15).

획 개수·순서·방향은 채택안 smooth_v15 그대로 두고, 획의 위치와 폭만 폰트 먹에 맞춘다.
1) route: v15 획을 순서대로 따라가며 가까운 v3 중심선(내접원 중심, disk_shape.py)으로 옮긴다. 폭 = 그 자리 내접원 지름.
2) opt: 점을 조금씩 움직여 폰트와 어긋난 넓이를 줄인다. 흔들림·급한 폭 변화·끝 꺾임에는 벌점.
3) 좌·죄·페: 맞추기 전에 같은 자모가 바른 글자(조·폐)의 획 모양을 옮겨 시작한다(HAND).
   협·입·봇·홉·십·됩은 획 경계·머리 겹침을 바로잡고(COPY),
   급·압·쁜은 ㅂ 왼 세로의 머리를 가운데 가로획에서 세로획으로 돌려준 뒤 맞춘다(HEAD).
4) 쁘·홀: 맞춘 뒤 점 하나씩 되돌림(TOUCH). 검사기 X1·R7에 걸린 것.
5) 획 경계를 바로잡고(scripts/fix_stroke_joins.py, fixes.json) 바뀐 글자만 다시 맞춘다.
한글이 아닌 항목(숫자·문장부호 등)은 v15 그대로. Tegaki nib 정보 'n'은 점 번호가 바뀌어 뺀다.

usage: cd glyph_data && python3 scripts/fit_shape_v3.py outputs/smooth_v16     (opencv-contrib-python 필요)
"""
import os
for _k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS'):
    os.environ.setdefault(_k, '1')
import copy, json, sys
from multiprocessing import Pool
from pathlib import Path
import numpy as np
from PIL import ImageFont
from fontTools.ttLib import TTFont
from scipy.ndimage import gaussian_filter1d, map_coordinates

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from gungseo_strokes.disk_shape import disk_fields  # noqa: E402
from hangeul_audit.geometry import glyph_bounds, make_grid, segment_contains, sweep_mask, target_mask  # noqa: E402
from fix_stroke_joins import repair  # noqa: E402

SRC = ROOT / 'outputs/smooth_v15'
FONT = str(ROOT / 'data/chosun_gs/chosun.ttf')
tt = TTFont(FONT); gs, cm = tt.getGlyphSet(), tt.getBestCmap(); font = ImageFont.truetype(FONT, 600)
D = json.loads((SRC / 'glyphData_best_hangul.json').read_text(encoding='utf-8'))
ALPHA, BETA, OFFPEN, RAD = .02, 1., 25., 45.   # route: 중심선까지 거리, 이동 거리, 중심선 밖 벌점, 찾는 반경(fu)
KW, KE, LS = 3., 3., .12                         # opt: 흔들림, 끝 꺾임, 매끄러움. KW 1·KE .6이면 IoU 0.9880이지만 획이 더 흔들림
COPY = (('협', 5, '십', 2), ('협', 7, '십', 4), ('입', 1, '십', 2), ('입', 3, '십', 4),   # ㅣ/ㅕ 기둥과 받침 ㅂ 오른 세로의 경계
        ('봇', 6, '못', 5), ('봇', 7, '못', 6), ('홉', 3, '홀', 3))                     # ㅅ 머리, ㅗ 세로 — (글자, 획, 출처, 획) 0부터
HEAD = (('급', 2, 4), ('압', 3, 5), ('쁜', 0, 2))   # (글자, 세로획, 가로획) 0부터
HAND = {'좌': 1.5, '죄': 1.5, '페': .5}          # 글자: 매끄러움 값


def dense(p,step=8):
    d=np.r_[0,np.cumsum(np.hypot(*np.diff(p[:,:2],axis=0).T))]
    t=np.unique(np.r_[d,np.arange(0,d[-1],step)]) 
    return np.column_stack([np.interp(t,d,p[:,k]) for k in range(3)]),t
def simplify(q,tol=1.0):
    keep=np.zeros(len(q),bool); keep[[0,-1]]=True; st=[(0,len(q)-1)]
    while st:
        a,b=st.pop()
        if b-a<2: continue
        v=q[b,:2]-q[a,:2]; L=v@v
        t=np.clip(((q[a+1:b,:2]-q[a,:2])@v)/(L+1e-9),0,1)
        e=np.hypot(*(q[a+1:b,:2]-q[a,:2]-t[:,None]*v).T); e=np.maximum(e,abs(q[a+1:b,2]-q[a,2]-t*(q[b,2]-q[a,2]))/2)
        i=e.argmax()
        if e[i]>tol: keep[a+1+i]=True; st+=[(a,a+1+i),(a+1+i,b)]
    return q[keep]
def despike(p,maxarc=130,ratio=.45):
    q,_=dense(p,6)
    while True:
        t=np.r_[0,np.cumsum(np.hypot(*np.diff(q[:,:2],axis=0).T))]; best=None
        for i in range(len(q)):
            for j in range(i+2,len(q)):
                arc=t[j]-t[i]
                if arc>maxarc: break
                if arc<14: continue
                ch=np.hypot(*(q[j,:2]-q[i,:2]))
                if ch<ratio*arc and (best is None or arc-ch>best[0]): best=(arc-ch,i,j)
        if best is None: return q
        _,i,j=best; n=len(q); q=np.vstack([q[:i+1],q[j:]]) if j<n-1 or i>0 else q
        if len(q)==n: return q
def route(c):
    ink,dist,axis,_=disk_fields(font,c); x0,y0=font.getbbox(c,anchor='ls')[:2]; k=1000/font.size
    yy,xx=np.where(axis); A=np.column_stack((xx+x0-7.5,yy+y0-7.5))*k
    def width(q): return 2*np.maximum(map_coordinates(dist,[q[:,1]/k-y0+7.5,q[:,0]/k-x0+7.5],order=1)-.5,.5)*k
    out=[]
    for s in D[c]['s']:
        p=np.array(s['p'],float); q=dense(despike(p),6)[0]
        prev=None; back=[]; C=[]
        for i,g in enumerate(q):
            d=np.hypot(*(A-g[:2]).T); m=(d<max(.5*g[2],RAD))&(0<i<len(q)-1)
            cand=np.vstack([A[m],g[:2]]); em=ALPHA*np.r_[np.minimum(d[m],35)**2,0]; em[-1]+=OFFPEN
            if prev is None: cost=em; back.append(None)
            else:
                T=np.hypot(*(cand[:,None]-C[-1][None]).transpose(2,0,1))
                T=prev[None]+BETA*T+.08*T**2; j=T.argmin(1); cost=em+T[np.arange(len(cand)),j]; back.append(j)
            C.append(cand); prev=cost
        j=prev.argmin(); r=[]
        for i in range(len(q)-1,-1,-1):
            r.append(C[i][j]); j=back[i][j] if i else j
        r=np.array(r[::-1]); r=r[np.r_[True,np.hypot(*np.diff(r,axis=0).T)>1e-6]]
        if len(r)<3: out.append(p); continue
        r=dense(np.column_stack([r,np.zeros(len(r))]),4)[0][:,:2]
        t=np.r_[0,np.cumsum(np.hypot(*np.diff(r,axis=0).T))]; u=np.linspace(0,t[-1],max(3,int(t[-1]/4)+1))
        r=np.column_stack([np.interp(u,t,r[:,0]),np.interp(u,t,r[:,1])])
        closed=np.hypot(*(r[0]-r[-1]))<15 and t[-1]>200
        e0,e1=r[0].copy(),r[-1].copy()
        r=gaussian_filter1d(r,2.5,axis=0,mode='wrap' if closed else 'nearest')
        if not closed: r[0],r[-1]=e0,e1
        w=gaussian_filter1d(width(r),2,mode='wrap' if closed else 'nearest')
        out.append(simplify(np.column_stack([r,w])))
    P=[np.array(s['p'],float) for s in D[c]['s']]
    grid=make_grid(glyph_bounds(gs,cm[ord(c)]),P+out,2); T=target_mask(gs,cm[ord(c)],grid)
    def sc(ps):
        m=np.zeros_like(T)
        for p in ps: m|=sweep_mask(p,grid)
        return [(m&T).sum()/(m|T).sum(),(m&~T).sum()/T.sum(),(T&~m).sum()/T.sum()]
    g=copy.deepcopy(D[c])
    for s,q in zip(g['s'],out): s['p']=np.round(q,1).tolist()
    return c,g,sc(P),sc(out),sum(map(len,P)),sum(map(len,out))


def seg(a,b,grid):
    lo=np.minimum(a[:2]-a[2]/2,b[:2]-b[2]/2); hi=np.maximum(a[:2]+a[2]/2,b[:2]+b[2]/2)
    x0=max(0,int((lo[0]-grid.x0)/grid.step)-1); y0=max(0,int((lo[1]-grid.y0)/grid.step)-1)
    x1=min(grid.width,int((hi[0]-grid.x0)/grid.step)+2); y1=min(grid.height,int((hi[1]-grid.y0)/grid.step)+2)
    x=grid.x0+(np.arange(x0,x1)+.5)*grid.step; y=grid.y0+(np.arange(y0,y1)+.5)*grid.step
    return (slice(y0,y1),slice(x0,x1)),segment_contains(x[None],y[:,None],(a[0],a[1],a[2]/2),(b[0],b[1],b[2]/2))
def rs(p,step):
    d=np.r_[0,np.cumsum(np.hypot(*np.diff(p[:,:2],axis=0).T))]; n=max(3,int(round(d[-1]/step))+1); t=np.linspace(0,d[-1],n)
    return np.column_stack([np.interp(t,d,p[:,k]) for k in range(p.shape[1])])
def turns(q):
    v=np.diff(q[:,:2],axis=0); a=np.arctan2(v[:,1],v[:,0]); d=np.diff(a); return np.degrees((d+np.pi)%(2*np.pi)-np.pi)
def wiggle(p):
    '''S-shaped turning within ~60fu plus turning close to the ends (deg).'''
    p=np.asarray(p,float); q=rs(p,15); t=turns(q); n=len(t); w=0
    for i in range(n):
        o=[abs(t[j]) for j in range(i+1,min(n,i+4)) if t[i]*t[j]<0]
        if o: w+=min(abs(t[i]),max(o))
    e=sum(max(0,abs(x)-12) for x in np.r_[t[:2],t[-2:]]) if n>=6 else 0
    return w+e
def soft(p):
    q=rs(despike(p),5); k=np.hypot(*(q[0,:2]-q[-1,:2]))<15; a,b=q[0].copy(),q[-1].copy()
    r=gaussian_filter1d(q,2.5,axis=0,mode='nearest'); r[0],r[-1]=a,b; return q if k else r
def opt(c,iters=14,ls=LS,lw=.02,ex=1.5):
    _,g,sa,_,n0,_=route(c); P=[np.array(s['p'],float) for s in D[c]['s']]; Q=[]
    src=[]
    for s,p0 in zip(g['s'],P):
        p=np.array(s['p'],float); v=soft(p0); use=wiggle(v)<wiggle(p)-5; p=v if use else p; src.append('v15' if use else 'v3'); L=np.hypot(*np.diff(p[:,:2],axis=0).T).sum(); n=max(3,int(round(L/22))+1)
        d=np.r_[0,np.cumsum(np.hypot(*np.diff(p[:,:2],axis=0).T))]; t=np.linspace(0,L,n)
        Q.append(np.column_stack([np.interp(t,d,p[:,k]) for k in range(3)]))
    Q0=[q.copy() for q in Q]
    grid=make_grid(glyph_bounds(gs,cm[ord(c)]),P+Q,2,margin=40); T=target_mask(gs,cm[ord(c)],grid)
    cnt=np.zeros(T.shape,int); M=[[seg(q[i],q[i+1],grid) for i in range(len(q)-1)] for q in Q]
    for m in M:
        for sl,k in m: cnt[sl]+=k
    W=np.where(T,-1.,ex)
    def smooth(q,q0,i):
        e=0; a,b=max(1,i-1),min(len(q)-2,i+1)
        for j in range(a,b+1):
            z=(q-q0)[j-1]-2*(q-q0)[j]+(q-q0)[j+1]; e+=ls*(z[0]**2+z[1]**2)
            w=q[j-1,2]-2*q[j,2]+q[j+1,2]; e+=lw*w*w
        if not np.hypot(*(q[0,:2]-q[-1,:2]))<25:
            lo,hi=max(0,i-4),min(len(q),i+5); t=turns(q[lo:hi])
            for u in range(len(t)-1):
                for z in (1,2):
                    if u+z<len(t) and t[u]*t[u+z]<0: e+=KW*max(0,min(abs(t[u]),abs(t[u+z]))-3)**1.5
            if len(q)>=6:
                for j in range(len(t)):
                    v=lo+j+1
                    if v<=2 or v>=len(q)-3: e+=KE*max(0,abs(t[j])-10)**1.5
        for j in (i-1,i):
            if 0<=j<len(q)-1:
                L=np.hypot(*(q[j+1,:2]-q[j,:2])); e+=40*max(0,abs(q[j+1,2]-q[j,2])-.9*L)**2+10*max(0,10-L)**2
        return e
    for it in range(iters):
        h=[8,8,6,6,4,4,4,2,2,2,2,1,1,1][it]; ch=0
        for q,q0,m in zip(Q,Q0,M):
            for i in range(len(q)):
                js=[j for j in (i-1,i) if 0<=j<len(q)-1]
                for j in js: sl,k=m[j]; cnt[sl]-=k
                def cost(v):
                    old=q[i].copy(); q[i]=v; ms=[seg(q[j],q[j+1],grid) for j in js]; e=smooth(q,q0,i)
                    if len(ms)==2 :
                        (s1,k1),(s2,k2)=ms; e+=W[s1][k1&(cnt[s1]==0)].sum()
                        y0,x0=s1[0].start,s1[1].start; k2b=k2&(cnt[s2]==0)
                        yy,xx=np.nonzero(k2b); ya,xa=yy+s2[0].start-y0,xx+s2[1].start-x0
                        ins=(ya>=0)&(xa>=0)&(ya<k1.shape[0])&(xa<k1.shape[1]); dup=np.zeros(len(yy),bool); dup[ins]=k1[ya[ins],xa[ins]]
                        e+=W[s2][yy[~dup],xx[~dup]].sum()
                    else: s1,k1=ms[0]; e+=W[s1][k1&(cnt[s1]==0)].sum()
                    q[i]=old; return e,ms
                tg=q[min(i+1,len(q)-1),:2]-q[max(i-1,0),:2]; tg=tg/(np.hypot(*tg)+1e-9); nr=np.array([-tg[1],tg[0]])
                best,bm=cost(q[i].copy()); bv=q[i].copy(); base=q[i].copy()
                mv=[(0,0,h),(0,0,-h),(0,h,0),(0,-h,0),(0,h/2,h),(0,-h/2,h)]+([(h,0,0),(-h,0,0)])
                for a,b,w in mv:
                    v=base.copy(); v[:2]+=a*tg+b*nr; v[2]+=w
                    if v[2]<4: continue
                    e,ms=cost(v)
                    if e<best-1e-6: best,bm,bv=e,ms,v
                ch+=not np.array_equal(bv,base); q[i]=bv
                for j,mm in zip(js,bm): m[j]=mm; cnt[mm[0]]+=mm[1]
    def sc(ps):
        m=np.zeros_like(T)
        for p in ps: m|=sweep_mask(p,grid)
        return [(m&T).sum()/(m|T).sum(),(m&~T).sum()/T.sum(),(T&~m).sum()/T.sum()]
    g2=copy.deepcopy(D[c])
    for s,q in zip(g2['s'],Q): s['p']=np.round(q,1).tolist()
    return c,g2,sc(P),sc(Q),n0,sum(map(len,Q))


# ---- 개별 처리 ----
def aff(src, dst):
    X = np.column_stack([src, np.ones(len(src))]); return np.linalg.lstsq(X, np.array(dst, float), rcond=None)[0]


def put(p, M, ws):
    q = p.copy(); q[:, :2] = np.column_stack([p[:, :2], np.ones(len(p))]) @ M; q[:, 2] *= ws; return np.round(q, 1).tolist()


def seed_hand():
    """좌·죄의 ㅈ 다리는 조에서, 페의 ㅍ 셋째 획은 폐에서 모양을 옮겨 온다(v15는 먹 밖을 지남)."""
    A = lambda c, k: np.array(ORIG[c]['s'][k]['p'], float)  # noqa: E731
    ORIG = copy.deepcopy(D)
    for c in '죄좌':
        z2, z3, t2, t3 = A('조', 1), A('조', 2), A(c, 1), A(c, 2)
        M = aff([z2[0, :2], z2[-1, :2], z3[-1, :2]], [t3[0, :2], t2[-1, :2], t3[-1, :2]]); ws = np.sqrt(abs(np.linalg.det(M[:2])))
        D[c]['s'][1]['p'] = put(z2, M, ws); D[c]['s'][2]['p'] = put(z3, M, ws)
    # 협·입·봇·홉: 같은 자리·모양을 바르게 쓴 글자의 획을 그대로 가져온다
    for c, k, src, m in COPY:
        D[c]['s'][k]['p'] = copy.deepcopy(ORIG[src]['s'][m]['p'])
    q = D['십']['s'][1]['p']; D['십']['s'][1]['p'] = q[next(i for i, p in enumerate(q) if p[1] > -535):]   # 파임이 삐침과 겹치던 앞부분을 뺀다
    D['됩']['s'][3]['p'].pop()                                                       # ㅗ 가로 끝이 ㅣ를 따라 내려가던 점
    # 급·압·쁜: ㅂ 왼 세로의 머리가 가운데 가로획에 붙어 있던 것을 세로로 돌려준다. 가로는 세로 위 이음점에서 시작
    for c, i, j in HEAD:
        a, b = dense(A(c, i), 4)[0], dense(A(c, j), 4)[0]
        top = int(np.hypot(*(b[:, :2] - a[0, :2]).T).argmin())                       # 머리 끝 = 세로 시작점에 가장 가까운 곳
        pillar = np.vstack([b[:top], a])
        near = np.hypot(*(b[:, None, :2] - pillar[None, :, :2]).transpose(2, 0, 1))
        cut = max(top, int(np.where(near.min(1) < 12)[0].max()))                       # 가로가 세로를 떠나는 곳
        D[c]['s'][i]['p'] = np.round(pillar, 1).tolist()
        D[c]['s'][j]['p'] = np.round(np.vstack([pillar[near[cut].argmin()], b[cut + 1:]]), 1).tolist()
    ends = lambda c: np.vstack([A(c, k)[[0, -1], :2] for k in (1, 3)])  # noqa: E731
    D['페']['s'][2]['p'] = put(A('폐', 2), aff(ends('폐'), ends('페')), 1.)


def touch(G):
    # 쁘 3획(왼 ㅂ 가운데 가로) 시작점: 기울기 21.5° → 19.4° (v15 15.5°). X1 '↗ 거꾸로' 문턱이 약 20.5°
    G['쁘']['s'][2]['p'][0][1] = -465.2
    # 홀 4획(ㅗ 세로): v15 획 그대로. ㅇ 끝과 이어지는 각이 작아져 R7에 걸렸음
    G['홀']['s'][3]['p'] = [list(p) for p in D['홀']['s'][3]['p']]


def work(c):
    return c, opt(c, ls=HAND.get(c, LS))[1]


def main():
    out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
    if (out / 'glyphData_best.json').exists():
        sys.exit(f'{out} 이미 있음 — 덮어쓰지 않음')
    seed_hand()
    with Pool() as po:
        G = dict(po.imap_unordered(work, list(D), 2))
    touch(G)
    # 2단계: 획 경계를 바로잡고(fix_stroke_joins.py) 바뀐 글자만 다시 맞춘다
    ref = {c: [s['p'] for s in G[c]['s']] for c in G}; fixed = {}
    for c in G:
        P, log = repair(c, ref[c], ref)
        if log:
            fixed[c] = log; D[c] = copy.deepcopy(G[c])
            for s, p in zip(D[c]['s'], P):
                s['p'] = np.round(p[::2] if len(p) > 5 else p, 1).tolist()
    with Pool() as po:
        G.update(po.imap_unordered(work, list(fixed), 1))
    (out / 'fixes.json').write_text(json.dumps(fixed, ensure_ascii=False, indent=0), encoding='utf-8')
    full = json.loads((SRC / 'glyphData_best.json').read_text(encoding='utf-8'))
    for c, g in G.items():
        for s in g['s']:
            s.pop('n', None)
        full[c] = g
    dump = lambda f, d: (out / f).write_text(json.dumps(d, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')  # noqa: E731
    dump('glyphData_best.json', full); dump('glyphData_best_hangul.json', {c: G[c] for c in D})
    print('한글', len(G), '전체', len(full))


if __name__ == '__main__':
    main()
