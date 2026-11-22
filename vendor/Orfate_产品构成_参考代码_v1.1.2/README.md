# Orfate 产品构成 参考代码 v1.1.2

依据：《颜色构成规范 v1.4.3》《产品构成规范 v1.1.3》《定制设计计算规范 v1.0.2》《术语表 v1.2.3》；匹配评估调用《五行需求引擎 v1.3.0》参考代码。
（v1.0.1 的 README 把依据写成"产品构成规范 v1.0.1"，实际为 v1.0.0，本版更正。三份规范将随后逐份交付。）
用途：参考实现与验证用例。服务器、管理工具与本地录入工具按此实现；移植时须在全部验证用例上结果一致。

## 本版修订（v1.1.2，2026-11-22）

只改验证代码中 Q1、Q2 与回归基准的比较口径；计算代码（`orfate_composition/` 内除说明文字外）、参数文件、回归基准 `golden_products_v1.0.1.json` 均未改动。

**原因**：基准由 v1.0.1 在支持 AVX-512 的 x86-64 机器上生成。不同 CPU 的 SIMD 分派（有无 AVX-512）与 OpenBLAS 内核会改变浮点求和顺序，使全精度值出现约 1 ULP 的差异（实测最大绝对差 7.0e-13、最大相对差 3.5e-14），两位小数存储值不受影响。v1.1.1 的 Q1、Q2 要求全精度值逐位全等，在没有 AVX-512 的机器上会报不通过（例如 12 代酷睿：Q1 1361/3007 件）。

**新口径**（`tests/compare.py`，产品构成规范 v1.1.3 第十八节）：

| 内容 | 要求 |
|---|---|
| `composition`（两位小数存储值）、拒算的报错文字 | 全等 |
| `full`、`untruncated`、`base` 中的浮点数 | `math.isclose(rel_tol=1e-12, abs_tol=1e-12)` |
| 结构（键集合、列表长度与顺序、叶子类型）、字符串、布尔、整数 | 全等 |
| NaN、inf | 判为不一致 |

**严格模式**：设置 `ORFATE_STRICT_FLOAT=1` 时全精度值也要求逐位全等，用于固定环境（AVX-512、pip 安装的 numpy 2.5.3、colour-science 0.4.7、`OPENBLAS_NUM_THREADS=1`）的逐位比对任务；在其他浮点内核上开启严格模式会报 Q1、Q2 不通过，这是预期结果。

两位小数存储值若因 1 ULP 差异在舍入边界翻转，Q1 判为不通过，按真实缺陷报告，不用容差放过。

| 浮点内核 | 默认口径 | 严格模式 |
|---|---|---|
| AVX-512 分派 + OpenBLAS SkylakeX（Xeon，生成基准的同类环境） | 27/27 | 27/27 |
| 关闭 AVX-512 分派 + OpenBLAS Haswell（相当于 12 代酷睿） | 27/27 | 25/27（Q1、Q2） |

其他版本号与说明文字：依据中的颜色构成规范、定制设计计算规范版本更新（v1.1.1 时漏改，一并更正）。

## v1.1.1 修订（2026-11-16）

只改说明文字，任何代码语句、参数文件、验证用例都未改动；27 项验证重新运行全部通过，3007 件产品的构成与 v1.1.0 逐位相同。

| 位置 | 改动 |
|---|---|
| `product.py` `bill_of_materials()` 说明 | 原写"成本由服务器用用料清单 × 批次进价计算"，改为"本期不计算成本，只记录"（产品构成规范 v1.1.2 第十三节，以《Orfate 系统技术手册》卷 0 ◇4.5 为准） |
| `preview.py`、`prefill.py` 开头说明 | 引用的规范节号更正为第十四节、第九节（原为 v1.0.0 时期的节号） |
| `__init__.py`、`engine_link.py`、本文件 | 版本号与依据文件版本更新 |

## v1.1.0 修订（2026-11-15）

颜色构成与产品构成的计算一处未改：`color.py`、冻结参数文件与 v1.0.1 逐字节相同；`product.py` 的计算语句未改，3007 件产品（含 3000 件随机产品）的构成与 v1.0.1 逐位一致。

