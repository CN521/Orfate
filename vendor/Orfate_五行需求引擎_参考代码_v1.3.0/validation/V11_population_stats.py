import json,sys,collections
D=json.load(open(sys.argv[1] if len(sys.argv)>1 else 'population_v1.3.0.json')); P=D['people']; n=len(P); EL=['wood','fire','earth','metal','water']; ZH=dict(zip(EL,'木火土金水'))
TZ={'yong':'用','xi':'喜','xian':'闲','chou':'仇','ji':'忌'}
US={'New York','Los Angeles','Chicago','Dallas','Houston','Washington','Miami','Philadelphia','Atlanta','Boston','Phoenix','San Francisco','Seattle','Denver','Minneapolis'}
print('参考日期',D['reference_date'],'种子',D['seed'],'人数',n,'美国',round(100*sum(p['city'] in US for p in P)/n,1),'%  南半球',sum(p['birth']['latitude']<0 for p in P),'  未透露性别',sum(p['birth']['gender'] is None for p in P))
tc=collections.Counter((e,t) for p in P for e,t in p['tiers'].items())
print('用神分布',{ZH[e]:tc[(e,'yong')] for e in EL}); print('忌神人数',{ZH[e]:tc[(e,'ji')] for e in EL})
for e in EL: print(' ',ZH[e],{TZ[t]:tc[(e,t)] for t in TZ})
xi=collections.Counter(sum(1 for t in p['tiers'].values() if t=='xi') for p in P); print('喜神个数分布',dict(sorted(xi.items())))
cur=[p for p in P if p['current_demand']]
sh=[p['current_demand'][max(p['tiers'],key=lambda e:(p['tiers'][e]=='yong'))]-p['natal_demand'][max(p['tiers'],key=lambda e:(p['tiers'][e]=='yong'))] for p in cur]
print('当下需求：有',len(cur),'人；用神份额较本命上调',sum(x>0 for x in sh),'下调',sum(x<0 for x in sh),'不变',sum(x==0 for x in sh))
mx=collections.Counter(max(EL,key=lambda e:p['chart_composition'][e]) for p in P); print('命盘构成最多的五行',{ZH[e]:mx[e] for e in EL})
avg={ZH[e]:round(sum(p['chart_composition'][e] for p in P)/n,2) for e in EL}; print('命盘构成均值',avg)
print('命盘构成合计=100',sum(abs(sum(p['chart_composition'].values())-100)<1e-6 for p in P),'/',n)
