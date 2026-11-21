import json,sys
sys.path.insert(0,'.')
from api import reading
V=json.load(open('validation/vectors_v1.2.0.json'))
def sub(e,g,path=''):
    """e 的每个字段在 g 中一致（g 可多出字段）"""
    if isinstance(e,dict):
        if not isinstance(g,dict): return path
        for k in e:
            if k not in g: return path+'/'+k+'(缺)'
            r=sub(e[k],g[k],path+'/'+k)
            if r: return r
        return None
    if isinstance(e,list):
        if not isinstance(g,list) or len(e)!=len(g): return path
        for i,(x,y) in enumerate(zip(e,g)):
            r=sub(x,y,f'{path}[{i}]')
            if r: return r
        return None
    if isinstance(e,(int,float)) and not isinstance(e,bool): return None if isinstance(g,(int,float)) and abs(e-g)<=0.01 else path
    return None if e==g else path
bad=0;tie=0;n=0;zf_ok=0;zf_n=0
for c in V['cases']:
    if c['birth']['minute'] is None: continue
    n+=1; b=dict(c['birth'],time_precision='exact')
    g=reading(b,c['when_utc'],V['products']); e=c['expected']
    for k in [k for k in e if not k.startswith('recommend') and k!='engine_version']:
        r=sub(e[k],g[k],k)
        if r: bad+=1; print('不一致',c['name'],r)
    for k in ('recommend_natal','recommend_current'):
        if e.get(k) is None:
            if g.get(k) is not None: bad+=1; print('应为空',c['name'],k)
            continue
        er=[(x['sku'],x['fit'],x['ji_load']) for x in e[k]['ranked']]; gr=[(x['sku'],x['fit'],x['ji_load']) for x in g[k]['ranked']]
        if er!=gr:
            # 只允许"符合度、用神份额、忌神负荷完全相同"的并列项之间按 SKU 重排
            key=lambda x:(x[1],x[2])
            if sorted(er)==sorted(gr) and [key(x) for x in er]==[key(x) for x in gr]: tie+=1
            else: bad+=1; print('排序不一致',c['name'],k)
        if sorted((x['sku'],x['ji_load']) for x in e[k]['excluded'])!=sorted((x['sku'],x['ji_load']) for x in g[k]['excluded']): bad+=1; print('排除不一致',c['name'],k)
        zf_n+=1
        expect_zero=set(V['products'])-{x['sku'] for x in e[k]['ranked']}-{x['sku'] for x in e[k]['excluded']}
        zf_ok+= expect_zero=={x['sku'] for x in g[k]['zero_fit']}
print(f'V1 精确用例 {n}；原有字段不一致 {bad}；推荐列表仅并列项按SKU重排 {tie}；zero_fit 正确 {zf_ok}/{zf_n}')
