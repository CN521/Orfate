# -*- coding: utf-8 -*-
"""
Orfate 五行需求引擎 v1.3.0 · 命盘构成（R1，只用于展示与叙事，不参与任何需求或匹配计算）

口径与强弱判断一致：沿用 judge.Chart.role_power() 的十神力量（月令3、其余地支2、中余气0.75、
天干1并有无根×0.5与受制×0.6、全局3、被月令所克者减半、受冲损之支不计），按十神映射回五行。
MA 定（2026-11-13）：
  · 日主计入，按普通天干规则：分值1，无根×0.5，乘当令系数（日主不受"受制"折减）。
  · 化气格：日主与相合之干按化神那一行计（分值不变，只改所属的行）。
  · 从格、从儿、专旺不特别处理——如实反映"某一行压倒性地多"。
输出：五行构成，合计恰为 100.00（两位小数，最大余数法）。
"""
import math
from judge import Chart, GE, GANHE, rel

WUXING = '木火土金水'


def round2(comp):
    cents = {e: comp[e] * 100 for e in WUXING}
    fl = {e: math.floor(cents[e] + 1e-9) for e in WUXING}
    left = 10000 - sum(fl.values())
    for e in sorted(WUXING, key=lambda e: -(cents[e] - fl[e]))[:left]:
        fl[e] += 1
    return {e: fl[e] / 100 for e in WUXING}


def chart_composition(bazi, judged=None):
    c = Chart(bazi) if isinstance(bazi, str) else bazi
    r = judged or c.judge()
    pw = c.role_power()
    comp = {e: pw[rel(c.dm, e)] for e in WUXING}
    e_dm = GE[c.g[2]]
    w_dm = c.W_STEM * (1.0 if c.stem_root_tier(2) >= 1 else 0.5) * c.sea_f(e_dm)
    comp[e_dm] += w_dm
    if r.get('branch') == '化气':
        H = r['hua']
        k = next(k for k in (1, 3) if GANHE.get(frozenset((c.dm_g, c.g[k]))) == H)
        e_k = GE[c.g[k]]
        w_k = c.W_STEM * (1.0 if c.stem_root_tier(k) >= 1 else 0.5) * (1.0 if c.stem_active(k) else 0.6) * c.sea_f(e_k)
        comp[e_dm] -= w_dm; comp[e_k] -= w_k
        comp[H] += w_dm + w_k
    T = sum(comp.values())
    return round2({e: comp[e] / T * 100 for e in WUXING})
