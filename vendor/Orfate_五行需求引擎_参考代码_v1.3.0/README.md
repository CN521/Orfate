# Orfate 五行需求引擎 · 参考代码 v1.3.0

- 统一入口：`api.reading(birth, when_utc=None, products=None, custom_basis=None)`；运行 `python3 api.py` 可看示例输出
- 单件评估：`api.evaluate_en(tiers, demand, composition)`（设计预检与定制及格线检查用，与推荐共用同一个打分核心）
- 验收：`python3 tests/run_tests.py`（311 条用例，应为 0 不一致）
- 模拟客群：`python3 population.py 10000 2026-11-15 20261113` → `population_v1.3.0.json`（同参数两次生成逐字节一致）
- 验证脚本：`validation/`（V1–V11 及 V1b、V12_extras，在本目录下运行，例：`python3 validation/V1_exact_equals_v120.py`；方法与结果见《需求引擎 v1.3.0 验证报告》）
- 依赖：Python 3.9+，`pip install -r requirements.txt`（`lunar_python==1.4.8` 必须锁定此版本；`tzdata` 保证各平台时区库一致）
- 用语依据：《术语表 v1.1.0》（v1.3.0 新增术语见《五行需求引擎规范 v1.3.0》术语表一节，待并入术语表 v1.2.0）
- 产品构成由《产品构成规范 v1.0.0》与产品构成参考代码 v1.0.1 计算
- 配套文档（逐份交付）：《需求引擎 v1.3.0 验证报告》《五行需求引擎规范 v1.3.0》《环节设计与核心代码 v1.3.0》《AI 实施指令与规范 v1.3.0》

## 模块

| 文件 | 内容 |
|---|---|
| `paipan.py` | 排盘：真太阳时、节气绝对时刻、23:00 换日、南半球月支对冲、大运；v1.3.0 拆出 `paipan_utc()` 供候选逐点排盘 |
| `judge.py` | 判断：干支关系、格局、扶抑、取用神（任铁樵单一学派，未改） |
| `demand.py` | 本命需求构成（用 70，喜 30 均分，未改） |
| `dynamic.py` | 当期需求构成；v1.3.0 拆出 `period_pressure()` 与 `adjust()` 供稳健模式逐候选复用 |
| `composition.py` | 新增：命盘构成（R1） |
| `candidates.py` | 新增：时间精度与经度范围 → 候选出生时刻×经度（R2/R3） |
| `robust.py` | 新增：稳健合成（R4） |
| `match.py` | 三组匹配 `recommend3()`、单件评估 `evaluate()`（R5/R6） |
| `api.py` | 统一入口 |
| `population.py` | 新增：模拟目标客群（R7） |

## v1.3.0 修订（相对 v1.2.0，2026-11-15）

只做新增与输出结构调整，不改任何判断规则与参数。精确模式（`time_precision="exact"` 且无经度范围）下，v1.2.0 原有字段的值与 v1.2.0 完全一致。推荐列表只有 R5 规定的两处变化：并列项以 SKU 升序兜底（v1.2.0 按产品输入顺序）；`excluded` 补 `fit`、`yong_share` 并按推荐同一规则排序（v1.2.0 按输入顺序）。把产品按 SKU 顺序输入 v1.2.0，232 条精确用例全部字段（含推荐列表，`excluded` 按集合比）与 v1.3.0 零差异（`validation/V1b_full_equal_with_sku_input.py`）。

1. 新增输入 `birth.time_precision`（必填）：`exact` 精确到分钟 / `hour` 只知几点 / `approx` 大概时间（±60 分钟）；`unknown` 拒算。
2. 新增输入 `birth.longitude_range`（可选）：`[最西, 最东]`，跨度不得达到 30°。
3. 新增稳健模式：候选时刻×经度逐点排盘，合并相同命盘，按"安全行"合成需求；无安全行时 `no_recommendation=true`、不出需求与推荐。
4. 新增输出 `mode`、`no_recommendation`、`candidates`、`chart_composition`、`chart.pillar_alternatives`、`judgement.tiers_display / tiers_exclusion / safe_elements / pattern_alternatives`、`current_demand.period_pressure_range / dayun_consistent`。
5. 推荐输出由 `ranked / excluded` 两组改为 `ranked / zero_fit / excluded` 三组，各组并列时按 SKU 排序。
6. 新增参数 `custom_basis`（current / natal）；选当期但算不出（未透露性别）时回落本命并注明 `requested_basis` 与 `fallback_reason`。
7. `judgement.tiers` 保留为 `tiers_exclusion` 的同值别名（兼容 v1.2.0 读取方；精确模式下三者相同）。

### 键名对照（v1.2.0 → v1.3.0）

| 位置 | v1.2.0 | v1.3.0 |
|---|---|---|
| 输入 | — | `time_precision`、`longitude_range` |
| 输入 | `minute: null` 表示只知几点 | `time_precision: "hour"` 且 `minute: null` |
| 参数 | — | `custom_basis` |
| 输出 | — | `mode`、`no_recommendation`、`candidates.count / distinct_charts` |
| 输出 | — | `chart.pillar_alternatives`、`chart_composition.center / range` |
| 输出 | `judgement.tiers` | `judgement.tiers`（= `tiers_exclusion`）、`tiers_display`、`tiers_exclusion`、`safe_elements`、`pattern_alternatives`（仅稳健模式且格局不一） |
| 输出 | — | `current_demand.period_pressure_range`、`dayun_consistent`（仅稳健模式） |
| 输出 | `custom_brief.basis / target_composition / forbidden_elements` | 同左，回落时另有 `requested_basis`、`fallback_reason`；稳健模式无推荐时 `custom_brief=null` |
| 输出 | `recommend_*.ranked / excluded` | `recommend_*.ranked / zero_fit / excluded` |
| 函数 | `match.recommend()` | `match.recommend3()`（`recommend()` 保留为兼容包装）、`match.evaluate()`、`match.evaluate_batch()`、`api.evaluate_en()` |

## v1.2.0 修订（相对 v1.1.0，2026-11-08）

1. 符合度为 0 的产品不进入推荐列表 `ranked`。
2. 测试产品新增五件纯单属性产品与一件四行混合款，用例改为 `vectors_v1.2.0.json`。

## v1.1.0 修订（相对 v1.0.0）

1. 排除阈值 T 由 10 改为 20。
2. 按术语表 v1.1.0 统一命名（计算不变）。
3. 新增输出 `current_demand.valid_until`。
