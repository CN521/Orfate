import sys,random,collections,time,json
sys.path.insert(0,'.')
from api import reading, evaluate_en
from match import recommend3, evaluate, evaluate_batch
from judge import Chart
from composition import chart_composition
E=['wood','fire','earth','metal','water']; CN=dict(zip(E,'木火土金水')); rng=random.Random(78)
def rcomp():
    k=rng.choice([1,2,3,4,5]); es=rng.sample(E,k); w=[rng.random() for _ in es]; s=sum(w)
    v={e:(round(100*w[es.index(e)]/s,2) if e in es else 0.0) for e in E}; d=round(100-sum(v.values()),2); v[es[0]]=round(v[es[0]]+d,2); return v
st=collections.Counter(); tmax=0
for i in range(300):
    b=dict(year=rng.randint(1966,2001),month=rng.randint(1,12),day=rng.randint(1,28),hour=rng.randint(0,23),minute=rng.randint(0,59),
           latitude=40.71,longitude=-74.01,timezone='America/New_York',gender=rng.choice(['male','female',None]),time_precision=rng.choice(['exact','hour','approx']))
    if b['time_precision']=='hour': b['minute']=None
    P={f'SKU-{j:03d}':rcomp() for j in range(rng.randint(5,40))}
    r1=reading(b,'2026-11-15T00:00:00Z',P); r2=reading(b,'2026-11-15T00:00:00Z',dict(reversed(list(P.items()))))
    st['可复现(产品顺序打乱后结果一致)']+= json.dumps(r1,sort_keys=True)==json.dumps(r2,sort_keys=True)
    if r1['no_recommendation']: st['无推荐']+=1; continue
    for k in ('recommend_natal','recommend_current'):
        g=r1.get(k)
        if not g: continue
        st['列表']+=1
        R=[x['sku'] for x in g['ranked']]; Z=[x['sku'] for x in g['zero_fit']]; X=[x['sku'] for x in g['excluded']]
        st['三组不重不漏']+= sorted(R+Z+X)==sorted(P) and len(set(R+Z+X))==len(P)
        st['符合度0且超标只在excluded']+= all(not(x['fit']==0 and x['ji_load']>20) for x in g['ranked'])
        st['ranked全部fit>0']+= all(x['fit']>0 for x in g['ranked']); st['zero_fit全部fit=0']+=all(evaluate_en(r1['judgement']['tiers_exclusion'],(r1['natal_demand'] if k=='recommend_natal' else r1['current_demand']['composition']),P[s])['fit']==0 for s in Z)
        dem=r1['natal_demand'] if k=='recommend_natal' else r1['current_demand']['composition']
        ok=True
        for x in g['ranked']+g['excluded']:
            e=evaluate_en(r1['judgement']['tiers_exclusion'],dem,P[x['sku']])
            ok&= abs(e['fit']-x['fit'])<1e-9 and abs(e['ji_load']-x['ji_load'])<1e-9 and e['excluded']==(x in g['excluded'])
        st['evaluate与recommend逐项一致']+=ok
print({k:v for k,v in st.items()})
# V9 命盘构成
from paipan import paipan
cs=collections.Counter(); bad=0
for i in range(3000):
    pp=paipan(rng.randint(1966,2001),rng.randint(1,12),rng.randint(1,28),rng.randint(0,23),rng.randint(0,59),40.71,-74.0,'America/New_York')
    c=chart_composition(pp['八字']); bad+= abs(sum(c.values())-100)>1e-9
    cs[max(c,key=c.get)]+=1
print('V9 合计≠100：',bad,'最多行分布',dict(cs))
# V10 性能
def T(b,n=20):
    t=time.perf_counter()
    for _ in range(n): reading(b,'2026-11-15T00:00:00Z',{f'S{j}':rcomp() for j in range(50)})
    return (time.perf_counter()-t)/n
base=dict(year=1990,month=9,day=6,hour=16,minute=12,latitude=29.56,longitude=106.55,timezone='Asia/Shanghai',gender='female')
print('V10 精确 %.3fs；hour %.3fs；approx×经度三点 %.3fs'%(T(dict(base,time_precision='exact')),T(dict(base,minute=None,time_precision='hour')),T(dict(base,time_precision='approx',longitude_range=[105.28,110.19]),10)))
tiers={'木':'用','火':'喜','土':'闲','金':'仇','水':'忌'}; dem={'木':70,'火':30,'土':0,'金':0,'水':0}
comps=[{CN[k]:v for k,v in rcomp().items()} for _ in range(50000)]
t=time.perf_counter(); evaluate_batch(tiers,dem,comps); dt_=time.perf_counter()-t
print('V10 批量 evaluate：%d 组/秒'%(len(comps)/dt_))
