# 用测试用例检验一个实现：python3 run_tests.py（默认检验本参考实现）
# 移植到其他语言时：用同样的输入调用新实现，把输出与 expected 逐字段比对，数值容差 0.01，字符串须完全一致
import json,sys,os
sys.path.insert(0,os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from api import reading
V=json.load(open(os.path.join(os.path.dirname(__file__),'vectors_v1.3.0.json')))
def same(a,b,path=''):
    if isinstance(a,dict):
        if not isinstance(b,dict) or set(a)!=set(b): return path or '/'
        for k in a:
            r=same(a[k],b[k],path+'/'+k)
            if r: return r
        return None
    if isinstance(a,list):
        if not isinstance(b,list) or len(a)!=len(b): return path
        for i,(x,y) in enumerate(zip(a,b)):
            r=same(x,y,f'{path}[{i}]')
            if r: return r
        return None
    if isinstance(a,(int,float)) and isinstance(b,(int,float)) and not isinstance(a,bool): return None if abs(a-b)<=0.01 else path
    return None if a==b else path
bad=0
for c in V['cases']:
    if c.get('expected_error'):
        try: reading(c['birth'],c['when_utc'],V['products']); bad+=1; print('应拒算却算出结果：',c['name'])
        except ValueError: pass
        continue
    got=reading(c['birth'],c['when_utc'],V['products'],c.get('custom_basis')); r=same(c['expected'],got)
    if r: bad+=1; print('不一致：',c['name'],'字段',r)
print(f"用例 {len(V['cases'])}，不一致 {bad}")
