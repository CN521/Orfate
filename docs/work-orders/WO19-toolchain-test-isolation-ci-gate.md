# 工单 WO19｜工具链版本、测试库隔离、PR 模板与 CI 汇总门禁

> 来源：项目经理 Claude 于 2026-12-18 在项目文件 `work-orders/WO19-toolchain-test-isolation-ci-gate.md` 起草，经项目负责人转交执行人。执行人领取后把本文件作为分支第一个提交放入 `docs/work-orders/`。

执行人：Codex　审核：Claude　复核（如需）：不适用
产品验收人：cheng　下发：2026-12-18
基线：main = 5004983　分支：codex/wo19-toolchain-ci-gate
优先级：P1　预计规模：中（1 天）
范围：本地与 GitHub Actions；明确不包括：业务代码、迁移、发布工作流 `release.yml`、GitHub 仓库设置
风险等级：标准；理由：改动 CI 工作流和测试夹具，影响所有后续合并，但不触及运行时与外部环境
预计修改模块、共享资源、并行冲突风险：`.github/workflows/ci.yml`、新增工作流或任务、`tests/conftest.py`、仓库根目录版本文件、`.github/pull_request_template.md`、`AGENTS.md` 命令段、`docs/PROJECT_STATUS.md`。WO11 若同时修改 `tests/conftest.py` 会冲突，开工前与项目经理确认 WO11 进度
适用规范版本：v0.4（试运行）
依赖：WO18（已合并 642da0f）　关联裁决：ADR-0005　关联发布单：无
截止或里程碑：无
修订：r0

## DoR（下发前检查，项目经理填写）
- [x] 基线提交已核对（5004983，main CI 绿色以 642da0f 为准，5004983 只改两处文档）
- [x] 依据文档可访问：规范 §6.1、§6.3、§6.6，落地审核报告第二、四节
- [x] 依赖已合并（WO18）
- [x] 不涉及外部环境，使用合成数据
- [x] 验收标准可验证
- [x] 不需要设计关卡（无表结构、权限、接口变化）
- [x] 执行人（Codex）与审核人（Claude）不是同一方；Codex 不可用时由 Antigravity 执行

## 依据
- 开发流程规范 v0.4：§6.1（合并门禁需要稳定的必需检查名）、§6.3（每个执行者独立测试库）、§6.6（固定工具链版本）
- 落地审核报告（https://claude.ai/artifact/F1uRroAkecQanxaSYaN8tW）第二节冲突 3、5、7，第四节“仓库配置”“测试基础设施”“CI”
- ADR-0005（合并方式与 WO21 门禁）

## 现状
- 仓库根目录没有 `.python-version`、`.nvmrc`；`ci.yml` 固定 Python 3.12，`storefront-ci.yml` 固定 Node 24
- `tests/conftest.py` 第 11 行 `DATABASE = "orfate_a3_test"` 写死，且断言空库，并行工单不能共用
- `ci.yml` 在 `main` 推送和所有 PR 上运行 `checks`、`image` 两个任务
- `storefront-ci.yml` 按 `frontend/storefront/**` 路径触发；若设为必需检查，不改店铺的 PR 会一直等待
- 管理后台前端 `frontend/admin` 只有 `dev`、`build` 脚本，不在任何 CI 中
- 没有 `.github/pull_request_template.md`
- `docs/PROJECT_STATUS.md` 仍写“WO18 当前为 r2 返工”，实际已合并（642da0f）

## 设计关卡
不适用：不改表结构、权限或接口。CI 门禁名称在任务 5 中确定后写入回报，供 WO21 使用。

