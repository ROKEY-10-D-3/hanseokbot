import json,math,sys
reb=json.load(open(sys.argv[1],encoding='utf-8'))
L=lambda p: sum(math.dist(p[i][:2],p[i+1][:2]) for i in range(len(p)-1))
for ch,g in reb.items():
    if not (len(ch)==1 and 0<=ord(ch)-0xAC00<11172): continue
    t=0.0; new=[]
    for s in g['s']:
        a=round(L(s['p'])/3000,3); new.append({'p':[[round(v,2) for v in q[:3]] for q in s['p']],'d':round(t,3),'a':a}); t+=a+0.15
    g['s']=new; g['t']=round(t-0.15,3)
json.dump(reb,open(sys.argv[2],'w',encoding='utf-8'),ensure_ascii=False)
