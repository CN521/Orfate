# -*- coding: utf-8 -*-
"""
Orfate 五行需求引擎 v1.3.0 · 第三环节：本命需求构成（参考实现）

输入：judge.Chart 判断结果（一个用神 + 喜神 + 忌神）
输出：
  喜忌档：五行各属 用 / 喜 / 闲 / 仇 / 忌 之一
  需求构成：五行构成，合计 100，与产品构成同一维度
  忌神：匹配时用于排除

量化规则（参数只有一个：用神基准份额 U）：
  · 用神占 U（默认 70）
  · 喜神平分 100 − U；没有喜神时用神占 100
  · 闲、仇、忌均为 0（闲神不求、仇神不求、忌神排除）
  → 用神份额恒 ≥ 70，向量必然明显偏向用神，不可能出现"均衡"
喜忌档定义：
  用：病药所取之神；喜：辅助用神之神；忌：病神及克用之神（judge 给出）
  仇：生忌神者（且不属用、喜、忌）；闲：其余
"""
from judge import Chart, SHENG_BY

WUXING = '木火土金水'
U = 70.0          # 用神基准份额（百分比）


def five_tiers(ys):
    """由 用/喜/忌 推出喜忌档"""
    y, xi, ji = ys['用'], list(ys['喜']), list(ys['忌'])
    tier = {}
    for e in WUXING:
        if e == y: tier[e] = '用'
        elif e in xi: tier[e] = '喜'
        elif e in ji: tier[e] = '忌'
    for e in WUXING:
        if e not in tier:
            tier[e] = '仇' if any(SHENG_BY[j] == e for j in ji) else '闲'
    return tier


def demand_vector(tier, u=U):
    """喜忌档 → 需求构成（合计 100）"""
    xi = [e for e in WUXING if tier[e] == '喜']
    vec = {e: 0.0 for e in WUXING}
    y = [e for e in WUXING if tier[e] == '用'][0]
    if xi:
        vec[y] = u
        for e in xi: vec[e] = (100.0 - u) / len(xi)
    else:
        vec[y] = 100.0
    return vec


def natal_demand(bazi):
    """八字字符串 → 本命需求（终身适用）"""
    ch = Chart(bazi); r = ch.judge(); ys = ch.yongshen(r)
    tier = five_tiers(ys)
    return {
        '八字': bazi,
        '格局': r['branch'] + ('-' + r['sub'] if r.get('sub') else ''),
        '取用依据': ys['依据'],
        '喜忌档': tier,
        '需求构成': demand_vector(tier),
        '忌神': [e for e in WUXING if tier[e] == '忌'],
    }
