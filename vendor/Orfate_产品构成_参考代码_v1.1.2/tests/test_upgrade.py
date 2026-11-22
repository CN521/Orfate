"""v1.1.0 升级验证 Q1–Q10（产品构成侧升级交接包 v1.0.0 第 6 节）

所有材料、配件、标签、产品都是假设值，只用来检验流程，不是任何材料的标准值。
需要需求引擎 v1.3.0 参考代码（见 orfate_composition/engine_link.py）。
"""
import copy, json, math, os, random, time
import numpy as np
from orfate_composition import (ColorModel, Library, compute_product, to_en, bill_of_materials, check_materials,
                                design_preview, load_population, spot_check, share_prefill, live_panel,
                                swap_suggestions, rank_schemes, auto_schemes, feasibility_check, STYLE_RULES)
from orfate_composition import engine_link
from tests.materials import MATERIALS, X
from tests.test_product import build
from tests.compare import same_result, Stats, strict_mode, REL_TOL, ABS_TOL

E = ("木", "火", "土", "金", "水")
EN = ("wood", "fire", "earth", "metal", "water")
HERE = os.path.dirname(os.path.abspath(__file__))
TIER_CN = {"yong": "用", "xi": "喜", "xian": "闲", "chou": "仇", "ji": "忌"}
EN2CN = dict(zip(EN, E))
PASS = {"max_ji_load": 10, "min_fit": 60}          # 交接包给出的初始及格线，只作测试参数
METRICS = {}                                       # 供验证报告读取的数值


def population():
    return load_population(os.path.join(engine_link.engine_dir(), "population_v1.3.0.json"))


def build_big():
    """在 v1.0.1 验证库上，为 21 种假设材料各建一个色号与两种配件（带石材质的珠、不带石材质的珠），另加三种扣"""
    L, P = build(); cm = ColorModel()
    for n, rgb, lay in MATERIALS:
        cid = f"{n}-T"
        if cid not in L.color:
            o = cm.composition([X(rgb)], lay); L.add_color(cid, o["composition"], o["filled"])
        L.set_component(f"{n}珠", f"{n}珠", {"颜色": [(cid, 1)], "材质": [("石", 1)], "造型": [("圆", 1)]})
        L.set_component(f"{n}珠·无石", f"{n}珠", {"颜色": [(cid, 1)], "造型": [("圆", 1)]})
    L.set_tag("铜", "材质", {"金": 100}); L.set_tag("木质", "材质", {"木": 100})
    L.set_component("铜扣", "铜扣", {"材质": [("铜", 1)]})
    L.set_component("木扣", "木扣", {"材质": [("木质", 1)]})
    return L, P


def recompute(L, design, tiers, demand):
    parts = [p for p in design["parts"] if p.get("component") is not None]
    r = compute_product(L, dict(design, parts=parts))
    return to_en(r["composition"]), engine_link.evaluate(tiers, demand, to_en(r["composition"]))


# ---------------------------------------------------------------- Q1
def q1(report):
    g = json.load(open(os.path.join(HERE, "golden_products_v1.0.1.json"), encoding="utf-8"))["cases"]
    L, _ = build(); bad = []; st = Stats()
    for c in g:
        spec = copy.deepcopy(c["spec"])
        try:
            r = compute_product(L, spec)
            got = {"composition": r["composition"], "full": r["full"], "untruncated": r["untruncated"],
                   "base": r["info"]["基础构成"]}
        except ValueError as e:
            got = {"error": str(e)}
        if not same_result(got, c["v101"], st):
            bad.append(c["name"])
    METRICS["Q1"] = {"cases": len(g), "rejected": sum("error" in c["v101"] for c in g), "diff": len(bad),
                     "mode": "strict" if strict_mode() else "tolerant", **st.as_dict()}
    rule = ("全部字段逐位全等（严格模式）" if strict_mode() else
            f"存储值与报错文字全等，全精度值 rel/abs ≤ {REL_TOL:g}（容差内不全等 {st.near} 处，最大绝对差 {st.max_abs:.1e}）")
    report(f"Q1 回归：{len(g)} 件产品与 v1.0.1 一致（含 {METRICS['Q1']['rejected']} 件拒算的报错文字；{rule}）", not bad, bad[:5])


