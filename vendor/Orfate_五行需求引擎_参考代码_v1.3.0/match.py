# -*- coding: utf-8 -*-
"""
Orfate 五行需求引擎 v1.3.0 · 第五环节：匹配（参考实现）

输入：客户需求（本命或当期：喜忌档 + 需求构成）、产品构成（五行构成，合计 100，由产品构成规范计算）
输出：每件产品 是否排除、忌神负荷、符合度；推荐排序；定制通道的目标构成

计算规则：
  1. 忌神负荷 = 产品中忌神份额之和 + 仇神份额之和 × 0.5
     忌神负荷 > T（20）的产品排除，不参与推荐。T 由 10 改为 20（v1.1.0）：现实材料自然带有的副属性不应导致排除。
  2. 符合度 = Σ min(需求构成[行], 产品构成[行])，0–100
     含义：客户所需的五行构成中，有多大比例被这件产品覆盖。
     产品构成与需求完全相同 → 100；纯用神产品 → 用神份额（本命为 70）；
     产品中的闲、仇、忌成分不计入符合度，自然拉低分数。
  3. 符合度为 0 的产品不进入推荐列表（v1.2.0）；v1.3.0 起另列为 zero_fit 组。排序：符合度高者优先；相同则用神份额高者优先；再相同则忌神负荷低者优先。
  4. 本命推荐用本命需求构成，当期推荐用当期需求构成；排除规则相同（喜忌档终身不变）。
  5. 定制通道：目标构成 = 需求构成本身（有当期取当期，否则取本命）；禁用行 = 忌神与仇神。
"""
WUXING = '木火土金水'
T_EXCLUDE = 20.0
W_CHOU = 0.5


def ji_load(tier, product):
    return sum(product.get(e, 0.0) * (1.0 if tier[e] == '忌' else W_CHOU if tier[e] == '仇' else 0.0) for e in WUXING)


def fit(demand_vec, product):
    return sum(min(demand_vec[e], product.get(e, 0.0)) for e in WUXING)


def check_product(product):
    """产品构成合法性：五行齐全、无负值、合计 100（允许 0.01 舍入误差）"""
    assert set(product) <= set(WUXING), '产品构成只能含木火土金水五项'
    assert all(v >= 0 for v in product.values()), '产品构成不能为负'
    assert abs(sum(product.values()) - 100) < 0.01, '产品构成合计须为 100'


def score(tier, demand_vec, product):
    """单件打分的唯一计算核心：recommend() 与 evaluate() 共用（v1.3.0）"""
    y = [e for e in WUXING if tier[e] == '用'][0]
    load = ji_load(tier, product)
    return {'符合度': round(fit(demand_vec, product), 2), '忌神负荷': round(load, 2),
            '用神份额': round(product.get(y, 0.0), 2), '排除': load > T_EXCLUDE}


def _order(r, sku):
    return (-r['符合度'], -r['用神份额'], r['忌神负荷'], sku)


def recommend3(tier, demand_vec, products):
    """v1.3.0 三组输出：ranked（未排除且符合度>0）、zero_fit（未排除且符合度=0）、excluded（忌神负荷>T）。
    所有排序以产品编号升序作最后一级，结果确定、可复现。"""
    ranked, zero, ex = [], [], []
    for sku, p in products.items():
        check_product(p)
        r = score(tier, demand_vec, p); r['产品'] = sku
        (ex if r['排除'] else ranked if r['符合度'] > 0 else zero).append(r)
    ranked.sort(key=lambda r: _order(r, r['产品'])); ex.sort(key=lambda r: _order(r, r['产品']))
    zero.sort(key=lambda r: r['产品'])
    return ranked, zero, ex


def recommend(tier, demand_vec, products):
    """v1.2.0 口径（保留）：返回 (推荐列表, 排除列表)；推荐列表不含符合度为 0 者"""
    ranked, _, ex = recommend3(tier, demand_vec, products)
    return ([{'产品': r['产品'], '符合度': r['符合度'], '用神份额': r['用神份额'], '忌神负荷': r['忌神负荷']} for r in ranked],
            [{'产品': r['产品'], '忌神负荷': r['忌神负荷']} for r in sorted(ex, key=lambda r: list(products).index(r['产品']))])


def evaluate(tier, demand_vec, composition):
    """单件评估（R6）：定制设计工作台对任意一组构成即时打分。与 recommend3 共用 score()。"""
    check_product(composition)
    r = score(tier, demand_vec, composition)
    return {'fit': r['符合度'], 'ji_load': r['忌神负荷'], 'yong_share': r['用神份额'], 'excluded': r['排除'],
            'diff': {e: round(composition.get(e, 0.0) - demand_vec[e], 2) for e in WUXING},
            'forbidden_hits': {e: composition[e] for e in WUXING if tier[e] in ('忌', '仇') and composition.get(e, 0.0) > 0}}


def evaluate_batch(tier, demand_vec, compositions):
    """批量单件评估：compositions 为构成列表，逐项返回与 evaluate() 相同的结果"""
    return [evaluate(tier, demand_vec, c) for c in compositions]


def custom_brief(tier, demand_vec):
    """定制通道：目标构成与禁用行"""
    return {'目标构成': {e: v for e, v in demand_vec.items() if v > 0},
            '禁用行': [e for e in WUXING if tier[e] in ('忌', '仇')]}
