"""产品构成（产品构成规范 v1.1.2）

四个库：色号库、标签库、配件库、预设库；产品 = 部件（配件＋占比＋计入＋维度比例＋颜色截断）
＋ 方向定义（可选）＋ 产品层截断（可选）。全部为线性加权平均，不做相生相克。
输出：产品构成（五行，两位小数，合计恰为 100.00）。

v1.1.0 新增（均不参与构成计算）：部件的可选字段 material（物料编号）、quantity（数量）；
产品的可选字段 share_basis（占比依据：area / count / manual，只作记录）；用料清单 bill_of_materials()；
预设部件位的可选约束 quantity_range、size_range_mm（为下一期自动方案预留，本期只存储）。
"""
from __future__ import annotations
import copy, math

ELEMENTS = ("木", "火", "土", "金", "水")
EN = {"木": "wood", "火": "fire", "土": "earth", "金": "metal", "水": "water"}
DEFAULT_DIMENSIONS = ("颜色", "材质", "来源", "工艺", "造型")
SHARE_BASES = ("area", "count", "manual")          # 占比依据：按面积预填 / 按颗数预填 / 手填
SLOT_CONSTRAINTS = ("quantity_range", "size_range_mm")


def to_en(comp):
    return {EN[e]: comp[e] for e in ELEMENTS}


def wavg(items):
    """items: [(权重, 构成)]，权重为相对数"""
    W = sum(w for w, _ in items)
    if W <= 0:
        raise ValueError("权重合计为 0")
    return {e: sum(w * c.get(e, 0.0) for w, c in items) / W for e in ELEMENTS}


def round2(comp):
    """最大余数法：两位小数，合计恰为 100.00"""
    cents = {e: comp[e] * 100 for e in ELEMENTS}
    fl = {e: math.floor(cents[e] + 1e-9) for e in ELEMENTS}
    left = 10000 - sum(fl.values())
    for e in sorted(ELEMENTS, key=lambda e: -(cents[e] - fl[e]))[:left]:
        fl[e] += 1
    return {e: fl[e] / 100 for e in ELEMENTS}


def truncate(comp, keep):
    """只保留 keep 中的行，等比例归一"""
    keep = list(dict.fromkeys(keep))
    if not 1 <= len(keep) <= 5 or any(e not in ELEMENTS for e in keep):
        raise ValueError("保留的行须为 1–5 个五行")
    T = sum(comp[e] for e in keep)
    if T <= 0:
        raise ValueError("保留的行合计为 0，无法计算")
    return {e: (comp[e] / T * 100 if e in keep else 0.0) for e in ELEMENTS}


def default_color_keep(comp, filled):
    """颜色维度默认截断：填写层一律保留；补足到前三位；第三位 < 5 且非填写层则舍去"""
    keep = list(dict.fromkeys(filled))
    for e in sorted(ELEMENTS, key=lambda e: -comp[e]):
        if len(keep) >= 3:
            break
        if e not in keep and comp[e] > 0:
            keep.append(e)
    ranked = sorted(keep, key=lambda e: -comp[e])
    if len(ranked) >= 3 and comp[ranked[2]] < 5 and ranked[2] not in filled:
        keep.remove(ranked[2])
    return keep


