# 工单 WO20｜工单校验脚本与 CI 接入

> 来源：项目经理 Claude 于 2026-12-18 在项目文件 `work-orders/WO20-work-order-check-script.md` 起草，经项目负责人转交执行人。执行人领取后把本文件作为分支第一个提交放入 `docs/work-orders/`。

执行人：Antigravity　审核：Claude　复核（如需）：不适用
产品验收人：cheng　下发：2026-12-18
基线：main = f821995（WO19 合并 8892b9c 后的归档提交）　分支：antigravity/wo20-work-order-check
优先级：P1　预计规模：中（1 天）
范围：本地与 GitHub Actions；明确不包括：业务代码、迁移、`release.yml`、GitHub 仓库设置
风险等级：标准；理由：新增 CI 必需步骤，失败会阻止合并；不触及运行时
预计修改模块、共享资源、并行冲突风险：新增 `tools/check_work_orders.py` 与 `tests/test_check_work_orders.py`；修改 `.github/workflows/ci.yml`（`gate` 依赖）、`.github/workflows/storefront-ci.yml`（仅 concurrency）、`docs/work-orders/README.md` 中与脚本不符的格式问题。与 WO11 无文件交集；不改 `tests/conftest.py`
适用规范版本：v0.4（试运行）
依赖：WO19 已合并　关联裁决：无　关联发布单：无
截止或里程碑：无
修订：r0

## DoR（下发前检查，项目经理填写）
- [x] 基线：f821995（WO19 已合并 8892b9c，main CI 6/6 通过）
- [x] 依据文档可访问：规范附录 B、§4.1、§4.2、§11
- [x] 不涉及外部环境，使用合成数据
- [x] 验收标准可验证
- [x] 不需要设计关卡（无表结构、权限、接口变化）
- [x] 执行人（Antigravity）与审核人（Claude）不是同一方；Antigravity 不可用时由 Codex 执行

## 依据
- 开发流程规范 v0.4 附录 B（含 WO18-r1/r2 增加的 `历史补登`、`规范前下发`、`预留`、`外部文档` 标记规则）、§4.1 编号与存放、§4.2 工单模板、§11.1 台账字段、§11.2 主状态
- WO19-r0 审核记录问题 1（被调用工作流的 concurrency）

## 现状
- `tools/` 下没有工单校验脚本；CI 不检查工单与台账
- 台账 `docs/work-orders/README.md` 有 20 列，含“标记”“工单位置”；WO01–WO22 均已登记
- `docs/work-orders/` 下有 WO09、WO11、WO18、WO19 工单文件；WO09、WO11 标记为 `规范前下发`
- `storefront-ci.yml` 顶层 `concurrency.group` 使用 `github.workflow`，被 `ci.yml` 调用时取值为调用方名称

## 设计关卡
不适用。脚本的检查项严格按附录 B，不自行增加规则；如发现附录 B 有无法实现或互相矛盾之处，书面提给项目经理，不自行改规范。

## 任务
| 步骤 | 要求 | 验收证据 |
| --- | --- | --- |
| 1 | 新增 `tools/check_work_orders.py`，用法 `python tools/check_work_orders.py --work-orders docs/work-orders [--releases docs/releases]`；只用标准库；失败时逐条输出“文件或台账行 + 原因”，退出码非 0 | 代码；命令输出 |
| 2 | 实现附录 B 的开发阶段检查：文件命名 `WO<两位以上数字>-<英文短名>.md`；编号唯一且从最小号起连续；台账存在、列头与 §11.1 一致；台账编号与文件一一对应（按标记豁免）；状态属于 §11.2 合法集合；无标记的工单包含模板必填段落与字段；执行人与审核人不同（能识别时）；“已关闭”必须审核结论为“通过”且有“审核记录”段；四类标记各自规则；传入 `--releases` 时检查引用的发布单文件存在 | 每条规则至少一条通过与一条失败的测试 |
| 3 | 新增 `tests/test_check_work_orders.py`，用临时目录构造合成台账和工单，不依赖数据库 | pytest 结果 |
| 4 | 在当前仓库上运行脚本应通过；如因台账或工单格式不一致失败，只修正格式（不改状态与事实），并在回报中逐条列出 | 运行输出；修正清单 |
| 5 | 在 `ci.yml` 的 `checks` 任务（或独立任务并纳入 `gate` 依赖）中运行脚本，使其失败时 `gate` 失败 | CI 运行链接；一次故意失败的运行证据（在临时分支上做，做完撤回） |
| 6 | 核实 `storefront-ci.yml` 顶层 `concurrency` 在被调用时是否生效；如生效或无法确认，改为不会取消 main 推送上的店铺任务（例如 group 中加入 `github.run_id`，或只在手动触发时设置），并说明依据 | 官方文档链接或实测；工作流差异 |

## 测试要求
- 全量 `python -m pytest -q`，使用独立库 `ORFATE_TEST_DATABASE=orfate_a3_test_wo20_antigravity` 与独立 Redis 端口，`TZ=UTC`
- ruff check 与 format
- 新增测试覆盖每条规则的通过与失败

## 迁移、数据与回滚
不涉及。回滚为 revert 合并提交。

## 上线与回滚
不涉及运行时，无需发布单。

## 不在本单范围
- 合并阶段与关闭阶段的校验（审核归档、验收、发布单状态），WO22 之后再定
- 修改规范正文
- GitHub 仓库设置与旧分支清理（WO21）
- 覆盖率、pip-audit、mypy（WO22）
- 店铺购物袋测试间歇失败（WO23）

## 文档更新
AGENTS.md 常用命令段加入脚本用法；规范附录 B 的“建议脚本路径（待实现或核实）”说明由项目经理在归档时改为“已实现”。

## 外部环境授权
无。只推送 `antigravity/wo20-work-order-check` 与必要的临时验证分支（命名 `antigravity/wo20-verify-*`，PR 标题“【WO20 验证·勿合并】”，用后关闭）。

## 完成标准（DoD）
- 任务 1–6 完成，证据齐全
- 脚本在当前仓库通过，在故意构造的错误上失败
- 分支 CI 与合并后 main CI 全部通过
- 审核结论“通过”，按 §6.1 过渡期规则合并

## 验收方式
项目经理核对规则覆盖与 CI 行为。

## 回报格式
按规范第五节交付回报模板，写到 `work-orders/WO20-delivery-r0.md`。

## 交接与受阻记录
（空）

## 审核记录
（按 §6.1 过渡期规则，审核记录写在分支外，合并后由项目经理归档）

## 修订记录
| 修订号 | 日期 | 修订人 | 变更内容 | 原因 |
| --- | --- | --- | --- | --- |
| r0 | 2026-12-18 | Claude | 首次下发 | — |
