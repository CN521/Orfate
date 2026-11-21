"""Orfate 产品构成 参考实现 v1.1.1
依据：颜色构成规范 v1.4.1、产品构成规范 v1.1.2、定制设计计算规范 v1.0.0、术语表 v1.2.2；
匹配评估调用需求引擎 v1.3.0（见 engine_link.py）
"""
from .color import ColorModel, BASIC_COLORS, COLOR_TO_ELEMENT
from .product import (Library, compute_product, round2, truncate, default_color_keep, stale_refs, to_en,
                      bill_of_materials, check_materials)
from .preview import design_preview, load_population
from .batch import spot_check
from .prefill import share_prefill
from .custom import live_panel, swap_suggestions, rank_schemes, auto_schemes, feasibility_check, STYLE_RULES
__version__ = "1.1.1"
