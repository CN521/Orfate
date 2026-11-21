import sys,random,collections,datetime as dt
sys.path.insert(0,'.')
from api import reading
N=int(sys.argv[1]) if len(sys.argv)>1 else 1000; rng=random.Random(20261115); st=collections.Counter()
for i in range(N):
    t=dt.datetime(rng.randint(1966,2001),rng.randint(1,12),rng.randint(1,28),rng.randint(0,23),rng.randint(0,59))
    base=dict(year=t.year,month=t.month,day=t.day,latitude=40.71,longitude=-74.01,timezone='America/New_York',gender=None)
    true=reading(dict(base,hour=t.hour,minute=t.minute,time_precision='exact'),'2026-11-15T00:00:00Z')
    tt=true['judgement']['tiers']; ty=[k for k,v in tt.items() if v=='yong'][0]
    s=t+dt.timedelta(minutes=rng.randint(-60,60))
    for mode,b in (('hour',dict(base,hour=t.hour,minute=None)),('approx',dict(base,year=s.year,month=s.month,day=s.day,hour=s.hour,minute=s.minute))):
        g=reading(dict(b,time_precision=mode),'2026-11-15T00:00:00Z'); st[mode+'·n']+=1
        st[mode+'·候选']+=g['candidates']['count']
        if g['no_recommendation']: st[mode+'·无推荐']+=1; continue
        gy=[k for k,v in g['natal_demand'].items() if v>=50][0]
        st[mode+'·用神一致']+= gy==ty
        st[mode+'·严重偏差(稳健用神在真盘为忌/仇)']+= tt[gy] in ('ji','chou')
        st[mode+'·稳健需求含真盘忌/仇']+= any(v>0 and tt[k] in('ji','chou') for k,v in g['natal_demand'].items())
for m in ('hour','approx'):
    n=st[m+'·n']; r=n-st[m+'·无推荐']
    print(f"{m}: n={n} 平均候选 {st[m+'·候选']/n:.1f} | 无推荐 {100*st[m+'·无推荐']/n:.1f}% | 有推荐者中 用神一致 {100*st[m+'·用神一致']/r:.1f}% | 严重偏差 {st[m+'·严重偏差(稳健用神在真盘为忌/仇)']} | 需求含真盘忌仇 {st[m+'·稳健需求含真盘忌/仇']}")