class Library:
    def __init__(self):
        self.color, self.tag, self.component, self.preset = {}, {}, {}, {}

    # ---- 色号库：不可修改，新批次新建 ----
    def add_color(self, cid, composition, filled, meta=None):
        if cid in self.color:
            raise ValueError("色号建立后不可修改")
        if abs(sum(composition.values()) - 100) > 1e-6:
            raise ValueError("颜色构成合计须为 100")
        self.color[cid] = {"comp": {e: composition.get(e, 0.0) for e in ELEMENTS},
                           "filled": list(dict.fromkeys(filled)), "ver": 1, "meta": meta or {}}

    # ---- 标签库：默认单一行，允许多行；修改则版本 +1 ----
    def set_tag(self, tid, dimension, composition, basis=""):
        if abs(sum(composition.values()) - 100) > 1e-6 or min(composition.values()) < 0:
            raise ValueError("标签构成须非负、合计 100")
        if dimension == "颜色":
            raise ValueError("颜色维度只能引用色号")
        ver = self.tag[tid]["ver"] + 1 if tid in self.tag else 1
        self.tag[tid] = {"dim": dimension, "comp": {e: composition.get(e, 0.0) for e in ELEMENTS},
                         "basis": basis, "ver": ver}

    # ---- 配件库：维度开放；每个维度下挂任意数量的色号/标签及比例 ----
    def set_component(self, pid, name, dims):
        for d, refs in dims.items():
            for ref, ratio in refs:
                if ratio <= 0: raise ValueError("比例须为正数")
                if d == "颜色" and ref not in self.color: raise ValueError(f"色号 {ref} 不存在")
                if d != "颜色" and (ref not in self.tag or self.tag[ref]["dim"] != d):
                    raise ValueError(f"标签 {ref} 不存在或不属于维度 {d}")
        self.component[pid] = {"name": name, "dims": copy.deepcopy(dims)}

    def dimension_composition(self, pid, dim):
        items, used = [], []
        for ref, ratio in self.component[pid]["dims"][dim]:
            if dim == "颜色":
                items.append((ratio, self.color[ref]["comp"])); used.append(("色号", ref, self.color[ref]["ver"]))
            else:
                items.append((ratio, self.tag[ref]["comp"])); used.append(("标签", ref, self.tag[ref]["ver"]))
        return wavg(items), used

    def filled_of(self, pid):
        out = []
        for ref, _ in self.component[pid]["dims"].get("颜色", []):
            for e in self.color[ref]["filled"]:
                if e not in out: out.append(e)
        return out

    # ---- 预设库：存部件位，不存具体配件 ----
    def set_preset(self, name, slots):
        """slots：[{slot, share, dims, 可选 quantity_range: [最少, 最多], size_range_mm: [最小, 最大]}]
        两项约束为下一期自动方案预留，本期只校验格式并存储，不参与任何计算"""
        for sl in slots:
            for key in SLOT_CONSTRAINTS:
                if sl.get(key) is not None:
                    v = sl[key]
                    if not (isinstance(v, (list, tuple)) and len(v) == 2 and all(isinstance(x, (int, float)) for x in v)
                            and 0 < v[0] <= v[1]):
                        raise ValueError(f"部件位 {sl.get('slot')} 的 {key} 须为 [下限, 上限]，0 < 下限 ≤ 上限")
        ver = self.preset[name]["ver"] + 1 if name in self.preset else 1
        self.preset[name] = {"slots": copy.deepcopy(slots), "ver": ver}

    def component_fits(self, pid, dims):
        """配件是否具备 dims 中比例 > 0 的全部维度（与 preset_fits 同一规则，用于单个部件位）"""
        if pid not in self.component:
            return False
        need = {d for d, r in dims.items() if r > 0}
        return need <= set(self.component[pid]["dims"])

    def preset_fits(self, name, assign):
        for sl in self.preset[name]["slots"]:
            pid = assign.get(sl["slot"])
            if pid is None or pid not in self.component:
                return False
            need = {d for d, r in sl["dims"].items() if r > 0}
            if not need <= set(self.component[pid]["dims"]):
                return False
        return True

    def apply_preset(self, name, assign):
        """调用即复制：返回独立的部件设置与来源记录"""
        if not self.preset_fits(name, assign):
            raise ValueError("该预设与所选配件的维度不完全吻合，不适用")
        P = self.preset[name]
        parts = [{"slot": sl["slot"], "component": assign[sl["slot"]], "share": sl["share"], "include": True,
                  "dims": dict(sl["dims"])} for sl in P["slots"]]
        return parts, {"预设": name, "预设版本": P["ver"]}


def compute_product(lib, product):
    """product = {
        "parts": [{"component": 配件, "share": 占比, "include": True, "dims": {维度: 比例}, "color_keep": None 或 [行],
                   可选 "slot": 部件位, "material": 物料编号, "quantity": 数量}],   # material、quantity 不参与计算
        "share_basis": 可选，"area" | "count" | "manual"，只作记录,
        "direction": None 或 (方向行, 方向占比 0–100),
        "keep": None 或 [行]           # 产品层截断
        "preset_record": 可选 }
    返回 dict：composition（存储值）、full（全精度）、untruncated（产品层截断前）、info、record"""
    items, used, detail = [], [], []
    for p in product["parts"]:
        if not p.get("include", True) or p["share"] <= 0:
            continue
        dims = [(d, r) for d, r in p["dims"].items() if r > 0]
        if not dims:
            raise ValueError(f"部件（配件 {p['component']}）没有计入任何维度")
        dcs = []
        for d, r in dims:
            if d not in lib.component[p["component"]]["dims"]:
                raise ValueError(f"配件 {p['component']} 没有维度 {d}")
            c, u = lib.dimension_composition(p["component"], d); used += u
            if d == "颜色":
                ck = p.get("color_keep")
                keep = default_color_keep(c, lib.filled_of(p["component"])) if ck is None else list(ck)
                c = truncate(c, keep)
                detail.append({"部件": p["component"], "颜色保留": keep})
            dcs.append((r, c))
        pc = wavg(dcs)
        items.append((p["share"], pc)); detail.append({"部件": p["component"], "部件构成": pc})
    base = wavg(items)
    out = dict(base)
    info = {"基础构成": base, "明细": detail, "基础主导行": max(ELEMENTS, key=lambda e: base[e])}
    if product.get("direction"):
        d, x = product["direction"]
        if d not in ELEMENTS or not 0 <= x <= 100:
            raise ValueError("方向行须为五行之一，方向占比 0–100")
        delta = max(base[e] for e in ELEMENTS if e != d) - base[d]
        info["最低所需占比"] = delta / (100 + delta) * 100 if delta > 0 else 0.0
        out = {e: (1 - x / 100) * base[e] + (x if e == d else 0.0) for e in ELEMENTS}
        info["方向校验"] = "通过" if all(out[d] > out[e] for e in ELEMENTS if e != d) else \
            f"未通过：{d} 不是最大行，方向占比至少需 {info['最低所需占比']:.2f}%"
        if x > 30:
            info["提示"] = f"方向占比 {x} 超过 30，产品构成主要来自方向定义而非实物"
    untruncated = dict(out)
    if product.get("keep"):
        out = truncate(out, product["keep"])
    record = {"引用版本": sorted(set(used)), "预设": product.get("preset_record"),
              "截断前构成": round2(untruncated)}
    if product.get("share_basis") is not None:
        if product["share_basis"] not in SHARE_BASES:
            raise ValueError("share_basis 须为 area、count 或 manual")
        record["占比依据"] = product["share_basis"]
    return {"composition": round2(out), "full": out, "untruncated": untruncated, "info": info, "record": record}


