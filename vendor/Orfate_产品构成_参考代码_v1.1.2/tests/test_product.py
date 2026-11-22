import copy, random
from orfate_composition import ColorModel, Library, compute_product, round2, truncate, default_color_keep, stale_refs
from orfate_composition.preview import ji_load
from tests.materials import MATERIALS, X
E = ("木", "火", "土", "金", "水")


def build():
    cm = ColorModel(); L = Library(); M = {n: (rgb, lay) for n, rgb, lay in MATERIALS}
    from orfate_composition.color import COLOR_TO_ELEMENT
    for cid, n in [("南红-2611", "南红"), ("白玉-2611", "白玉"), ("孔雀石-2611", "孔雀石"), ("淡粉珍珠-2611", "淡粉珍珠"),
                   ("檀木-2611", "檀木"), ("绿松石底-2611", "蒂芙尼蓝"), ("铁线-2611", "铁线"), ("白釉-2611", "白釉")]:
        rgb, lay = M[n]; o = cm.composition([X(rgb)], lay)
        L.add_color(cid, o["composition"], o["filled"])
    for tid, dim, comp in [("石", "材质", {"土": 100}), ("银", "材质", {"金": 100}), ("檀木", "材质", {"木": 100}),
                           ("珍珠质", "材质", {"水": 60, "金": 40}), ("陶土", "材质", {"土": 100}), ("海", "来源", {"水": 100}),
                           ("窑烧", "工艺", {"火": 100}), ("圆", "造型", {"金": 100}), ("叶", "造型", {"木": 100}),
                           ("火焰水纹", "造型", {"火": 60, "水": 40})]:
        L.set_tag(tid, dim, comp)
    L.set_component("南红珠", "南红珠", {"颜色": [("南红-2611", 1)], "材质": [("石", 1)], "造型": [("圆", 1)]})
    L.set_component("白玉珠", "白玉珠", {"颜色": [("白玉-2611", 1)], "材质": [("石", 1)], "造型": [("圆", 1)]})
    L.set_component("孔雀石珠", "孔雀石珠", {"颜色": [("孔雀石-2611", 1)], "材质": [("石", 1)], "造型": [("圆", 1)]})
    L.set_component("银扣", "银扣", {"材质": [("银", 1)]})
    L.set_component("淡粉珍珠", "淡粉珍珠", {"颜色": [("淡粉珍珠-2611", 1)], "材质": [("珍珠质", 1)], "来源": [("海", 1)], "造型": [("圆", 1)]})
    L.set_component("檀木雕", "檀木小雕塑", {"颜色": [("檀木-2611", 1)], "材质": [("檀木", 1)], "造型": [("叶", 1)]})
    L.set_component("银链", "银链", {"材质": [("银", 1)]})
    L.set_component("绿松石珠", "绿松石珠", {"颜色": [("绿松石底-2611", 80), ("铁线-2611", 20)], "材质": [("石", 1)]})
    L.set_component("陶瓷杯身", "陶瓷杯身", {"颜色": [("白釉-2611", 1)], "材质": [("陶土", 1)], "工艺": [("窑烧", 1)], "造型": [("火焰水纹", 1)]})
    L.set_preset("单石手串", [{"slot": "主珠", "share": 85, "dims": {"颜色": 60, "材质": 30, "造型": 10}},
                           {"slot": "扣", "share": 15, "dims": {"材质": 100}}])
    P = {}
    for name, bead in [("南红手串", "南红珠"), ("和田玉手串", "白玉珠"), ("孔雀石手串", "孔雀石珠")]:
        parts, rec = L.apply_preset("单石手串", {"主珠": bead, "扣": "银扣"}); P[name] = {"parts": parts, "preset_record": rec}
    P["珍珠檀木吊坠"] = {"parts": [
        {"component": "淡粉珍珠", "share": 40, "include": True, "dims": {"颜色": 70, "来源": 30}},
        {"component": "银链", "share": 20, "include": False, "dims": {"材质": 100}},
        {"component": "檀木雕", "share": 40, "include": True, "dims": {"材质": 50, "造型": 50}}]}
    P["绿松石手串"] = {"parts": [{"component": "绿松石珠", "share": 100, "include": True, "dims": {"颜色": 100}}]}
    P["火纹陶瓷杯"] = {"parts": [{"component": "陶瓷杯身", "share": 100, "include": True, "dims": {"颜色": 40, "材质": 30, "工艺": 30}}]}
    P["南红手串-材质重"] = {"parts": [{"component": "南红珠", "share": 100, "include": True, "dims": {"颜色": 40, "材质": 40, "造型": 20}}]}
    return L, P


