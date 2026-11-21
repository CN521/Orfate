"""定制设计计算（定制设计计算规范 v1.0.0）

本期实现：
  live_panel()        实时面板：当前设计的产品构成 + 引擎 evaluate() 结果 + 是否达到及格线
  swap_suggestions()  替换建议：逐个部件位（必要时两个部件位）尝试替换为可用配件，按约定排序
  rank_schemes()      方案排序接口：输入若干达标方案，输出排序；默认按符合度，可接入外部打分（AI）
预留（下一期实现，本期调用返回"未启用"，不抛错）：
  auto_schemes()      自动方案
  feasibility_check() 及格线可行性预检

约定：
  - 构成一律按产品构成七步计算（compute_product），评估一律调用需求引擎 v1.3.0 的 evaluate()，本模块不另写匹配计算。
  - 全部为确定性计算：同样的输入永远得到同样的输出；不联网，不调用任何 AI 服务。
  - 对外键名为英文：五行 wood / fire / earth / metal / water；喜忌档 yong / xi / xian / chou / ji。
  - tiers 为排除用喜忌档（引擎 judgement.tiers_exclusion）；demand 为定制目标构成（引擎 custom_brief 所依据的需求构成，
    合计 100 的完整五行，可直接取 natal_demand 或 current_demand.composition）。
  - 及格线由服务器传入，不写成常量：pass_line = {"max_ji_load": 忌神负荷上限, "min_fit": 符合度下限}；
    达标 = 设计已完成 且 忌神负荷 ≤ 上限 且 符合度 ≥ 下限 且 未被排除。本模块只报告是否达标，不拦截。
"""
from __future__ import annotations
import copy, itertools
from .product import compute_product, to_en
from . import engine_link

EN = ("wood", "fire", "earth", "metal", "water")
NOT_ENABLED = "not_enabled"


# ---------------- 公共 ----------------
def _check_pass_line(pass_line):
    if not isinstance(pass_line, dict) or set(pass_line) != {"max_ji_load", "min_fit"}:
        raise ValueError('pass_line 须为 {"max_ji_load": 数值, "min_fit": 数值}')
    return float(pass_line["max_ji_load"]), float(pass_line["min_fit"])


def _slot_name(part, i):
    return part.get("slot") or f"部件{i + 1}"


def _is_empty(part):
    return part.get("component") is None


def _passes(ev, complete, pass_line):
    mx, mn = _check_pass_line(pass_line)
    return bool(complete and ev is not None and not ev["excluded"] and ev["ji_load"] <= mx and ev["fit"] >= mn)


def _notices(info):
    out = []
    if "方向校验" in info and info["方向校验"] != "通过":
        out.append(info["方向校验"])
    if "提示" in info:
        out.append(info["提示"])
    return out


# ---------------- P4.1 实时面板 ----------------
def live_panel(lib, design, tiers, demand, pass_line):
    """design：与 compute_product 相同的产品结构；部件的 component 为 None 表示空位。
    空位不计入（等于占比为 0），照常计算；设计含空位时 complete = False，一律不达标。
    返回：
      complete, empty_slots
      composition（存储值，两位小数，合计 100.00）、untruncated（产品层截断前，两位小数）
      evaluate（引擎 evaluate() 的全部结果）
      passes、pass_line
      notices（方向定义的校验与提示）
      error（无法计算时的原因，例如全部为空位、保留的行合计为 0；此时 composition、evaluate 为 None）"""
    _check_pass_line(pass_line)
    parts = design["parts"]
    empty = [_slot_name(p, i) for i, p in enumerate(parts) if _is_empty(p)]
    out = {"complete": not empty, "empty_slots": empty, "composition": None, "untruncated": None,
           "evaluate": None, "passes": False, "pass_line": dict(pass_line), "notices": [], "error": None}
    calc = dict(design, parts=[p for p in parts if not _is_empty(p)])
    if not calc["parts"]:
        out["error"] = "尚未放入任何配件"
        return out
    try:
        r = compute_product(lib, calc)
    except ValueError as e:
        out["error"] = str(e)
        return out
    out["composition"] = to_en(r["composition"])
    out["untruncated"] = to_en(r["record"]["截断前构成"])
    out["evaluate"] = engine_link.evaluate(tiers, demand, out["composition"])
    out["passes"] = _passes(out["evaluate"], out["complete"], pass_line)
    out["notices"] = _notices(r["info"])
    return out