| 编号 | 内容 | 位置 |
|---|---|---|
| P1 | 设计预检新口径：看不到 = 排除 + 零符合，本命、当期分别统计；逐人调用引擎 `evaluate()`，不再自带忌神负荷计算 | `preview.py` |
| P2 | 部件可选字段 `material`、`quantity`（不参与计算）；用料清单 `bill_of_materials()`、物料校验 `check_materials()` | `product.py` |
| P3 | 色号报错文字改为"色号建立后不可修改"；新批次抽检辅助 `spot_check()`，参数单独存放 | `batch.py`、`params/batch_params_v1.json` |
| P4.1 | 实时面板 `live_panel()` | `custom.py` |
| P4.2 | 替换建议 `swap_suggestions()` | `custom.py` |
| P4.3、P4.4 | 自动方案 `auto_schemes()`、及格线可行性预检 `feasibility_check()`：预留，本期返回"未启用"；排序接口 `rank_schemes()` 可用；审美规则表 `STYLE_RULES` 为空；预设部件位可存数量与尺寸约束 | `custom.py`、`product.py` |
| P5 | 部件占比预填 `share_prefill()`（按面积或按颗数，设计者每次自选）；产品可选字段 `share_basis` 只作记录 | `prefill.py`、`product.py` |
| — | 与需求引擎 v1.3.0 的对接 | `engine_link.py` |

## 目录

| 路径 | 内容 |
|---|---|
| `orfate_composition/color.py` | 颜色构成（未改） |
| `orfate_composition/product.py` | 产品构成：四个库、预设、方向定义、两层截断、两位小数、版本与变更；用料清单 |
| `orfate_composition/preview.py` | 设计预检 |
| `orfate_composition/custom.py` | 定制设计计算：实时面板、替换建议、方案排序接口；自动方案与可行性预检（预留） |
| `orfate_composition/prefill.py` | 部件占比预填 |
| `orfate_composition/batch.py` | 新批次抽检辅助 |
| `orfate_composition/engine_link.py` | 调用需求引擎 v1.3.0 的 `evaluate_en()` 与 `ji_load()` |
| `orfate_composition/cam16_regions_v3.py` | 选区模型 v3（存档；只用其换算与理论极限） |
| `params/` | 冻结参数（未改）；`batch_params_v1.json` 抽检阈值 |
| `tools/refit_k.py` | 重现冻结参数，仅用于复核 |
| `tests/` | 验证：`python -m tests.run_tests`（原有 17 项＋Q1–Q10，共 27 项）；`golden_products_v1.0.1.json` 为 v1.0.1 的回归基准；`compare.py` 为 Q1、Q2 的比较口径（`ORFATE_STRICT_FLOAT=1` 为严格模式） |
| `validation/make_golden_v101.py` | 用 v1.0.1 代码重新生成回归基准 |

## 依赖与安装

- Python 3.10+、numpy、colour-science 0.4.x（验证环境 0.4.7）。
- 需求引擎 v1.3.0 参考代码及其依赖（`lunar_python==1.4.8`、`tzdata`）。引擎目录按以下顺序查找：环境变量 `ORFATE_ENGINE_DIR`；否则与本包并列的 `Orfate_五行需求引擎_参考代码_v1.3.0`。引擎版本不是 1.3.0 时报错。
- 设计预检与 Q 系列验证使用引擎目录中的模拟客群 `population_v1.3.0.json`。

```
父目录/
├─ Orfate_产品构成_参考代码_v1.1.2/
└─ Orfate_五行需求引擎_参考代码_v1.3.0/
```

## 用法

```python
from orfate_composition import (Library, compute_product, design_preview, load_population, live_panel,
                                swap_suggestions, share_prefill, bill_of_materials, spot_check)

# 设计预检（看不到 = 排除 + 零符合）
people = load_population(".../population_v1.3.0.json")
r = compute_product(L, product)
pv = design_preview(r["composition"], people, untruncated=r["untruncated"])
pv["natal"]["unseen"], pv["natal"]["excluded"], pv["natal"]["zero_fit"], pv["current"]["unseen"]

# 定制设计：tiers = 引擎 judgement.tiers_exclusion，demand = 定制目标所依据的需求构成（英文键、合计 100）
pass_line = {"max_ji_load": 10, "min_fit": 60}            # 由服务器传入
panel = live_panel(L, design, tiers, demand, pass_line)    # design 中 component 为 None 的部件即空位
sug = swap_suggestions(L, design, tiers, demand, available_components, pass_line, n=10)

# 部件占比预填（设计者选依据）
share_prefill([{"slot": "主珠", "quantity": 18, "shape": "round", "diameter_mm": 8},
               {"slot": "扣", "quantity": 1, "shape": "flat", "length_mm": 10, "width_mm": 6}], "area")

# 用料清单
bill_of_materials(product, material_map)                  # material_map 由服务器传入：{物料编号: 所属配件}
```

## 最终键名（本版新增）

