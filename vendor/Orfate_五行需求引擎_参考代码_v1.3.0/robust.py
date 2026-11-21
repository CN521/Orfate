# -*- coding: utf-8 -*-
"""
Orfate 五行需求引擎 v1.3.0 · 稳健模式（R4）——候选数大于 1 时的合成

已定（交接包）：
  · 稳健行：在任何候选下都不是仇神或忌神，且在超过一半的候选（按候选个数计）下是用神或喜神。
  · 没有稳健行 → 不给推荐（no_recommendation）。
  · 排除用喜忌档取最严：任一候选为忌神则按忌神；否则任一候选为仇神则按仇神。
  · 展示用喜忌档：各候选一致则输出该档，否则 uncertain。
MA 认可（2026-11-13）：
  · 稳健用神：依次比较 ①当用神的候选个数 ②当用神或喜神的候选个数 ③代表候选中的档位（用>喜>闲）
    ④木火土金水固定顺序；其余稳健行为喜神平分 30；只有一个稳健行时为 100。
  · 稳健当期：每个候选按自己的大运、流年、喜忌档算运岁压力，取压力最大者（并列取权重大者，再取代表候选）；
    防御行只在稳健用神、喜神中选；迫切等级随之为最高；有效期取各候选最早。
"""
from collections import OrderedDict
from demand import natal_demand
from dynamic import period_pressure, adjust, level_of, valid_until
from judge import Chart
from composition import chart_composition

WUXING = '木火土金水'
RANK = {'用': 0, '喜': 1, '闲': 2, '仇': 3, '忌': 4}


def analyse(cands, rep_key, paipan_fn):
    """cands：[(key, pp, weight)]，key 为合并键；返回各候选的分析"""
    out = []
    for key, pp, w in cands:
        nd = natal_demand(pp['八字'])
        c = Chart(pp['八字'])
        out.append({'key': key, 'pp': pp, 'w': w, 'natal': nd, 'tiers': nd['喜忌档'],
                    'comp': chart_composition(c), 'rep': key == rep_key})
    return out


def synth_tiers(A):
    n = sum(a['w'] for a in A)
    display = {e: (A[0]['tiers'][e] if all(a['tiers'][e] == A[0]['tiers'][e] for a in A) else 'uncertain') for e in WUXING}
    safe = [e for e in WUXING if all(a['tiers'][e] not in ('仇', '忌') for a in A)
            and sum(a['w'] for a in A if a['tiers'][e] in ('用', '喜')) * 2 > n]
    rep = next(a for a in A if a['rep'])
    def key(e):
        return (-sum(a['w'] for a in A if a['tiers'][e] == '用'),
                -sum(a['w'] for a in A if a['tiers'][e] in ('用', '喜')),
                RANK[rep['tiers'][e]], WUXING.index(e))
    yong = min(safe, key=key) if safe else None
    xi = [e for e in WUXING if e in safe and e != yong]
    excl = {}
    for e in WUXING:
        if any(a['tiers'][e] == '忌' for a in A): excl[e] = '忌'
        elif any(a['tiers'][e] == '仇' for a in A): excl[e] = '仇'
        elif e == yong: excl[e] = '用'
        elif e in xi: excl[e] = '喜'
        else: excl[e] = '闲'
    return display, excl, safe, yong, xi


def synth_natal(yong, xi):
    if yong is None: return None
    vec = {e: 0.0 for e in WUXING}
    if not xi: vec[yong] = 100.0
    else:
        vec[yong] = 70.0
        for x in xi: vec[x] = 30.0 / len(xi)
    return vec


def synth_current(A, vec, yong, xi, when_utc):
    """稳健当期：返回与 dynamic.current_demand 同结构的字典；无大运（未透露性别）返回 None"""
    if vec is None or any(a['pp'].get('大运') is None for a in A): return None
    rows = []
    for a in A:
        D, press, ln, dy = period_pressure(a['tiers'], a['pp'], when_utc)
        rows.append((D, a['w'], a['rep'], press, ln, dy, a))
    D, _, _, press, ln, dy, worst = max(rows, key=lambda r: (r[0], r[1], r[2]))
    v2, guard = adjust(vec, yong, xi, press, D)
    vu = min(valid_until(a['pp'], when_utc) for a in A)
    return {'日期': when_utc.strftime('%Y-%m-%d'), '大运': dy or '未起运', '流年': ln,
            '运岁压力': round(D, 3), '迫切等级': level_of(D), '防御行': guard if press else None,
            '需求构成': {e: round(x, 2) for e, x in v2.items()}, '有效期': vu,
            '各候选运岁压力范围': [round(min(r[0] for r in rows), 3), round(D, 3)],
            '大运一致': len({r[5] for r in rows}) == 1}


def pillar_alternatives(A):
    rep = next(a for a in A if a['rep'])
    alts = []
    for i in range(4):
        vals = OrderedDict()
        vals[rep['pp']['四柱'][i]] = 0
        for a in sorted(A, key=lambda a: (-a['w'], a['pp']['八字'])):
            vals.setdefault(a['pp']['四柱'][i], 0)
        alts.append(list(vals))
    return alts


def comp_range(A):
    return {e: [min(a['comp'][e] for a in A), max(a['comp'][e] for a in A)] for e in WUXING}
