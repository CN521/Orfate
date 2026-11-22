"""回归基准的比较口径（产品构成规范 v1.1.3 第十八节）

golden 由 v1.0.1 在某一浮点内核上生成。不同 CPU 的 SIMD 分派（如有无 AVX-512）与 BLAS 内核会改变
浮点求和顺序，使全精度值出现约 1 ULP 的差异，存储值不受影响。因此：

  - composition（两位小数存储值）与拒算的报错文字：必须全等；
  - full / untruncated / base 中的浮点数叶子：math.isclose(rel_tol=1e-12, abs_tol=1e-12)；
  - 结构（字典的键集合、列表的长度与顺序、叶子类型）、字符串、布尔、整数：必须全等；
  - 非有限浮点数（NaN、inf）一律判为不一致。

严格模式：设置环境变量 ORFATE_STRICT_FLOAT=1 时，全精度字段也要求逐位全等，供固定环境的逐位比对任务使用。
"""
import math, os

REL_TOL = 1e-12
ABS_TOL = 1e-12
TOLERANT_FIELDS = ("full", "untruncated", "base")


def strict_mode():
    return os.environ.get("ORFATE_STRICT_FLOAT", "") == "1"


class Stats:
    """记录"容差内通过但不全等"的叶子，供日志与验证报告读取"""
    def __init__(self):
        self.near = 0; self.max_abs = 0.0; self.max_rel = 0.0

    def as_dict(self):
        return {"near_equal_leaves": self.near, "max_abs_diff": self.max_abs, "max_rel_diff": self.max_rel}


def _same(a, b, tolerant, st):
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    if isinstance(a, float) or isinstance(b, float):
        if not (isinstance(a, float) and isinstance(b, float)):
            return False
        if not (math.isfinite(a) and math.isfinite(b)):
            return False
        if a == b:
            return True
        if not tolerant:
            return False
        if math.isclose(a, b, rel_tol=REL_TOL, abs_tol=ABS_TOL):
            d = abs(a - b); st.near += 1; st.max_abs = max(st.max_abs, d)
            st.max_rel = max(st.max_rel, d / max(abs(a), abs(b)))
            return True
        return False
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(_same(a[k], b[k], tolerant, st) for k in a)
    if isinstance(a, (list, tuple)):
        return len(a) == len(b) and all(_same(x, y, tolerant, st) for x, y in zip(a, b))
    return a == b


def same_result(got, golden, st=None, fields=None):
    """比较一件产品的计算结果与基准。fields 为 None 时比较全部字段（Q1）；否则只比较给定字段（Q2）。"""
    st = st or Stats(); tol = not strict_mode()
    keys = fields if fields is not None else None
    if keys is None:
        if got.keys() != golden.keys():
            return False
        keys = list(golden)
    for k in keys:
        if k not in got or k not in golden:
            return False
        if not _same(got[k], golden[k], tol and k in TOLERANT_FIELDS, st):
            return False
    return True