| 位置 | 键 | 含义 |
|---|---|---|
| 部件 | `material` / `quantity` | 物料编号 / 数量（正整数）；可选，不参与计算 |
| 部件 | `slot` | 部件位名称；可选（预设调用时自动带上） |
| 产品 | `share_basis` | 占比依据：`area` 按面积预填 / `count` 按颗数预填 / `manual` 手填；可选，只作记录，产品记录中为"占比依据" |
| 预设部件位 | `quantity_range` / `size_range_mm` | 数量范围 / 尺寸范围 `[下限, 上限]`；可选，下一期自动方案使用 |
| 用料清单 | `items[].component / material / quantity`、`issues[].part / issue / message` | `issue`：`unknown_material`、`material_component_mismatch`、`invalid_quantity`、`incomplete` |
| 设计预检 | `threshold`、`natal / current`：`customers`、`counts{excluded, zero_fit, unseen}`、`excluded`、`zero_fit`、`unseen`（百分比）、`cause{行: 百分比}`；`untruncated` | 当期只统计有当期需求的客户（未透露性别者无当期） |
| 抽检 | `delta_e[]`、`max_delta_e`、`threshold`、`suggest_new_swatch`、`message` | |
| 及格线 | `pass_line{max_ji_load, min_fit}` | 达标 = 设计已完成且忌神负荷 ≤ 上限且符合度 ≥ 下限且未被排除 |
| 实时面板 | `complete`、`empty_slots`、`composition`、`untruncated`、`evaluate`、`passes`、`pass_line`、`notices`、`error` | `evaluate` 即引擎 `evaluate_en()` 的返回：`fit`、`ji_load`、`yong_share`、`excluded`、`diff`、`forbidden_hits` |
| 替换建议 | `baseline`、`suggestions[]{changes[{slot, from, to}], fit, fit_delta, ji_load, ji_delta, yong_share, passes, complete}`、`search{slots, single_tried, pair_tried, pair_mode, uncomputable}` | `pair_mode`：`off` / `full` / `pruned` |
| 自动方案（预留） | `enabled`、`status`（`not_enabled` / `ok` / `insufficient`）、`requested`、`found`、`schemes[]{scheme_id, preset, parts[{slot, component, quantity}], composition, evaluate, passes, rules_checked}`、`reasons` | |
| 可行性预检（预留） | `enabled`、`status`、`sample`、`elapsed_s`、`natal{covered}`、`current{covered}`、`uncovered_by_yong`、`sensitivity[]` | |
| 审美规则（预留） | `rule_id`、`name`、`kind`、`params`、`enabled` | 本期规则表为空 |

五行键名：原有构成计算（`compute_product` 等）保持五行汉字，与 v1.0.1 相同；新增的定制设计函数与设计预检对外一律英文 `wood / fire / earth / metal / water`，与需求引擎、服务器一致（`to_en()` 转换）。

## 行为说明

- 空位：实时面板中空位不计入（等于占比为 0），照常显示构成与评估，标为未完成，未完成一律不达标。
- 替换建议：先逐个部件位单独替换；单独替换没有任何一条能达标时，再试两个部件位同时替换（组合数 ≤ 20,000 时全部尝试，超过时每个部件位只用其单独替换排名前 8 的配件）。只列出能达标、或符合度上升、或忌神负荷下降的建议。换了配件后，该部件的颜色维度截断回到默认规则（原来的手选属于原配件）。候选配件必须在可用配件集合中，且具备该部件位要求的全部维度。
- 用料清单：不计入的部件（`include = False`）照样列入——它不参与构成计算，但实物上用到。
- 部件占比预填：没有默认依据；按面积时缺尺寸的部件须先手填，函数不猜；手填值保持不变，其余按依据分配剩下的占比。
- 抽检：只提示、不拦截、不读写色号库；阈值初始 5（CAM16-UCS），与色差大提醒同值、单独设参。

## 性能（本对话云端容器，单进程）

实时面板单次平均 0.07 ms、最慢 0.54 ms（目标 100 ms）；替换建议单次平均 15 ms、最慢 32 ms（3 个部件位、约 20 种可用配件，含两位同时替换）；设计预检一件作品 × 1 万名模拟客户（本命＋当期）约 0.24 s。

## 注意

- 验证用材料的颜色为屏幕色近似、层次为模拟填写，配件、标签、产品均为假设值，只用来检验流程，不是任何材料的标准值。
- 色号不可修改；新批次关联已有色号还是新建色号由人判断，批次与色号的关联由服务器管理。
- 本包不联网、不调用任何 AI 服务；自动方案下一期接入 AI 时，AI 只提出配件清单，构成与评估仍由本包计算。