def stale_refs(lib, record):
    """该产品引用的色号/标签中，库已更新而产品未重算的项"""
    res = []
    for kind, ref, ver in record["引用版本"]:
        cur = lib.color[ref]["ver"] if kind == "色号" else lib.tag[ref]["ver"]
        if cur != ver:
            res.append({"类型": kind, "引用": ref, "产品所用版本": ver, "当前版本": cur})
    return res


# ---------------- 用料清单（v1.1.0，不参与构成计算） ----------------
def _material_owner(material_map, mid):
    v = material_map.get(mid)
    return v.get("component") if isinstance(v, dict) else v


def check_materials(product, material_map):
    """校验部件的 material 与 quantity。material_map：{物料编号: 所属配件} 或 {物料编号: {"component": 所属配件, ...}}，
    由服务器数据库传入。返回问题列表（空列表 = 无问题）；只提示，不影响构成计算。"""
    issues = []
    for i, p in enumerate(product["parts"]):
        where = p.get("slot") or f"部件{i + 1}"
        mid, q = p.get("material"), p.get("quantity")
        if mid is not None:
            if mid not in material_map:
                issues.append({"part": where, "issue": "unknown_material",
                               "message": f"{where}：物料 {mid} 不在物料表中"})
            elif _material_owner(material_map, mid) != p["component"]:
                issues.append({"part": where, "issue": "material_component_mismatch",
                               "message": f"{where}：物料 {mid} 属于配件 {_material_owner(material_map, mid)}，"
                                          f"不属于本部件的配件 {p['component']}"})
        if q is not None and not (isinstance(q, int) and not isinstance(q, bool) and q > 0):
            issues.append({"part": where, "issue": "invalid_quantity",
                           "message": f"{where}：数量须为正整数（当前为 {q!r}）"})
    return issues


def bill_of_materials(product, material_map=None):
    """用料清单：[{component, material, quantity}]，同一配件、同一物料合并数量，按首次出现的顺序。
    "不计入"的部件（include = False）也在清单里——它不参与构成计算，但实物上仍然用到。
    未填 material 或 quantity 的部件照样列出（值为 None），并在 issues 中提示。
    本期不计算成本（产品构成规范 v1.1.2 第十三节）：进价、用料清单、成品批次的生产成本只记录，不在本代码内。"""
    items, idx, issues = [], {}, []
    for i, p in enumerate(product["parts"]):
        if p.get("component") is None:
            continue
        where = p.get("slot") or f"部件{i + 1}"
        mid, q = p.get("material"), p.get("quantity")
        if mid is None or q is None:
            issues.append({"part": where, "issue": "incomplete",
                           "message": f"{where}：未填{'物料' if mid is None else ''}{'、' if mid is None and q is None else ''}{'数量' if q is None else ''}"})
        key = (p["component"], mid)
        if key in idx and q is not None and items[idx[key]]["quantity"] is not None:
            items[idx[key]]["quantity"] += q
        elif key in idx:
            items[idx[key]]["quantity"] = None
        else:
            idx[key] = len(items)
            items.append({"component": p["component"], "material": mid, "quantity": q})
    if material_map is not None:
        issues += check_materials(product, material_map)
    return {"items": items, "issues": issues}
