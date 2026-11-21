import sys,random,collections,datetime as dt
sys.path.insert(0,'.')
from paipan import paipan
from demand import natal_demand
E='木火土金水'; rng=random.Random(20261115); c=collections.Counter(); N=1000
def T(t,m): return natal_demand(paipan(t.year,t.month,t.day,t.hour,m,40.71,-74.01,'America/New_York',None)['八字'])['喜忌档']
for _ in range(N):
    t=dt.datetime(rng.randint(1966,2001),rng.randint(1,12),rng.randint(1,28),rng.randint(0,23),rng.randint(0,59))
    for name,ms in (('含:59',(0,15,30,45,59)),('不含:59',(0,15,30,45)),('仅:00与:30',(0,30))):
        Ts=[T(t,m) for m in ms]; n=len(Ts)
        safe=[e for e in E if all(x[e] not in('仇','忌') for x in Ts) and sum(x[e] in('用','喜') for x in Ts)*2>n]
        c[name]+= not safe
print({k:f'{v/N*100:.1f}%' for k,v in c.items()})
