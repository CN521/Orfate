import json, os, random
import numpy as np
from orfate_composition import ColorModel, COLOR_TO_ELEMENT
from tests.materials import MATERIALS, X
E = ("木", "火", "土", "金", "水")
HERE = os.path.dirname(os.path.abspath(__file__))


def run(report):
    cm = ColorModel()
    gold = json.load(open(os.path.join(HERE, "golden_colors_v1.json"), encoding="utf-8"))
    # C1 典型材料回归
    bad = [n for n, rgb, L in MATERIALS
           if any(abs(cm.composition([X(rgb)], L)["composition"][e] - gold[n][e]) > 1e-6 for e in E)]
    report("C1 典型材料回归（21 种）", not bad, bad)
    # C2 多样本：同一样本两次 = 一次
    a = cm.composition([X((165, 35, 30))], ["红"])["composition"]
    b = cm.composition([X((165, 35, 30))] * 2, ["红"])["composition"]
    report("C2 多样本取平均", all(abs(a[e] - b[e]) < 1e-9 for e in E))
    # C3 色差大提醒
    f1 = cm.composition([X((165, 35, 30)), X((168, 38, 32))], ["红"])["flags"]
    f2 = cm.composition([X((165, 35, 30)), X((200, 120, 90))], ["红"])["flags"]
    report("C3 色差大提醒", not any("色差大" in f for f in f1) and any("色差大" in f for f in f2))
    # C4 未填写的成分不放大（只填红时，水/土/金之比 = 原始比）
    o = cm.composition([X((165, 35, 30))], ["红"])
    report("C4 未填写成分按原始比例", abs(o["composition"]["水"] / o["composition"]["土"] - o["six"]["黑"] / o["six"]["黄"]) < 1e-9)
    # C5 全色域不变量
    rng = np.random.default_rng(7); rr = random.Random(7); viol = []; n = 0
    for _ in range(3000):
        H = rng.uniform(0, 400); J = rng.uniform(5, 98); mx = float(cm.cam.max_M(H, J))
        if mx < 1: continue
        Xs = cm.cam.to_XYZ(J, rng.uniform(0.02, 0.95) * mx, H)[0]
        info = cm.components(Xs)
        avail = [k for k, v in info["six"].items() if v > 1e-6]
        L = rr.sample(avail, rr.randint(1, min(3, len(avail))))
        o = cm.composition([Xs], L); p = o["composition"]; n += 1
        order = list(dict.fromkeys(COLOR_TO_ELEMENT[c] for c in L))
        rs = [d["r"] for d in o["layers"]]
        if abs(sum(p.values()) - 100) > 1e-6: viol.append("合计")
        if min(p.values()) < 0: viol.append("负值")
        if any(p[order[0]] - p[e] < 0.01 - 1e-9 for e in E if e != order[0]): viol.append("第一层未领先")
        if any(p[a] - p[b] < 0.01 - 1e-9 for a, b in zip(order, order[1:])): viol.append("层序")
        if any(r < 1 or r >= 5 for r in rs) or any(b_ > a_ for a_, b_ in zip(rs, rs[1:])): viol.append("r")
    report(f"C5 全色域不变量（{n} 色）", not viol, sorted(set(viol)))
    # C6 输入校验
    try:
        cm.composition([X((165, 35, 30))], ["紫"]); ok = False
    except ValueError:
        ok = True
    report("C6 非基本色拒绝", ok)
