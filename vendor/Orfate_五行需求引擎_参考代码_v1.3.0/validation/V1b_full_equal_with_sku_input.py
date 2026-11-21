# V1b：v1.2.0 输入产品按 SKU 排序后，与 v1.3.0 精确模式逐字段比对（含推荐列表；excluded 按集合比对，因 R5 改了其字段与排序；zero_fit 为新增组不比）
# 用法：在 v1.3.0 目录下 python3 validation/V1b_full_equal_with_sku_input.py <v1.2.0 参考代码目录>
import json,sys,importlib,os
V12=sys.argv[1] if len(sys.argv)>1 else '../Orfate_五行需求引擎_参考代码_v1.2.0'; V13=os.path.abspath('.')
V=json.load(open(V12+'/tests/vectors_v1.2.0.json')); P=dict(sorted(V['products'].items()))
def load(path):
    for m in ['api','paipan','demand','dynamic','match','judge','candidates','composition','robust']: sys.modules.pop(m,None)
    sys.path.insert(0,path); a=importlib.import_module('api'); sys.path.pop(0); return a
a12=load(V12); E=[(c,a12.reading(c['birth'],c['when_utc'],P)) for c in V['cases'] if c['birth']['minute'] is not None]
a13=load(V13)
def sub(e,g,p=''):
    if isinstance(e,dict):
        for k in e:
            if k not in g: return p+'/'+k+'(缺)'
            r=sub(e[k],g[k],p+'/'+k)
            if r: return r
        return None
    if isinstance(e,list):
        if len(e)!=len(g): return p
        for i,(x,y) in enumerate(zip(e,g)):
            r=sub(x,y,f'{p}[{i}]')
            if r: return r
        return None
    if isinstance(e,(int,float)) and not isinstance(e,bool): return None if abs(e-g)<=1e-9 else p
    return None if e==g else p
bad=0
for c,e in E:
    e=dict(e); e.pop('engine_version',None)
    g=a13.reading(dict(c['birth'],time_precision='exact'),c['when_utc'],P)
    for b in ('recommend_natal','recommend_current'):
        if g.get(b):
            g[b]={'ranked':g[b]['ranked'],'excluded':sorted([{'sku':x['sku'],'ji_load':x['ji_load']} for x in g[b]['excluded']],key=lambda x:x['sku'])}
            e[b]=dict(e[b],excluded=sorted(e[b]['excluded'],key=lambda x:x['sku']))
    r=sub(e,g)
    if r: bad+=1; print(c['name'],r)
print('精确用例',len(E),'（产品按SKU输入）v1.2.0 全部字段含推荐列表与 v1.3.0 不一致',bad)