# ---------------- P4.2 替换建议 ----------------
def _candidates(lib, part, available):
    cur = part.get("component")
    return [pid for pid in sorted(set(available))
            if pid != cur and lib.component_fits(pid, part["dims"])]


def _try(lib, design, changes, tiers, demand, pass_line):
    d = copy.deepcopy(design)
    for i, pid in changes:
        d["parts"][i]["component"] = pid
        d["parts"][i]["color_keep"] = None          # 换了配件，颜色维度截断回到默认规则（原选择属于原配件）
    return live_panel(lib, d, tiers, demand, pass_line)


def _key(s, order):
    """排序：① 达标优先 ② 符合度高者优先（同一基准下即提升多者）③ 忌神负荷低者优先（即下降多者）
    ④ 改动的部件位次序与建议配件编号，保证结果确定"""
    return (not s["passes"], -s["fit"], s["ji_load"], tuple((order[c["slot"]], c["to"]) for c in s["changes"]))


def swap_suggestions(lib, design, tiers, demand, available, pass_line, n=10,
                     pairs="auto", pair_limit=20000, pair_top=8):
    """available：可用配件编号集合（生产库存中有货，由服务器传入）；n：返回条数。
    搜索范围：
      单个部件位：每个计入的部件位（含空位），换成 available 中具备该部件位全部维度的每一种配件；
      两个部件位同时替换：pairs = "auto" 时，只在单个替换没有任何一条能达标时启用；"on" 总是启用；"off" 不启用。
        组合数 ≤ pair_limit 时全部尝试；超过时每个部件位只取其单个替换排名前 pair_top 的配件来组合。
    只列出有改进的建议：能达标，或符合度上升，或忌神负荷下降；基准设计无法计算（如全为空位）时，列出全部可计算的。
    返回 {"baseline": 当前设计的 live_panel 结果, "suggestions": [...], "search": 搜索统计}；
    每条建议 {"changes": [{"slot", "from", "to"}], "fit", "fit_delta", "ji_load", "ji_delta", "yong_share", "passes", "complete"}"""
    if pairs not in ("auto", "on", "off"):
        raise ValueError('pairs 须为 "auto"、"on" 或 "off"')
    base = live_panel(lib, design, tiers, demand, pass_line)
    bev = base["evaluate"]
    parts = design["parts"]
    elig = [i for i, p in enumerate(parts) if p.get("include", True) and p.get("share", 0) > 0]
    order = {_slot_name(p, i): i for i, p in enumerate(parts)}
    cand = {i: _candidates(lib, parts[i], available) for i in elig}
    stats = {"slots": len(elig), "single_tried": 0, "pair_tried": 0, "pair_mode": "off", "uncomputable": 0}

    def entry(changes):
        r = _try(lib, design, changes, tiers, demand, pass_line)
        if r["evaluate"] is None:
            stats["uncomputable"] += 1
            return None
        ev = r["evaluate"]
        return {"changes": [{"slot": _slot_name(parts[i], i), "from": parts[i].get("component"), "to": pid}
                            for i, pid in changes],
                "fit": ev["fit"], "fit_delta": None if bev is None else round(ev["fit"] - bev["fit"], 2),
                "ji_load": ev["ji_load"], "ji_delta": None if bev is None else round(ev["ji_load"] - bev["ji_load"], 2),
                "yong_share": ev["yong_share"], "passes": r["passes"], "complete": r["complete"]}

    single = {}
    for i in elig:
        single[i] = []
        for pid in cand[i]:
            s = entry([(i, pid)]); stats["single_tried"] += 1
            if s is not None:
                single[i].append(s)
    allsug = [s for i in elig for s in single[i]]
    use_pairs = len(elig) >= 2 and (pairs == "on" or (pairs == "auto" and not any(s["passes"] for s in allsug)))
    if use_pairs:
        total = sum(len(cand[i]) * len(cand[j]) for i, j in itertools.combinations(elig, 2))
        if total <= pair_limit:
            pool = cand; stats["pair_mode"] = "full"
        else:
            pool = {i: [s["changes"][0]["to"] for s in sorted(single[i], key=lambda s: _key(s, order))[:pair_top]]
                    for i in elig}
            stats["pair_mode"] = "pruned"
        for i, j in itertools.combinations(elig, 2):
            for a in pool[i]:
                for b in pool[j]:
                    s = entry([(i, a), (j, b)]); stats["pair_tried"] += 1
                    if s is not None:
                        allsug.append(s)
    if bev is not None:
        allsug = [s for s in allsug if s["passes"] or s["fit_delta"] > 0 or s["ji_delta"] < 0]
    allsug.sort(key=lambda s: _key(s, order))
    return {"baseline": base, "suggestions": allsug[:n], "search": stats}