# ---------------------------------------------------------------- Q2
def q2(report):
    g = json.load(open(os.path.join(HERE, "golden_products_v1.0.1.json"), encoding="utf-8"))["cases"]
    L, _ = build(); rng = random.Random(2); diff = 0; n = 0; st = Stats()
    for c in g:
        if "error" in c["v101"]:
            continue
        spec = copy.deepcopy(c["spec"])
        for p in spec["parts"]:
            if rng.random() < 0.7: p["material"] = f"{p['component']}-规格{rng.randint(1, 3)}"
            if rng.random() < 0.7: p["quantity"] = rng.randint(1, 120)
            if rng.random() < 0.5: p["slot"] = f"位{rng.randint(1, 9)}"
        if rng.random() < 0.5: spec["share_basis"] = rng.choice(["area", "count", "manual"])
        r = compute_product(L, spec); n += 1
        if not same_result({"composition": r["composition"], "full": r["full"]}, c["v101"], st, ("composition", "full")):
            diff += 1
    ok1 = diff == 0
    mm = {"南红-8mm-A": "南红珠", "南红-10mm-A": {"component": "南红珠", "size_mm": 10},
          "银扣-标准": "银扣", "银链-45cm": "银链", "淡粉珍珠-7mm": "淡粉珍珠", "檀木叶-小": "檀木雕"}
    prod = {"parts": [
        {"slot": "主珠", "component": "南红珠", "material": "南红-8mm-A", "quantity": 16, "share": 70, "dims": {"颜色": 1}},
        {"slot": "顶珠", "component": "南红珠", "material": "南红-10mm-A", "quantity": 2, "share": 20, "dims": {"颜色": 1}},
        {"slot": "配珠", "component": "南红珠", "material": "南红-8mm-A", "quantity": 2, "share": 5, "dims": {"颜色": 1}},
        {"slot": "扣", "component": "银扣", "material": "银扣-标准", "quantity": 1, "share": 5, "dims": {"材质": 1}},
        {"slot": "链", "component": "银链", "material": "银链-45cm", "quantity": 1, "share": 0, "include": False,
         "dims": {"材质": 1}}]}
    b = bill_of_materials(prod, mm)
    exp = [{"component": "南红珠", "material": "南红-8mm-A", "quantity": 18},
           {"component": "南红珠", "material": "南红-10mm-A", "quantity": 2},
           {"component": "银扣", "material": "银扣-标准", "quantity": 1},
           {"component": "银链", "material": "银链-45cm", "quantity": 1}]
    ok2 = b["items"] == exp and b["issues"] == []
    bad = copy.deepcopy(prod); bad["parts"][3]["material"] = "南红-8mm-A"; bad["parts"][0]["quantity"] = 0
    bad["parts"][1]["material"] = "不存在-1"; del bad["parts"][2]["quantity"]
    iss = {(i["part"], i["issue"]) for i in bill_of_materials(bad, mm)["issues"]}
    ok3 = iss == {("扣", "material_component_mismatch"), ("主珠", "invalid_quantity"), ("顶珠", "unknown_material"),
                  ("配珠", "incomplete")}
    ok4 = compute_product(build()[0], bad)["composition"] == compute_product(build()[0], prod)["composition"]
    METRICS["Q2"] = {"products": n, "diff": diff, "bom": b["items"], "issues": sorted(iss),
                     "mode": "strict" if strict_mode() else "tolerant", **st.as_dict()}
    report(f"Q2 物料与数量：{n} 件填与不填结果相同；用料清单合并正确、不计入的部件也列出；"
           "物料不属于该配件、物料不存在、数量非法、未填写均有提示", ok1 and ok2 and ok3 and ok4,
           {"diff": diff, "bom": ok2, "issues": sorted(iss)})


