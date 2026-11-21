"""用 v1.0.1 参考代码生成回归基准 tests/golden_products_v1.0.1.json（Q1 用）

运行：python validation/make_golden_v101.py <v1.0.1 参考代码目录>
内容：v1.0.1 验证用库（tests/test_product.build）上的 7 件命名产品，以及 3000 件随机产品
（随机配件、维度、比例、颜色截断、方向、产品层截断；种子 20261115），逐件记录 v1.0.1 的
composition（存储值）、full（全精度）、untruncated、基础构成。拒算的产品记录报错文字。
"""
import json, os, random, sys, warnings
warnings.filterwarnings("ignore")
OLD = os.path.abspath(sys.argv[1])
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, OLD)
import orfate_composition as oc
assert oc.__version__ == "1.0.1", oc.__version__
from tests.test_product import build

E = ("木", "火", "土", "金", "水")
L, P = build()


def res(spec):
    try:
        r = oc.compute_product(L, spec)
    except ValueError as e:
        return {"error": str(e)}
    return {"composition": r["composition"], "full": r["full"], "untruncated": r["untruncated"],
            "base": r["info"]["基础构成"]}


cases = [{"name": n, "spec": p} for n, p in P.items()]
rng = random.Random(20261115); pids = sorted(L.component)
for k in range(3000):
    parts = []
    for _ in range(rng.randint(1, 4)):
        p = rng.choice(pids); dl = sorted(L.component[p]["dims"])
        ds = rng.sample(dl, rng.randint(1, len(dl)))
        q = {"component": p, "share": rng.uniform(1, 100), "include": rng.random() > 0.1,
             "dims": {d: rng.uniform(1, 10) for d in ds}}
        if "颜色" in ds and rng.random() < 0.4: q["color_keep"] = rng.sample(E, rng.randint(1, 5))
        parts.append(q)
    spec = {"parts": parts}
    if rng.random() < 0.3: spec["direction"] = [rng.choice(E), rng.uniform(0, 50)]
    if rng.random() < 0.3: spec["keep"] = rng.sample(E, rng.randint(1, 5))
    cases.append({"name": f"随机{k + 1}", "spec": spec})
for c in cases:
    c["v101"] = res(c["spec"])
out = os.path.join(HERE, "tests", "golden_products_v1.0.1.json")
json.dump({"note": "v1.0.1 参考代码对同一批产品的计算结果；Q1 回归基准", "cases": cases},
          open(out, "w", encoding="utf-8"), ensure_ascii=False)
print(len(cases), "件；拒算", sum("error" in c["v101"] for c in cases), "件 →", out)