## 任务
| 步骤 | 要求 | 验收证据 |
| --- | --- | --- |
| 1 | 新增 `.python-version`（`3.12`）与 `.nvmrc`（`24`），与 CI 一致；`ci.yml`、`storefront-ci.yml` 改为读取这两个文件（`python-version-file`、`node-version-file`） | 文件内容；工作流差异；CI 运行日志里的实际版本 |
| 2 | `tests/conftest.py` 的库名改为读环境变量 `ORFATE_TEST_DATABASE`，未设置时仍为 `orfate_a3_test`；只允许字母、数字、下划线，否则直接失败；CI 的 PostgreSQL 服务与健康检查保持一致 | 代码差异；未设置与设置为 `orfate_a3_test_wo19_codex` 两种情况各跑一次全量，结果都附上 |
| 3 | AGENTS.md 与 README 的测试说明补上 `ORFATE_TEST_DATABASE` 和建议命名 `orfate_a3_test_<wo>_<executor>` | 文档差异 |
| 4 | 管理后台前端加入 CI：在 `frontend/admin` 运行 `npm ci` 与 `npm run build`（含 `tsc --noEmit`），使用 `.nvmrc` | CI 运行链接 |
| 5 | 新增总是运行的汇总门禁任务（建议名 `gate`）：在所有 PR 与 `main` 推送上运行，依赖 `checks`、`image`、管理后台构建；店铺 CI 只在店铺有改动时纳入判断（可用路径判断步骤实现，不得因路径过滤而卡住）；任一依赖失败或被取消时 `gate` 失败 | 工作流差异；三次运行证据：只改文档的 PR、改店铺的 PR、故意失败一次后恢复（可在分支上验证后撤回失败改动） |
| 6 | 新增 `.github/pull_request_template.md`，标题与规范第五节交付回报模板一致（工单号、基线与最终提交、逐项结果、执行的检查、偏离、外部环境状态） | 文件 |
| 7 | 更正 `docs/PROJECT_STATUS.md` 中 WO18 状态为“已合并（642da0f）” | 文档差异 |

## 测试要求
- 全量 `python -m pytest -q`（一次性 PostgreSQL 16 空库与隔离 Redis，`TZ=UTC`），分别用默认库名和自定义库名各跑一次
- `python -m ruff check app tests tools alembic infra` 与 `ruff format --check`
- 新增或修改的工作流在分支上实际跑通（工作流语法错误不能只靠本地判断）
- 库名非法时的失败路径要有一条测试

## 迁移、数据与回滚
不涉及数据。回滚为 revert 合并提交。

## 上线与回滚
不涉及运行时，合并后无需发布单。

## 不在本单范围
- `release.yml` 及任何发布、部署步骤
- 分支保护、规则集、机器账户、合并方式设置（WO21，由项目负责人执行）
- 工单校验脚本（WO20）
- 覆盖率、`pip-audit`、`mypy`（WO22）
- Redis 命名空间前缀（继续用独立端口隔离）

## 文档更新
AGENTS.md 命令段、README 本地验证段、`docs/PROJECT_STATUS.md`；回报写明 `gate` 任务的最终名称，作为 WO21 的必需检查名。

## 外部环境授权
无。只推送 `codex/wo19-toolchain-ci-gate` 分支并在其上运行 GitHub Actions。

## 完成标准（DoD）
- 任务 1–7 完成，证据齐全
- 分支与合并后的 main CI 全部通过，`gate` 在只改文档的 PR 上能正常结束
- 审核结论“通过”，按 §6.1 过渡期规则合并
- 台账更新

## 验收方式
项目经理核对 CI 运行证据与 `gate` 行为；项目负责人确认后用于 WO21 的必需检查设置。

## 回报格式
按规范第五节交付回报模板，写到项目文件 `work-orders/WO19-delivery-r0.md`。

## 交接与受阻记录
（空）

## 审核记录

### r0

> 按 §6.1 过渡期规则第 6 条，由项目经理于 2026-12-18 合并后归档；原件为项目文件 `work-orders/WO19-review-r0.md`。

日期时间：2026-12-18 16:35（UTC+8）
审核人：Claude（项目经理）　执行人：Codex（审核人不是执行人）
审核提交（Head SHA）：01da29d　基线：5004983　PR：#1（https://github.com/CN521/Orfate/pull/1）
CI：Run 50252342827（PR #1）；提交 01da29d 的检查 checks、image、changes、admin、storefront / storefront、gate 均为 success（GitHub checks API 核对）
复核方式：逐行阅读累积 diff 5004983..01da29d（14 个文件）；在隔离 PostgreSQL 16.15 与 Redis（端口 55432/56379，TZ=UTC）上用两个全新空库各跑一次全量；核对 4 个 PR 的状态与远端分支
风险等级：标准

#### 结论
通过