# ---------------------------------------------------------------- Q3
def q3_products():
    L, P = build()
    prods = {n: compute_product(L, p)["composition"] for n, p in P.items()}
    for e in E:
        prods[f"纯{e}"] = {x: (100.0 if x == e else 0.0) for x in E}
    prods["用喜搭配·水金"] = {"木": 0, "火": 0, "土": 0, "金": 30.0, "水": 70.0}
    prods["四行混合"] = {"木": 25.0, "火": 25.0, "土": 25.0, "金": 25.0, "水": 0}
    return prods


def q3(report):
    import match as M                                     # 引擎的分组推荐（店铺展示用的同一函数）
    people = population(); prods = q3_products(); bad = []; table = {}
    t0 = time.perf_counter()
    for name, comp in prods.items():
        pv = design_preview(comp, people)
        table[name] = {k: {x: pv[k][x] for x in ("customers", "excluded", "zero_fit", "unseen")} for k in ("natal", "current")}
        for key, dk in (("natal", "natal_demand"), ("current", "current_demand")):
            ex = zero = ex2 = zero2 = n = 0
            ce = to_en(comp)
            for c in people:
                if not c.get(dk):
                    continue
                n += 1
                r = engine_link.evaluate(c["tiers"], c[dk], ce)
                ex += r["excluded"]; zero += (not r["excluded"] and r["fit"] == 0)
                tc = {EN2CN[e]: TIER_CN[v] for e, v in c["tiers"].items()}
                rk, zf, xx = M.recommend3(tc, {EN2CN[e]: v for e, v in c[dk].items()}, {"p": comp})
                ex2 += len(xx); zero2 += len(zf)
            s = pv[key]
            if not (s["counts"]["unseen"] == s["counts"]["excluded"] + s["counts"]["zero_fit"]
                    and s["counts"]["excluded"] == ex == ex2 and s["counts"]["zero_fit"] == zero == zero2
                    and s["customers"] == n):
                bad.append((name, key))
    el = time.perf_counter() - t0
    L, P = build()
    r = compute_product(L, dict(P["珍珠檀木吊坠"], keep=["木", "火", "金"]))
    pv = design_preview(r["composition"], people, untruncated=r["untruncated"])
    METRICS["Q3"] = {"table": table, "people": len(people), "seconds_per_product": el / len(prods),
                     "truncation": {"after": pv["natal"]["unseen"], "before": pv["untruncated"]["natal"]["unseen"]},
                     "cause_example": design_preview(prods["南红手串"], people)["natal"]["cause"]}
    report(f"Q3 设计预检新口径：{len(prods)} 件 × {len(people)} 人，看不到 = 排除 + 零符合；"
           "与逐人 evaluate() 及引擎分组推荐 recommend3() 的统计完全一致（本命、当期）", not bad, bad)


# ---------------------------------------------------------------- Q4
def q4(report):
    cm = ColorModel()
    base = [X((165, 35, 30)), X((167, 37, 31))]
    same = spot_check(cm, base, [X((166, 36, 30)), X((164, 35, 31))])
    diff = spot_check(cm, base, [X((200, 40, 30))])          # 更亮更艳的一批
    dark = spot_check(cm, base, [X((120, 28, 25))])          # 明显更暗的一批
    L = Library(); o = cm.composition(base, ["红"]); L.add_color("南红-2611", o["composition"], o["filled"])
    snap = copy.deepcopy(L.color)
    spot_check(cm, base, [X((200, 40, 30))])
    try:
        L.add_color("南红-2611", o["composition"], o["filled"]); msg = None
    except ValueError as e:
        msg = str(e)
    ok = (not same["suggest_new_swatch"] and diff["suggest_new_swatch"] and dark["suggest_new_swatch"]
          and same["threshold"] == 5.0 and L.color == snap and msg == "色号建立后不可修改")
    METRICS["Q4"] = {"same": same["max_delta_e"], "brighter": diff["max_delta_e"], "darker": dark["max_delta_e"], "msg": msg}
    report(f"Q4 抽检：同色批次 ΔE {same['max_delta_e']:.2f} 不提示，亮批 {diff['max_delta_e']:.2f}、"
           f"暗批 {dark['max_delta_e']:.2f} 提示建议新建；色号库不变、不可修改", ok, METRICS["Q4"])


