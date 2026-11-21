"""设计预检（产品构成规范 v1.1.2 第十四节）

只显示、不改数字、不拦截。
客户看不到一件作品有两种情况，与店铺展示一致：
  1. 被排除：忌神负荷超过排除阈值 T；
  2. 零符合：未被排除，但符合度为 0。
看不到比例 = 排除比例 + 零符合比例。本命与当期分别统计。
每位客户的符合度、忌神负荷、是否排除，一律由需求引擎 v1.3.0 的 evaluate() 给出。

客户分布：需求引擎 v1.3.0 的模拟客群 population_v1.3.0.json（"people" 列表），
或日后的真实客户分布，格式相同：每位客户 {tiers, natal_demand, current_demand}，英文键名，
tiers 为排除用喜忌档（yong / xi / xian / chou / ji）；current_demand 可为 null（未透露性别）。
"""
from __future__ import annotations
import json
from . import engine_link

EN = ("wood", "fire", "earth", "metal", "water")
CN2EN = {"木": "wood", "火": "fire", "土": "earth", "金": "metal", "水": "water"}


def ji_load(tier, comp):
    """忌神负荷（汉字键）。v1.1.0 起转发需求引擎 match.ji_load()，本包不再自带计算。"""
    return engine_link.ji_load(tier, comp)


def as_en(comp):
    """五行构成统一为英文键（接受汉字键或英文键）"""
    if set(comp) <= set(EN):
        return {e: float(comp.get(e, 0.0)) for e in EN}
    if set(comp) <= set(CN2EN):
        return {CN2EN[k]: float(comp.get(k, 0.0)) for k in CN2EN}
    raise ValueError("构成的键须为五行汉字或 wood/fire/earth/metal/water")


def load_population(path):
    with open(path, encoding="utf-8") as f:
        d = json.load(f)
    return d["people"] if isinstance(d, dict) else d


def _stats(comp_en, customers, key):
    rows = [c for c in customers if c.get(key)]
    n = len(rows)
    ex = zero = 0
    cause = {}
    for c in rows:
        r = engine_link.evaluate(c["tiers"], c[key], comp_en)
        if r["excluded"]:
            ex += 1
            hits = r["forbidden_hits"]
            w = {e: hits.get(e, 0.0) * (1.0 if c["tiers"][e] == "ji" else 0.5) for e in EN}
            top = max(EN, key=lambda e: w[e])            # 并列取木火土金水中靠前者（同 v1.0.1）
            cause[top] = cause.get(top, 0) + 1
        elif r["fit"] == 0:
            zero += 1
    pct = (lambda k: round(100 * k / n, 2)) if n else (lambda k: None)
    return {"customers": n,
            "counts": {"excluded": ex, "zero_fit": zero, "unseen": ex + zero},
            "excluded": pct(ex), "zero_fit": pct(zero), "unseen": pct(ex + zero),
            "cause": {e: pct(k) for e, k in sorted(cause.items(), key=lambda kv: (-kv[1], EN.index(kv[0])))}}


def design_preview(composition, customers, untruncated=None):
    """composition：产品构成（存储值，汉字或英文键）；customers：客户列表或模拟客群文件内容；
    untruncated：产品层截断前的构成（可选），给出截断前后对照。
    返回：
      threshold：引擎排除阈值（只读）
      natal / current：各自的 customers（参与统计的人数）、counts、excluded、zero_fit、unseen（百分比）、
                       cause（排除的主因行：每位被排除客户贡献忌神负荷最大的一行，占全部客户的百分比）
      untruncated：截断前的同一组统计（只在传入时出现）"""
    if isinstance(customers, dict):
        customers = customers["people"]
    comp = as_en(composition)

    def both(c):
        return {"natal": _stats(c, customers, "natal_demand"), "current": _stats(c, customers, "current_demand")}
    out = {"threshold": engine_link.threshold(), **both(comp)}
    if untruncated is not None:
        out["untruncated"] = both(as_en(untruncated))
    return out
