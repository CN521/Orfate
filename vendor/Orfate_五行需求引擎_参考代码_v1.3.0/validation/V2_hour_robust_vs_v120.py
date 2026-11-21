import json,sys,collections
sys.path.insert(0,'.')
from api import reading
V=json.load(open('validation/vectors_v1.2.0.json'))
st=collections.Counter()
for c in V['cases']:
    if c['birth']['minute'] is not None: continue
    e=c['expected']; g=reading(dict(c['birth'],time_precision='hour'),c['when_utc'],V['products'])
    st['n']+=1; ty=[k for k,v in e['judgement']['tiers'].items() if v=='yong'][0]
    if g['no_recommendation']: st['无推荐']+=1; continue
    gy=[k for k,v in g['natal_demand'].items() if v>=50][0]
    st['用神同']+= gy==ty
    st['与30分喜忌档完全相同']+= g['judgement']['tiers_exclusion']==e['judgement']['tiers']
    st['单一命盘']+= g['candidates']['distinct_charts']==1
    if g['candidates']['distinct_charts']==1 and g['judgement']['tiers_exclusion']!=e['judgement']['tiers']: st['单一命盘却不同(异常)']+=1
    st['多命盘']+= g['candidates']['distinct_charts']>1
    # v1.2 推荐给的第一件，在 v1.3 是否被排除
    if e['recommend_natal']['ranked']:
        top=e['recommend_natal']['ranked'][0]['sku']
        st['v1.2首推在v1.3被排除']+= top in {x['sku'] for x in g['recommend_natal']['excluded']}
print(dict(st))