# ---------------- 方案排序接口（为 AI 参与挑选或打分预留，本期默认排序可用） ----------------
def rank_schemes(schemes, ranker=None):
    """schemes：若干达标方案（auto_schemes 的方案结构，每套须有唯一 scheme_id 与 evaluate）。
    ranker：可选的外部排序函数（日后接入 AI）：输入方案列表，返回 scheme_id 的完整排列。
    缺省时按 符合度高 → 用神份额高 → 忌神负荷低 → scheme_id 排序。
    返回排好序的方案列表（不修改任何方案内容；外部排序只能改变次序，不能增删方案或改数字）。"""
    ids = [s["scheme_id"] for s in schemes]
    if len(set(ids)) != len(ids):
        raise ValueError("scheme_id 重复")
    if ranker is None:
        return sorted(schemes, key=lambda s: (-s["evaluate"]["fit"], -s["evaluate"]["yong_share"],
                                              s["evaluate"]["ji_load"], s["scheme_id"]))
    got = list(ranker(copy.deepcopy(schemes)))
    if sorted(got) != sorted(ids):
        raise ValueError("外部排序须返回全部 scheme_id 的一个排列")
    by = {s["scheme_id"]: s for s in schemes}
    return [by[i] for i in got]


# ---------------- 预留：审美规则表 ----------------
STYLE_RULES = []
"""审美规则表（本期为空）。每条规则：
   {"rule_id": 唯一编号, "name": 名称, "kind": 规则类型, "params": {参数}, "enabled": True/False}
   规则类型与参数在下一期定义（候选：颜色种类上限、主珠一致、对称、尺寸渐变、不得相邻）。"""


# ---------------- 预留：自动方案 ----------------
def auto_schemes(lib, presets, tiers, demand, available, pass_line, k=3, style_rules=None, proposer=None):
    """预留，下一期实现。
    输入：presets 预设名称列表；tiers、demand、available、pass_line 同替换建议；k 方案数（建议 3–5）；
          style_rules 审美规则表；proposer 方案提出者（下一期接入 AI：只提出配件清单，构成与评估由本包计算）。
    输出（下一期启用后）：
      {"enabled": True, "status": "ok" | "insufficient", "requested": k, "found": 实际套数,
       "schemes": [{"scheme_id", "preset", "parts": [{"slot", "component", "quantity"}],
                    "composition": 产品构成, "evaluate": 引擎结果, "passes": True, "rules_checked": [rule_id]}],
       "reasons": [找不到足够方案的原因]}
    本期：返回 enabled = False、status = "not_enabled"，不抛错。"""
    return {"enabled": False, "status": NOT_ENABLED, "message": "自动方案为预留功能，下一期实现",
            "requested": k, "found": 0, "schemes": [], "reasons": []}


# ---------------- 预留：及格线可行性预检 ----------------
def feasibility_check(lib, available, population, pass_line, presets, sample=2000, min_schemes=2, seed=20261115):
    """预留，下一期实现（依赖自动方案）。
    输入：available 可用配件；population 模拟客群（需求引擎 population_v1.3.0.json 的格式）；pass_line 及格线；
          presets 预设集合；sample 抽样人数；min_schemes 每人至少需要的及格方案套数；seed 抽样种子。
    输出（下一期启用后）：
      {"enabled": True, "status": "ok", "sample": 人数, "elapsed_s": 耗时,
       "natal": {"covered": 至少 min_schemes 套及格方案的客户比例},
       "current": {"covered": ...},
       "uncovered_by_yong": {行: 得不到方案的客户中以该行为（稳健）用神的比例},
       "sensitivity": [{"pass_line": 放宽或收紧一档后的及格线, "natal_covered", "current_covered"}]}
    本期：返回 enabled = False、status = "not_enabled"，不抛错。"""
    return {"enabled": False, "status": NOT_ENABLED, "message": "及格线可行性预检为预留功能，下一期实现",
            "sample": 0, "natal": None, "current": None, "uncovered_by_yong": None, "sensitivity": None}