# ---------------------------------------------------------------- Q5
def q5(report):
    g = json.load(open(os.path.join(HERE, "golden_products_v1.0.1.json"), encoding="utf-8"))["cases"]
    L, _ = build(); people = population(); rng = random.Random(5); bad = []; times = []
    for c in [c for c in g if "error" not in c["v101"]][:600]:
        p = rng.choice(people); dem = p["current_demand"] or p["natal_demand"]
        t0 = time.perf_counter(); r = live_panel(L, c["spec"], p["tiers"], dem, PASS); times.append(time.perf_counter() - t0)
        comp, ev = recompute(L, c["spec"], p["tiers"], dem)
        passes = ev["ji_load"] <= 10 and ev["fit"] >= 60 and not ev["excluded"]
        if r["composition"] != comp or r["evaluate"] != ev or r["passes"] != passes or not r["complete"]:
            bad.append(c["name"])
    # 空位：不计入、标记未完成、不达标
    d = copy.deepcopy(g[0]["spec"]); d["parts"][1]["component"] = None
    p = people[0]; r = live_panel(L, d, p["tiers"], p["natal_demand"], PASS)
    comp, ev = recompute(L, d, p["tiers"], p["natal_demand"])
    ok_empty = (not r["complete"] and r["empty_slots"] == [d["parts"][1].get("slot") or "部件2"]
                and r["composition"] == comp and r["evaluate"] == ev and r["passes"] is False)
    allempty = live_panel(L, {"parts": [dict(d["parts"][0], component=None)]}, p["tiers"], p["natal_demand"], PASS)
    ok_err = allempty["error"] is not None and allempty["composition"] is None
    METRICS["Q5"] = {"calls": len(times), "mean_ms": 1000 * sum(times) / len(times), "max_ms": 1000 * max(times)}
    report(f"Q5 实时面板：600 次与\"七步计算＋evaluate()\"逐项一致；空位不计入、标为未完成且不达标；"
           f"平均 {METRICS['Q5']['mean_ms']:.2f} ms、最慢 {METRICS['Q5']['max_ms']:.2f} ms（目标 100 ms）",
           not bad and ok_empty and ok_err and METRICS["Q5"]["max_ms"] < 100, bad[:5])


# ---------------------------------------------------------------- Q6
def q6_preset(L):
    L.set_preset("三位手串", [{"slot": "主珠", "share": 80, "dims": {"颜色": 90, "造型": 10}},
                           {"slot": "隔珠", "share": 12, "dims": {"颜色": 100}},
                           {"slot": "扣", "share": 8, "dims": {"材质": 100}}])


