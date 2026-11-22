"""新批次抽检辅助（颜色构成规范 v1.4.1）

新批次到货时，由人判断关联到已有色号，还是测色新建色号。对已关联到某色号的新批次，可选做抽检：
抽测一颗或几颗，算出每个抽检样本与该色号原样本平均色的 CAM16-UCS 色差，超过抽检阈值时提示"建议新建色号"。
只提示，不拦截；不读写色号库，色号不可修改的规则不受影响。默认关闭，由服务器决定何时提醒抽检。
"""
from __future__ import annotations
import json, os
import numpy as np

_PDIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "params")


def default_threshold():
    with open(os.path.join(_PDIR, "batch_params_v1.json"), encoding="utf-8") as f:
        return float(json.load(f)["抽检阈值"])


def spot_check(cm, swatch_samples_xyz, check_samples_xyz, threshold=None):
    """cm：ColorModel；swatch_samples_xyz：该色号建立时的原样本 XYZ（一个或多个）；
    check_samples_xyz：新批次抽检样本 XYZ（一个或多个）；threshold：缺省读 params/batch_params_v1.json。
    返回 {"delta_e": [每个抽检样本的色差], "max_delta_e", "threshold", "suggest_new_swatch", "message"}"""
    if not swatch_samples_xyz or not check_samples_xyz:
        raise ValueError("原样本与抽检样本都至少需要一个")
    t = default_threshold() if threshold is None else float(threshold)
    mu = np.mean([cm.ucs(X) for X in swatch_samples_xyz], axis=0)     # 与色差大提醒同一口径：在 CAM16-UCS 中取平均
    de = [float(np.linalg.norm(cm.ucs(X) - mu)) for X in check_samples_xyz]
    flag = max(de) > t
    return {"delta_e": de, "max_delta_e": max(de), "threshold": t, "suggest_new_swatch": flag,
            "message": f"抽检色差 {max(de):.2f} 超过 {t:g}，建议测色新建色号" if flag else "抽检色差在阈值内"}
