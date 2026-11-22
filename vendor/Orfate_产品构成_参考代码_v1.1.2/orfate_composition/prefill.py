"""部件占比预填（产品构成规范 v1.1.3 第九节）

部件占比由设计者输入；本函数只在设计者点"预填"时给出一组参考值，设计者可逐项修改。
依据由设计者每次选择，没有默认值：
  area   按面积：珠形配件 = π × 直径² ÷ 4 × 数量（正面投影面积）；非珠形配件 = 长 × 宽 × 数量
  count  按颗数：数量
（"手填"即不调用本函数，产品记录 share_basis = "manual"。）
设计者已经手填的部件（fixed）保持不变，其余部件按所选依据分配剩下的占比。
按面积预填时，没有尺寸、也没有手填的部件会被列出，请设计者先手填，本函数不猜。
结果合计为 100（全精度）；同依据下同尺寸、同数量的部件得到完全相同的占比。另给两位小数的显示值。
"""
from __future__ import annotations
import math

BASES = ("area", "count")


def _weight(it, basis):
    q = it.get("quantity")
    if not (isinstance(q, int) and not isinstance(q, bool) and q > 0):
        raise ValueError(f"部件 {it.get('slot')} 的数量须为正整数")
    if basis == "count":
        return float(q)
    shape = it.get("shape", "round")
    if shape == "round":
        d = it.get("diameter_mm")
        return None if d is None else math.pi * float(d) ** 2 / 4 * q
    if shape == "flat":
        L, W = it.get("length_mm"), it.get("width_mm")
        return None if L is None or W is None else float(L) * float(W) * q
    raise ValueError(f"部件 {it.get('slot')} 的 shape 须为 round（珠形）或 flat（非珠形）")


def share_prefill(items, basis, fixed=None):
    """items：[{slot, quantity, shape: "round" | "flat", diameter_mm 或 length_mm、width_mm}]，尺寸来自物料规格；
    basis："area" | "count"；fixed：{slot: 手填占比}（可选）。
    返回 {"basis", "shares": {slot: 占比}, "display": {slot: 两位小数}, "needs_manual": [slot], "area_mm2": {slot: 面积}}；
    needs_manual 非空时 shares 为空。"""
    if basis not in BASES:
        raise ValueError("预填依据须为 area（按面积）或 count（按颗数）")
    fixed = dict(fixed or {})
    slots = [it["slot"] for it in items]
    if len(set(slots)) != len(slots):
        raise ValueError("部件位名称重复")
    if any(s not in slots for s in fixed):
        raise ValueError("fixed 中有不存在的部件位")
    if any(not 0 <= v <= 100 for v in fixed.values()) or sum(fixed.values()) > 100 + 1e-9:
        raise ValueError("手填占比须在 0–100 之间，合计不超过 100")
    w = {it["slot"]: _weight(it, basis) for it in items if it["slot"] not in fixed}
    out = {"basis": basis, "shares": {}, "display": {}, "needs_manual": [s for s, v in w.items() if v is None],
           "area_mm2": {s: v for s, v in w.items() if basis == "area" and v is not None}}
    if out["needs_manual"]:
        return out
    rest, W = 100.0 - sum(fixed.values()), sum(w.values())
    for s in slots:
        out["shares"][s] = float(fixed[s]) if s in fixed else (rest * (w[s] / W) if W > 0 else 0.0)
    out["display"] = {s: round(v, 2) for s, v in out["shares"].items()}
    return out
