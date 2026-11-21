# -*- coding: utf-8 -*-
"""
Orfate 五行需求引擎 v1.3.0 · 统一入口（参考实现）

reading(birth, when_utc=None, products=None, custom_basis=None) → 一位客户的完整结果（JSON 可序列化，英文键名）

birth：
  {"year":1990,"month":9,"day":6,"hour":16,"minute":null,
   "time_precision":"exact|hour|approx",          # 必填；unknown 拒算
   "latitude":29.56,"longitude":106.55,            # 城市中心坐标（时区查询与代表候选）
   "longitude_range":[105.28,110.19],              # 可选：[最西, 最东]
   "timezone":"Asia/Shanghai","gender":"male|female|null"}
when_utc：当期需求的目标时刻（ISO 字符串或带时区 datetime），缺省为当前时刻
products：{"SKU": {"wood":..,"fire":..,"earth":..,"metal":..,"water":..}}（产品构成，合计 100）
custom_basis："current" | "natal" | None（None 与 v1.2.0 相同：有当期取当期，否则取本命）

v1.3.0 只做新增与输出结构调整，不改任何判断规则与参数：精确模式（exact 且无经度范围）下，
v1.2.0 原有字段的值与 v1.2.0 完全一致。
"""
import json
from datetime import datetime, timezone
from paipan import paipan_utc
from demand import natal_demand, WUXING
from dynamic import current_demand
from match import recommend3, custom_brief, evaluate, evaluate_batch
from candidates import candidates
from composition import chart_composition
from judge import Chart
import robust

EL = {'木': 'wood', '火': 'fire', '土': 'earth', '金': 'metal', '水': 'water'}
EL_CN = {v: k for k, v in EL.items()}
TIER = {'用': 'yong', '喜': 'xi', '闲': 'xian', '仇': 'chou', '忌': 'ji', 'uncertain': 'uncertain'}
TIER_CN = {v: k for k, v in TIER.items()}
LEVEL = {'平稳': 'steady', '宜调': 'adjust', '需急调': 'urgent'}
VERSION = '1.3.0'


def _vec_en(v): return {EL[e]: round(float(v[e]), 2) for e in WUXING}
def _vec_cn(v): return {EL_CN[k]: float(x) for k, x in v.items()}
def _tiers_en(t): return {EL[e]: TIER[t[e]] for e in WUXING}


def _when(when_utc):
    if when_utc is None: return datetime.now(timezone.utc)
    if isinstance(when_utc, str): return datetime.fromisoformat(when_utc.replace('Z', '+00:00'))
    return when_utc


def _pack3(tier, vec, P):
    ranked, zero, ex = recommend3(tier, vec, P)
    full = lambda r: {'sku': r['产品'], 'fit': r['符合度'], 'yong_share': r['用神份额'], 'ji_load': r['忌神负荷']}
    return {'ranked': [full(r) for r in ranked],
            'zero_fit': [{'sku': r['产品'], 'ji_load': r['忌神负荷']} for r in zero],
            'excluded': [full(r) for r in ex]}


def _current_en(dy):
    if dy is None: return None
    out = {'date': dy['日期'], 'dayun': dy['大运'], 'liunian': dy['流年'], 'period_pressure': dy['运岁压力'],
           'urgency': LEVEL[dy['迫切等级']], 'guard_element': EL[dy['防御行']] if dy['防御行'] else None,
           'composition': _vec_en(dy['需求构成']), 'valid_until': dy['有效期']}
    if '各候选运岁压力范围' in dy:
        out['period_pressure_range'] = dy['各候选运岁压力范围']; out['dayun_consistent'] = dy['大运一致']
    return out


def _chart_en(pp, alts=None):
    return {'pillars': pp['四柱'], 'bazi': pp['八字'], 'southern_hemisphere': pp['南半球'],
            'birth_utc': pp['出生UTC'], 'true_solar_time': pp['真太阳时'],
            'pillar_alternatives': alts or [[x] for x in pp['四柱']],
            'dayun': None if not pp['大运'] else {
                'forward': pp['大运']['顺排'], 'start_date': pp['大运']['起运公历日期'],
                'steps': [{'ganzhi': x['干支'], 'from': x['起始日期'], 'to': x['结束日期'][:10]} for x in pp['大运']['序列']]}}


def _brief(excl_tier, natal_vec, cur_vec, custom_basis):
    if custom_basis not in (None, 'current', 'natal'):
        raise ValueError('custom_basis 取值 current / natal / null')
    extra = {}
    if custom_basis == 'natal': basis, vec = 'natal', natal_vec
    elif custom_basis == 'current' and cur_vec is None:
        basis, vec = 'natal', natal_vec
        extra = {'requested_basis': 'current', 'fallback_reason': 'no_current_demand'}   # 未透露性别，算不出当期
    elif cur_vec is not None: basis, vec = 'current', cur_vec
    else: basis, vec = 'natal', natal_vec
    cb = custom_brief(excl_tier, vec)
    out = {'basis': basis, 'target_composition': {EL[e]: round(v, 2) for e, v in cb['目标构成'].items()},
           'forbidden_elements': [EL[e] for e in cb['禁用行']]}
    out.update(extra)
    return out


