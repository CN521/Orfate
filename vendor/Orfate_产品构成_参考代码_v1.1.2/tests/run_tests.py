"""运行全部验证：python -m tests.run_tests（在包根目录执行）
原有 17 项（颜色构成 C1–C6、产品构成 P1–P11）＋ v1.1.0 升级验证 Q1–Q10。Q 系列需要需求引擎 v1.3.0 参考代码。"""
import sys, os, json, warnings
warnings.filterwarnings("ignore")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests import test_color, test_product, test_upgrade
results = []
def report(name, ok, detail=None):
    results.append(bool(ok)); print(("通过  " if ok else "失败  ") + name + ("" if ok or detail is None else f"  {detail}"))
print("== 颜色构成 =="); test_color.run(report)
print("== 产品构成 =="); test_product.run(report)
print("== v1.1.0 升级（Q1–Q10）=="); test_upgrade.run(report)
print(f"\n共 {len(results)} 项，通过 {sum(results)} 项，失败 {len(results) - sum(results)} 项")
if "--metrics" in sys.argv:
    json.dump(test_upgrade.METRICS, open(sys.argv[sys.argv.index("--metrics") + 1], "w", encoding="utf-8"),
              ensure_ascii=False, indent=1, default=str)
sys.exit(0 if all(results) else 1)
