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
（按 §6.1 过渡期规则，审核记录写在分支外，合并后由项目经理归档）

## 修订记录
| 修订号 | 日期 | 修订人 | 变更内容 | 原因 |
| --- | --- | --- | --- | --- |
| r0 | 2026-12-18 | Claude | 首次下发 | — |