#### 审核清单
| 项 | 结果 | 说明 |
| --- | --- | --- |
| 1 范围 | 符合 | 任务 1–7 全部完成；补改 3 处测试连接构造已在回报“偏离”中说明，属测试基础设施；`app/`、`alembic/`、`release.yml` 无改动 |
| 2 依据 | 符合 | 规范 §6.1、§6.3、§6.6，落地审核第二、四节 |
| 3 正确性 | 符合 | `conftest.py` 默认值不变，非法库名在收集阶段失败；`changes` 任务在比较基准缺失或手动运行时保守执行店铺检查；`gate` 以 `always()` 汇总，依赖失败、取消或 `changes` 失败均不能通过，店铺只在确认不需要时允许 skipped |
| 4 测试 | 符合 | 默认库 `orfate_a3_test`：223 passed；自定义库 `orfate_a3_test_wo19_claude`：223 passed（该库确有 117 张表，确认未落到默认库）；非法库名 `bad-name` 收集即报 ValueError；ruff check 通过，format 244 文件通过 |
| 5 安全 | 符合 | 工作流权限仍为 `contents: read`，checkout 保持 `persist-credentials: false`；无密钥与外部写操作 |
| 6 证据 | 符合 | 回报列出 5 次 CI 运行与预期/实际；本人复跑结果见上 |
| 7 外部环境 | 符合 | 仅推送候选与临时分支、开关 PR、运行 CI；未触发发布 |
| 8 迁移与数据 | 不涉及 | |
| 9 发布与回滚 | 符合 | 发布工作流按 `ci.yml` 的 main push 成功运行查找候选，合并后 `ci.yml` 含 gate，仍可被查到；回滚为 revert 合并提交 |
| 10 文档 | 符合 | AGENTS.md、README、项目状态已更新；`gate` 名称已写入回报供 WO21 使用 |

#### 问题清单
| # | 严重度 | 位置 | 问题 | 处理 |
| --- | --- | --- | --- | --- |
| 1 | 建议 | `.github/workflows/storefront-ci.yml:9-11` | 被调用后，顶层 `concurrency` 的 `github.workflow` 取调用方名称“Orfate CI”；如 GitHub 对被调用工作流应用该设置，main 上连续两次推送会取消前一次的店铺任务，使前一提交的 gate 失败，发布工作流无法选用该提交 | 转入 WO20：核实行为，必要时限定为仅手动触发时生效 |
| 2 | 建议 | 店铺 Playwright 购物袋慢响应焦点用例 | PR #4 一次间歇失败（31/32），候选与 PR #3 均 32/32 | 另开 WO23 专项复测与稳定性修复，不阻塞本单 |
| 3 | 建议 | 远端分支 `codex/wo19-verify-docs`、`-storefront`、`-failure` | PR 已关闭但分支保留；临时 PR 标题未用约定的“【WO19 验证·勿合并】” | 删除远端分支属仓库操作，并入 WO21 的旧分支清理，由项目负责人批准执行 |
| 4 | 建议 | 台账 | WO19 行仍为“预留/草拟” | 合并后项目经理归档提交时更新 |

#### 遗留项与后续工单
问题 1 并入 WO20，问题 2 登记 WO23，问题 3 并入 WO21，问题 4 在归档提交处理。以上均不影响正确性与安全，需项目负责人同意按此转出。

#### GitHub 审批
WO21 前按 §6.1 过渡期规则：项目负责人在项目对话中同意后，由 Codex 以 `git merge --no-ff codex/wo19-toolchain-ci-gate` 合并（PR #1 随之显示为已合并）；合并前核对 main 仍为 5004983，否则同步后只核对同步差异。

#### 项目负责人决定
2026-12-18 16:16（UTC+8），项目负责人在决策卡中选择“同意合并并转出”：同意合并 WO19，问题 1 并入 WO20，问题 2 登记 WO23，问题 3 并入 WO21，问题 4 在归档提交处理。

#### 合并
Codex 以 `git merge --no-ff` 生成合并提交 `8892b9c`（父提交 5004983、01da29d，合并树与 01da29d 一致），PR #1 显示已合并；main CI Run `50255447228` 六项检查（checks、image、changes、admin、storefront / storefront、gate）全部通过。

## 修订记录
| 修订号 | 日期 | 修订人 | 变更内容 | 原因 |
| --- | --- | --- | --- | --- |
| r0 | 2026-12-18 | Claude | 首次下发 | — |