def q6(report):
    L, _ = build_big(); q6_preset(L); people = population()
    beads = sorted(p for p in L.component if p.endswith("·无石"))
    avail = beads[::2] + ["银扣", "铜扣", "木扣", "南红珠"]          # 一半珠子有货；"南红珠"（带石）有货但维度另算
    issues = []; n_cases = 0; pair_cases = []; times = []
    for k, person in enumerate(people[:60]):
        tiers, dem = person["tiers"], person["natal_demand"]
        parts, _ = L.apply_preset("三位手串", {"主珠": beads[k % len(beads)], "隔珠": beads[(k * 7 + 3) % len(beads)],
                                            "扣": ["银扣", "木扣"][k % 2]})
        design = {"parts": parts}
        t0 = time.perf_counter(); s = swap_suggestions(L, design, tiers, dem, avail, PASS, n=50); times.append(time.perf_counter() - t0)
        s2 = swap_suggestions(L, design, tiers, dem, list(reversed(avail)), PASS, n=50)
        n_cases += 1
        if json.dumps(s, ensure_ascii=False, sort_keys=True) != json.dumps(s2, ensure_ascii=False, sort_keys=True):
            issues.append(("不确定", k))
        keys = [(not x["passes"], -x["fit"], x["ji_load"]) for x in s["suggestions"]]
        if keys != sorted(keys):
            issues.append(("排序", k))
        base = s["baseline"]["evaluate"]
        for x in s["suggestions"]:
            d = copy.deepcopy(design)
            for ch in x["changes"]:
                if ch["to"] not in avail: issues.append(("不可用配件", k))
                i = [p["slot"] for p in d["parts"]].index(ch["slot"])
                if not L.component_fits(ch["to"], d["parts"][i]["dims"]): issues.append(("维度不吻合", k))
                d["parts"][i]["component"] = ch["to"]; d["parts"][i]["color_keep"] = None
            comp, ev = recompute(L, d, tiers, dem)
            if (ev["fit"], ev["ji_load"]) != (x["fit"], x["ji_load"]) or x["fit_delta"] != round(ev["fit"] - base["fit"], 2) \
                    or x["ji_delta"] != round(ev["ji_load"] - base["ji_load"], 2):
                issues.append(("数值", k))
            if not (x["passes"] or x["fit_delta"] > 0 or x["ji_delta"] < 0):
                issues.append(("无改进", k))
        singles_pass = any(x["passes"] and len(x["changes"]) == 1 for x in s["suggestions"])
        if s["search"]["pair_mode"] != "off" and singles_pass:
            issues.append(("不该启用两位替换", k))
        if s["search"]["pair_mode"] != "off" and any(x["passes"] for x in s["suggestions"]):
            pair_cases.append(k)
    # 剪枝：把组合上限调小，必须改用每位前 pair_top 名，且结果仍确定
    person = people[pair_cases[0]] if pair_cases else people[0]
    parts, _ = L.apply_preset("三位手串", {"主珠": beads[0], "隔珠": beads[1], "扣": "银扣"})
    pr = swap_suggestions(L, {"parts": parts}, person["tiers"], person["natal_demand"], avail, PASS, pairs="on", pair_limit=10, pair_top=3)
    pr2 = swap_suggestions(L, {"parts": parts}, person["tiers"], person["natal_demand"], avail, PASS, pairs="on", pair_limit=10, pair_top=3)
    ok_prune = pr["search"]["pair_mode"] == "pruned" and pr["search"]["pair_tried"] <= 3 * 3 * 3 and pr == pr2
    METRICS["Q6"] = {"cases": n_cases, "pair_cases_with_pass": len(pair_cases), "mean_ms": 1000 * sum(times) / len(times),
                     "max_ms": 1000 * max(times), "issues": issues[:10]}
    report(f"Q6 替换建议：{n_cases} 个案例按约定排序、重复与打乱输入结果相同、只用可用配件且维度吻合、"
           f"数值与独立重算一致；{len(pair_cases)} 例由两位同时替换找到达标方案；剪枝确定"
           f"（平均 {METRICS['Q6']['mean_ms']:.0f} ms、最慢 {METRICS['Q6']['max_ms']:.0f} ms）",
           not issues and ok_prune and pair_cases, issues[:5])


# ---------------------------------------------------------------- Q7 / Q8
def q7(report):
    L, _ = build_big(); people = population()
    r = auto_schemes(L, ["单石手串"], people[0]["tiers"], people[0]["natal_demand"], ["银扣"], PASS, k=3)
    ok = r["enabled"] is False and r["status"] == "not_enabled" and r["schemes"] == [] and STYLE_RULES == []
    sch = [{"scheme_id": f"S{i}", "evaluate": {"fit": f, "yong_share": y, "ji_load": j}}
           for i, (f, y, j) in enumerate([(70, 50, 3), (82, 40, 5), (82, 60, 5), (82, 60, 2), (82, 60, 2)])]
    dflt = [s["scheme_id"] for s in rank_schemes(sch)]
    ok = ok and dflt == ["S3", "S4", "S2", "S1", "S0"]
    ok = ok and [s["scheme_id"] for s in rank_schemes(sch, ranker=lambda ss: [s["scheme_id"] for s in ss][::-1])] == ["S4", "S3", "S2", "S1", "S0"]
    try:
        rank_schemes(sch, ranker=lambda ss: ["S0"]); ok = False
    except ValueError:
        pass
    # 预设部件位约束：可存储、格式受检、不影响计算
    L.set_preset("约束版", [{"slot": "主珠", "share": 85, "dims": {"颜色": 60, "材质": 30, "造型": 10},
                          "quantity_range": [14, 22], "size_range_mm": [6, 10]},
                         {"slot": "扣", "share": 15, "dims": {"材质": 100}}])
    a, _ = L.apply_preset("约束版", {"主珠": "南红珠", "扣": "银扣"}); b, _ = L.apply_preset("单石手串", {"主珠": "南红珠", "扣": "银扣"})
    ok = ok and compute_product(L, {"parts": a})["composition"] == compute_product(L, {"parts": b})["composition"]
    ok = ok and L.preset["约束版"]["slots"][0]["quantity_range"] == [14, 22]
    try:
        L.set_preset("坏约束", [{"slot": "主珠", "share": 1, "dims": {"颜色": 1}, "quantity_range": [10, 5]}]); ok = False
    except ValueError:
        pass
    report("Q7 自动方案（预留）：返回\"未启用\"不抛错；审美规则表为空；排序接口默认按符合度、外部排序只能改次序；"
           "预设部件位的数量与尺寸约束可存储、受检、不影响计算", ok)


