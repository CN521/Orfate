"""与需求引擎 v1.3.0 的对接（产品构成参考代码 v1.1.2）

匹配相关的计算（符合度、忌神负荷、是否排除）一律调用引擎，不在本包内另写一套：
  - evaluate(tiers, demand, composition)：引擎 api.evaluate_en() 的直接转发，英文键名
  - ji_load(tier_cn, comp_cn)：引擎 match.ji_load() 的直接转发，汉字键名（保留 v1.0.1 的 preview.ji_load 接口）

引擎目录的查找顺序：
  1. 环境变量 ORFATE_ENGINE_DIR
  2. 与本包根目录并列的 "Orfate_五行需求引擎_参考代码_v1.3.0"
引擎版本必须为 1.3.0，否则报错。
"""
from __future__ import annotations
import os, sys

ENGINE_VERSION_REQUIRED = "1.3.0"
_PKG_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_DEFAULT_DIR = os.path.join(os.path.dirname(_PKG_ROOT), "Orfate_五行需求引擎_参考代码_v1.3.0")
_api = _match = None


def engine_dir():
    d = os.environ.get("ORFATE_ENGINE_DIR") or _DEFAULT_DIR
    if not os.path.isfile(os.path.join(d, "api.py")):
        raise RuntimeError(f"找不到需求引擎 v1.3.0 参考代码（{d}）。请设置环境变量 ORFATE_ENGINE_DIR，"
                           "或把引擎目录放在本包旁边。")
    return d


def _load():
    global _api, _match
    if _api is None:
        d = engine_dir()
        if d not in sys.path:
            sys.path.insert(0, d)
        import api as _a, match as _m          # 引擎为平铺模块
        if getattr(_a, "VERSION", None) != ENGINE_VERSION_REQUIRED:
            raise RuntimeError(f"需求引擎版本为 {getattr(_a, 'VERSION', '?')}，须为 {ENGINE_VERSION_REQUIRED}")
        _api, _match = _a, _m
    return _api, _match


def evaluate(tiers, demand, composition):
    """单件评估。tiers：排除用喜忌档 {wood: yong|xi|xian|chou|ji, ...}；demand、composition：英文键五行构成。
    返回 fit, ji_load, yong_share, excluded, diff, forbidden_hits（与引擎 evaluate_en 完全相同）"""
    return _load()[0].evaluate_en(tiers, demand, composition)


def ji_load(tier_cn, comp_cn):
    return _load()[1].ji_load(tier_cn, comp_cn)


def threshold():
    """引擎的排除阈值 T（只读，用于报告；排除判断以 evaluate() 返回的 excluded 为准）"""
    return _load()[1].T_EXCLUDE


def version():
    return _load()[0].VERSION
