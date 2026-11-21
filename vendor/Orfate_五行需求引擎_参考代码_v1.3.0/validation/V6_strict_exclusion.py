import sys,random,collections,datetime as dt,json
sys.path.insert(0,'.')
from candidates import candidates
from paipan import paipan_utc
from demand import natal_demand
from match import ji_load, T_EXCLUDE
from robust import synth_tiers
E='木火土金水'; rng=random.Random(6); st=collections.Counter(); ex=None
def rcomp():
    k=rng.choice([1,2,3,4,5]); es=rng.sample(E,k); w=[rng.random() for _ in es]; s=sum(w)
    return {e:(100*w[es.index(e)]/s if e in es else 0.0) for e in E}
while st['客户']<400:
    b=dict(year=rng.randint(1966,2001),month=rng.randint(1,12),day=rng.randint(1,28),hour=rng.randint(0,23),minute=rng.randint(0,59),
           latitude=40.71,longitude=-74.01,timezone='America/New_York',time_precision=rng.choice(['hour','approx']))
    if b['time_precision']=='hour': b['minute']=None
    cs,_=candidates(b); T=[natal_demand(paipan_utc(c['utc'],40.71,-74.01)['八字'])['喜忌档'] for c in cs]
    if len({json.dumps(t,sort_keys=True) for t in T})<2: continue
    st['客户']+=1
    A=[{'tiers':t,'w':1,'rep':i==0} for i,t in enumerate(T)]
    _,excl,_,_,_=synth_tiers(A)
    for _ in range(250):
        p=rcomp(); st['组合']+=1
        a=ji_load(excl,p)>T_EXCLUDE; b2=any(ji_load(t,p)>T_EXCLUDE for t in T)
        if a!=b2:
            st['不一致']+=1; st['最严排除而任一候选都不排除']+= a and not b2; st['任一排除而最严不排除']+= b2 and not a
            if ex is None: ex=(excl,[t for t in T],p)
print(dict(st))
if ex:
    excl,T,p=ex; print('例：最严档',excl); print('各候选档：',[{k:v for k,v in t.items() if v in('忌','仇')} for t in {json.dumps(t,sort_keys=True,ensure_ascii=False):t for t in T}.values()]); print('构成',{k:round(v,1) for k,v in p.items()}, '最严负荷',round(ji_load(excl,p),1),'各候选负荷',sorted({round(ji_load(t,p),1) for t in T}))