def reading(birth, when_utc=None, products=None, custom_basis=None):
    when_utc = _when(when_utc)
    g = {'male': '男', 'female': '女'}.get(birth.get('gender'))
    cands, rep = candidates(birth)
    lat = birth['latitude']
    # ---- 逐候选排盘，合并完全相同者（八字相同且大运相同），记权重 ----
    merged = {}
    def k_of(pp): return pp['八字'] + '|' + json.dumps(pp['大运'], ensure_ascii=False, sort_keys=True)
    for c in cands:
        pp = paipan_utc(c['utc'], lat, c['lon'], g); k = k_of(pp)
        if k in merged: merged[k][2] += 1
        else: merged[k] = [k, pp, 1]
    rep_pp = paipan_utc(rep['utc'], lat, rep['lon'], g); rep_key = k_of(rep_pp)
    if rep_key not in merged: merged[rep_key] = [rep_key, rep_pp, 0]          # 防御性：代表候选必在集合中
    count = len(cands); distinct = len(merged)
    mode = 'exact' if count == 1 else 'robust'

    if mode == 'exact':
        pp = rep_pp; st = natal_demand(pp['八字']); tier = st['喜忌档']
        dy = current_demand(st, pp, when_utc)
        comp = chart_composition(pp['八字'])
        safe = [e for e in WUXING if tier[e] in ('用', '喜')]
        out = {'engine_version': VERSION, 'mode': 'exact', 'no_recommendation': False,
               'candidates': {'count': 1, 'distinct_charts': 1},
               'chart': _chart_en(pp),
               'chart_composition': {'center': _vec_en(comp), 'range': {EL[e]: [comp[e], comp[e]] for e in WUXING}},
               'judgement': {'pattern': st['格局'], 'basis': st['取用依据'], 'tiers': _tiers_en(tier),
                             'tiers_display': _tiers_en(tier), 'tiers_exclusion': _tiers_en(tier),
                             'safe_elements': [EL[e] for e in safe]},
               'natal_demand': _vec_en(st['需求构成']), 'current_demand': _current_en(dy)}
        out['custom_brief'] = _brief(tier, st['需求构成'], dy['需求构成'] if dy else None, custom_basis)
        if products:
            P = {k: _vec_cn(v) for k, v in products.items()}
            out['recommend_natal'] = _pack3(tier, st['需求构成'], P)
            out['recommend_current'] = _pack3(tier, dy['需求构成'], P) if dy else None
        return out

    # ---- 稳健模式 ----
    A = robust.analyse(list(merged.values()), rep_key, None)
    display, excl, safe, yong, xi = robust.synth_tiers(A)
    nat = robust.synth_natal(yong, xi)
    cur = robust.synth_current(A, nat, yong, xi, when_utc) if nat else None
    repA = next(a for a in A if a['rep'])
    patterns = sorted({a['natal']['格局'] for a in A})
    out = {'engine_version': VERSION, 'mode': 'robust', 'no_recommendation': nat is None,
           'candidates': {'count': count, 'distinct_charts': distinct},
           'chart': _chart_en(rep_pp, robust.pillar_alternatives(A)),
           'chart_composition': {'center': _vec_en(repA['comp']),
                                 'range': {EL[e]: v for e, v in robust.comp_range(A).items()}},
           'judgement': {'pattern': repA['natal']['格局'], 'basis': repA['natal']['取用依据'],
                         'tiers': _tiers_en(excl), 'tiers_display': _tiers_en(display),
                         'tiers_exclusion': _tiers_en(excl), 'safe_elements': [EL[e] for e in safe]},
           'natal_demand': _vec_en(nat) if nat else None,
           'current_demand': _current_en(cur)}
    if len(patterns) > 1: out['judgement']['pattern_alternatives'] = patterns
    if nat is None:
        out['custom_brief'] = None
        if products: out['recommend_natal'] = None; out['recommend_current'] = None
        return out
    out['custom_brief'] = _brief(excl, nat, cur['需求构成'] if cur else None, custom_basis)
    if products:
        P = {k: _vec_cn(v) for k, v in products.items()}
        out['recommend_natal'] = _pack3(excl, nat, P)
        out['recommend_current'] = _pack3(excl, cur['需求构成'], P) if cur else None
    return out


def evaluate_en(tiers_en, demand_en, composition_en):
    """单件评估的英文键名入口：tiers 用 judgement.tiers_exclusion，demand 用本命或当期需求构成"""
    t = {EL_CN[k]: TIER_CN[v] for k, v in tiers_en.items()}
    r = evaluate(t, _vec_cn(demand_en), _vec_cn(composition_en))
    return {'fit': r['fit'], 'ji_load': r['ji_load'], 'yong_share': r['yong_share'], 'excluded': r['excluded'],
            'diff': {EL[e]: v for e, v in r['diff'].items()},
            'forbidden_hits': {EL[e]: v for e, v in r['forbidden_hits'].items()}}


if __name__ == '__main__':
    demo = {"year": 1990, "month": 9, "day": 6, "hour": 16, "minute": None, "time_precision": "hour",
            "latitude": 29.56, "longitude": 106.55, "longitude_range": [105.28, 110.19],
            "timezone": "Asia/Shanghai", "gender": "female"}
    prods = {"SKU-A": {"wood": 1, "fire": 1, "earth": 1, "metal": 2, "water": 95},
             "SKU-B": {"wood": 30, "fire": 0, "earth": 0, "metal": 0, "water": 70}}
    print(json.dumps(reading(demo, '2026-11-13T00:00:00Z', prods), ensure_ascii=False, indent=1))