def run(report):
    L, P = build()
    R = {n: compute_product(L, p) for n, p in P.items()}
    report("P1 合计 100.00、非负、舍入误差 ≤ 0.01",
           all(abs(sum(r["composition"].values()) - 100) < 1e-9 and min(r["composition"].values()) >= 0
               and all(abs(r["composition"][e] - r["full"][e]) <= 0.01 for e in E) for r in R.values()))
    c = L.color["南红-2611"]["comp"]; t = truncate(c, default_color_keep(c, ["火"]))
    bead = {e: (60 * t[e] + 30 * (100 if e == "土" else 0) + 10 * (100 if e == "金" else 0)) / 100 for e in E}
    hand = {e: (85 * bead[e] + 15 * (100 if e == "金" else 0)) / 100 for e in E}
    report("P2 南红手串手算一致", all(abs(hand[e] - R["南红手串"]["full"][e]) < 1e-9 for e in E),
           R["南红手串"]["composition"])
    a = compute_product(L, {"parts": [{"component": "淡粉珍珠", "share": 1, "dims": {"颜色": 1, "材质": 1}}]})["full"]
    b = compute_product(L, {"parts": [{"component": "淡粉珍珠", "share": 1, "dims": {"颜色": 1, "材质": 1, "造型": 1}}]})["full"]
    report("P3 维度启用生效", any(abs(a[e] - b[e]) > 1 for e in E))
    bc, ic = L.color["绿松石底-2611"]["comp"], L.color["铁线-2611"]["comp"]
    mix = {e: 0.8 * bc[e] + 0.2 * ic[e] for e in E}
    exp = truncate(mix, default_color_keep(mix, L.filled_of("绿松石珠")))
    report("P4 多色号按比例＋默认截断", all(abs(R["绿松石手串"]["full"][e] - exp[e]) < 1e-9 for e in E))
    on = copy.deepcopy(P["珍珠檀木吊坠"]); on["parts"][1]["include"] = True
    report("P5 计入开关生效", any(abs(compute_product(L, on)["full"][e] - R["珍珠檀木吊坠"]["full"][e]) > 0.5 for e in E))
    before = R["南红手串"]["composition"]
    L.set_preset("单石手串", [{"slot": "主珠", "share": 90, "dims": {"颜色": 80, "材质": 20}},
                           {"slot": "扣", "share": 10, "dims": {"材质": 100}}])
    report("P6 预设：调用即复制、来源记录、不吻合拒绝",
           compute_product(L, P["南红手串"])["composition"] == before
           and P["南红手串"]["preset_record"] == {"预设": "单石手串", "预设版本": 1}
           and not L.preset_fits("单石手串", {"主珠": "银扣", "扣": "银扣"}))
    base = R["南红手串-材质重"]["info"]["基础构成"]
    d15 = compute_product(L, dict(P["南红手串-材质重"], direction=("火", 15)))
    mn = d15["info"]["最低所需占比"]
    ok = all(abs(d15["full"][e] - (0.85 * base[e] + (15 if e == "火" else 0))) < 1e-9 for e in E)
    o = compute_product(L, dict(P["南红手串-材质重"], direction=("火", mn + 0.01)))["full"]
    o2 = compute_product(L, dict(P["南红手串-材质重"], direction=("火", mn - 0.5)))["full"]
    ok = ok and max(o, key=o.get) == "火" and max(o2, key=o2.get) != "火"
    ok = ok and "提示" in compute_product(L, dict(P["南红手串-材质重"], direction=("火", 40)))["info"]
    report("P7 方向定义：公式、最低所需占比、超 30 提示", ok, f"最低所需占比 {mn:.2f}%")
    nh = L.color["南红-2611"]["comp"]
    ok = set(default_color_keep(nh, ["火"])) == {"火", "水"}
    ok = ok and compute_product(L, {"parts": [{"component": "南红珠", "share": 1, "dims": {"颜色": 1}, "color_keep": ["火"]}]})["composition"]["火"] == 100.0
    pk = compute_product(L, dict(P["珍珠檀木吊坠"], keep=["木", "火", "金"]))
    ok = ok and pk["composition"]["水"] == 0 and abs(pk["full"]["木"] / pk["full"]["火"] - pk["untruncated"]["木"] / pk["untruncated"]["火"]) < 1e-9
    ok = ok and L.color["南红-2611"]["comp"]["土"] > 0
    try:
        compute_product(L, dict(P["南红手串"], keep=["木"])); ok = False
    except ValueError:
        pass
    report("P8 截断：默认规则、保留 1 行、比例不变、不影响库、全 0 拒绝", ok)
    tier = {"木": "喜", "火": "用", "土": "闲", "金": "仇", "水": "忌"}
    edge = round2({"木": 40, "火": 39.996, "土": 0, "金": 0, "水": 20.004})
    report("P9 存储值即匹配值（舍入边界）", abs(sum(edge.values()) - 100) < 1e-9 and edge["水"] == 20.0 and ji_load(tier, edge) <= 20)
    L.set_tag("珍珠质", "材质", {"水": 70, "金": 30})
    ok = stale_refs(L, R["珍珠檀木吊坠"]["record"]) == [] and stale_refs(L, R["南红手串"]["record"]) == []
    L.set_tag("石", "材质", {"土": 100}, basis="补写依据")
    ok = ok and any(s["引用"] == "石" for s in stale_refs(L, R["南红手串"]["record"]))
    try:
        L.add_color("南红-2611", nh, ["火"]); ok = False
    except ValueError:
        pass
    report("P10 变更传播与色号不可覆盖", ok)
    rng = random.Random(3); pids = list(L.component); bad = []; rej = 0
    for _ in range(3000):
        parts = []
        for _ in range(rng.randint(1, 4)):
            p = rng.choice(pids); ds = rng.sample(list(L.component[p]["dims"]), rng.randint(1, len(L.component[p]["dims"])))
            q = {"component": p, "share": rng.uniform(1, 100), "include": True, "dims": {d: rng.uniform(1, 10) for d in ds}}
            if "颜色" in ds and rng.random() < 0.5: q["color_keep"] = rng.sample(E, rng.randint(1, 5))
            parts.append(q)
        pr = {"parts": parts}
        if rng.random() < 0.3: pr["direction"] = (rng.choice(E), rng.uniform(0, 50))
        if rng.random() < 0.3: pr["keep"] = rng.sample(E, rng.randint(1, 5))
        try:
            r = compute_product(L, pr)
        except ValueError:
            rej += 1; continue
        st = r["composition"]
        if abs(sum(st.values()) - 100) > 1e-9 or min(st.values()) < 0: bad.append("合计/非负")
        if pr.get("keep") and any(st[e] != 0 for e in E if e not in pr["keep"]): bad.append("截断外非零")
        if pr.get("direction") and not pr.get("keep"):
            d, x = pr["direction"]
            if x >= r["info"]["最低所需占比"] + 1e-6 and max(r["full"], key=r["full"].get) != d: bad.append("方向")
    report(f"P11 模糊测试 3000 件（拦截 {rej} 次：保留行全为 0）", not bad, sorted(set(bad)))