def q8(report):
    L, _ = build_big()
    r = feasibility_check(L, ["银扣"], population()[:10], PASS, ["单石手串"])
    report("Q8 及格线可行性预检（预留）：返回\"未启用\"不抛错", r["enabled"] is False and r["status"] == "not_enabled")


# ---------------------------------------------------------------- Q9
def q9(report):
    ex = {
        "手串A（18×8mm 主珠＋2×12mm 顶珠＋10×6mm 银扣）": [
            {"slot": "主珠", "quantity": 18, "shape": "round", "diameter_mm": 8},
            {"slot": "顶珠", "quantity": 2, "shape": "round", "diameter_mm": 12},
            {"slot": "扣", "quantity": 1, "shape": "flat", "length_mm": 10, "width_mm": 6}],
        "手串B（4mm 海蓝宝＋8mm 南红各 1 颗）": [
            {"slot": "海蓝宝", "quantity": 1, "shape": "round", "diameter_mm": 4},
            {"slot": "南红", "quantity": 1, "shape": "round", "diameter_mm": 8}],
        "手串C（两组同尺寸同数量的珠＋1 颗 14mm 佛头＋2 片 8×8mm 隔片）": [
            {"slot": "珠甲", "quantity": 54, "shape": "round", "diameter_mm": 6},
            {"slot": "珠乙", "quantity": 54, "shape": "round", "diameter_mm": 6},
            {"slot": "佛头", "quantity": 1, "shape": "round", "diameter_mm": 14},
            {"slot": "隔片", "quantity": 2, "shape": "flat", "length_mm": 8, "width_mm": 8}],
    }
    out, ok = {}, True
    for name, items in ex.items():
        for basis in ("area", "count"):
            r = share_prefill(items, basis); out[(name, basis)] = r["display"]
            ok = ok and abs(sum(r["shares"].values()) - 100) < 1e-9 and not r["needs_manual"]
    rc = share_prefill(ex["手串C（两组同尺寸同数量的珠＋1 颗 14mm 佛头＋2 片 8×8mm 隔片）"], "area")["shares"]
    ok = ok and rc["珠甲"] == rc["珠乙"]
    pend = [{"slot": "珍珠", "quantity": 1, "shape": "round", "diameter_mm": 8},
            {"slot": "檀木雕", "quantity": 1, "shape": "flat"},                       # 物料规格无尺寸
            {"slot": "链", "quantity": 1, "shape": "flat"}]
    r1 = share_prefill(pend, "area")
    ok = ok and r1["needs_manual"] == ["檀木雕", "链"] and r1["shares"] == {}
    r2 = share_prefill(pend, "area", fixed={"檀木雕": 30, "链": 10})
    ok = ok and all(abs(r2["shares"][k] - v) < 1e-9 for k, v in {"珍珠": 60.0, "檀木雕": 30.0, "链": 10.0}.items())
    out[("吊坠（檀木雕手填 30、链手填 10）", "area")] = r2["display"]
    L, P = build(); spec = copy.deepcopy(P["南红手串"]); spec["share_basis"] = "area"
    r = compute_product(L, spec)
    ok = ok and r["record"]["占比依据"] == "area" and r["composition"] == compute_product(L, P["南红手串"])["composition"]
    try:
        compute_product(L, dict(spec, share_basis="volume")); ok = False
    except ValueError:
        pass
    METRICS["Q9"] = {f"{k[0]}｜{'面积' if k[1] == 'area' else '颗数'}": v for k, v in out.items()}
    report("Q9 部件占比预填：合计 100；同尺寸同数量占比相同；缺尺寸时要求先手填、手填值保持不变；"
           "占比依据只作记录、不影响构成", ok, METRICS["Q9"])


# ---------------------------------------------------------------- Q10
def q10(report):
    L, P = build(); cm = ColorModel(); people = population()
    for cid, rgb, lay in [("青釉-T", (150, 180, 160), ["绿", "白"]), ("窑变红-T", (150, 40, 35), ["红"]),
                          ("窑变蓝斑-T", (60, 80, 130), ["蓝"])]:
        o = cm.composition([X(rgb)], lay); L.add_color(cid, o["composition"], o["filled"])
    L.set_tag("瓷土", "材质", {"土": 100})
    # 做法一：整件作品一个配件（向作坊整件采购的成品），一个部件下挂多个维度
    L.set_component("青釉杯", "青釉杯", {"颜色": [("青釉-T", 1)], "材质": [("瓷土", 1)], "工艺": [("窑烧", 1)]})
    one = {"parts": [{"slot": "杯", "component": "青釉杯", "share": 100, "dims": {"颜色": 40, "材质": 30, "工艺": 30},
                      "material": "青釉杯-280ml", "quantity": 1}]}
    # 做法二：釉与胎拆成两个部件
    L.set_component("青釉层", "青釉层", {"颜色": [("青釉-T", 1)]})
    L.set_component("瓷胎", "瓷胎", {"材质": [("瓷土", 1)], "工艺": [("窑烧", 1)]})
    two = {"parts": [{"slot": "釉", "component": "青釉层", "share": 40, "dims": {"颜色": 100}},
                     {"slot": "胎", "component": "瓷胎", "share": 60, "dims": {"材质": 50, "工艺": 50}}]}
    a, b = compute_product(L, one), compute_product(L, two)
    same = all(abs(a["full"][e] - b["full"][e]) < 1e-9 for e in E)
    # 窑变釉：颜色维度挂两个色号，人工分配比例
    L.set_component("窑变瓶", "窑变瓶", {"颜色": [("窑变红-T", 70), ("窑变蓝斑-T", 30)], "材质": [("陶土", 1)],
                                       "工艺": [("窑烧", 1)]})
    vase = compute_product(L, {"parts": [{"slot": "瓶", "component": "窑变瓶", "share": 100,
                                         "dims": {"颜色": 60, "材质": 20, "工艺": 20}}]})
    vase_nocraft = compute_product(L, {"parts": [{"slot": "瓶", "component": "窑变瓶", "share": 100,
                                                 "dims": {"颜色": 100}}]})
    pv = {n: design_preview(r["composition"], people)["natal"]["unseen"]
          for n, r in [("青釉杯（颜色40/瓷土30/窑烧30）", a), ("窑变瓶（颜色60/陶土20/窑烧20）", vase),
                       ("窑变瓶（只计颜色）", vase_nocraft)]}
    bom = bill_of_materials(one)["items"]
    METRICS["Q10"] = {"cup": a["composition"], "vase": vase["composition"], "vase_color_only": vase_nocraft["composition"],
                      "unseen_natal": pv, "bom": bom}
    report("Q10 陶瓷：整件一个配件与釉胎两部件两种做法结果相同；窑变釉以多色号表达；用料清单可用；"
           "流程无需修改计算", same and bom == [{"component": "青釉杯", "material": "青釉杯-280ml", "quantity": 1}],
           METRICS["Q10"])


def run(report):
    for f in (q1, q2, q3, q4, q5, q6, q7, q8, q9, q10):
        f(report)
