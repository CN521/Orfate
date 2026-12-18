# 工单 WO11｜追溯系统底座

**执行人**：Codex（开发）。**审核**：Claude（项目经理）。**下发**：2026-12-18。**基线**：`origin/main` = `b89dc5f`（r2 更新；原 `9ddfb59`，其后仅合入 WO18–WO20 的流程文档、工具链与 CI，`app/` 业务代码未变）。**分支**：`codex/wo11-trace-foundation`。
**范围**：后端与数据库，仅本地隔离环境。不做界面，不操作 AWS、Shopify 开发店或生产环境，不发起 AWS release。

## 依据

- 《管理工具升级：规则与进度 v1.0.3》◇2.7 追溯系统、◇7.6 变动记录（定义“变动”和来源分类）、◇2.8 可调参数。
- 技术手册卷 4 §13（事务服务层、变更历史、加密快照、撤销）。规格与手册冲突处以规格为准，冲突点写进回报。
- [WO10 差距表](https://claude.ai/artifact/1SA7XxX7QySxa9b9vk5as5) 第一节 2.7 行。

## 现状（已核对 `9ddfb59`）

- `app/core/service.py` 的 `WriteUnit` 在事务内逐字段写 `change_history`（时间、操作者、表、记录、字段、前后值、原因、操作号、批次），结束时写 `operations`（加密前快照、外部影响）。
- `change_history`、`access_log` 有只追加触发器（`alembic/versions/0001_guards.sql`），`operations` 没有。
- `admin_sessions` 不记 IP、User-Agent 或设备；登录、重验、失败登录只进告警或会话表。
- `app/admin`、`app/admin_system`、`app/library`、`app/inventory`、`app/catalog`、`app/pieces` 中约 40 余处直接 SQL 写入，未经过 `WriteUnit`，不会产生变更历史。
- Shopify 越界改动记在 `shopify_drift`，并生成告警。

## 目标

所有“谁在什么时候、用什么设备、对哪个对象的哪个字段、做了什么、前后值是什么、依据哪张单据、结果如何”的记录，都进入一套只增不改的追溯数据，并能按对象查询。

## 任务

| 步骤 | 要求 | 验收证据 |
|---|---|---|
| 1. 设计说明 | 先提交一页设计说明（放在 `docs/` 下），说明表结构、与 `change_history`／`operations` 的关系、事件类型清单、写入入口、权限与保留策略。建议方向：新增事件头表（如 `trace_events`），以操作号关联 `change_history` 字段行；不写字段的事件（登录、重验、查看敏感信息、被拒或被拦截的尝试）只写事件头。**设计说明经 Claude 审核通过后再写迁移。** | 设计说明提交号与审核结论 |
| 2. 迁移 0033 | 新表与索引（按对象类型＋对象 ID＋时间、按操作者＋时间、按关联单据）。只追加触发器覆盖新表和 `operations`。各角色只授 `INSERT`／`SELECT` 必需项，任何业务角色都不能 `UPDATE`／`DELETE`／`TRUNCATE`。 | 迁移文件；权限测试 |
| 3. 事件字段 | 至少包含：时间；操作者类型与 ID；会话标识（哈希）；设备上下文（IP、User-Agent 摘要，WebAuthn 凭据 ID 如有）；对象类型与 ID；动作；结果（已生效／已驳回／失败／已拦截／进行中）；来源四类（管理工具用户／系统按单据或规则／外部／来源不明）；关联单据（审批号、操作号、批次、需求单等，留可扩展字段）；原因。 | 表结构与字段说明 |
| 4. 自动写入 | `ServiceLayer.transaction` 每次提交自动写一条事件并带上请求上下文；无请求上下文时（Worker、Beat）来源记为“系统”并写明依据。 | 单元与集成测试 |
| 5. 补齐入口 | 登录成功与失败、重验、登出、权限授予与取消、审批提交／同意／拒绝／撤回、敏感信息查看（复用并替代 `access_log` 写入点或双写，择一并说明）、紧急停止、Shopify 越界检测（来源记“外部”或“来源不明”）。被拒绝的写入尝试（权限不足、版本冲突、重验失败）也写一条结果为“已驳回／已拦截”的事件。 | 每类入口至少一条集成测试 |
| 6. 直接 SQL 写入盘点 | 列出 `app/` 中绕过 `WriteUnit` 的写入点，逐条标注：改走服务层／补写事件／无需追溯（说明理由）。本单只需把**管理工具员工可触发**的写入补齐；其余列入回报，留后续工单。 | 盘点表（文件:行号）与处理结果 |
| 7. 查询接口 | `GET /admin/v1/trace?object_type=&object_id=` 及按操作者、按单据查询，分页、按时间倒序。返回结果按现有字段组权限过滤：无 `field.cost` 等权限时，相关字段的前后值替换为“无权查看”标记，且不能通过筛选条件反推。 | 接口测试，含越权用例 |
| 8. 敏感数据 | 事件与前后值中不得出现明文出生资料、联系方式、密钥、票据、访客码、付款链接；沿用 `_audit_json` 的脱敏规则并补测试。顾客删户后追溯记录无需删除，因此其中不得含顾客个人信息明文。 | 测试断言 |
| 9. 回归与验收 | `ruff check`、`ruff format --check`、全量 `pytest`（一次性 PostgreSQL 16 空库 + 隔离 Redis，`TZ=UTC`）、`tools/check_vendor.py`。在 F3 新增“WO11 追溯系统底座”记录。 | 命令与结果、F3 提交号、CI 链接 |

## 不在本单范围

界面（WO16 起）、字段注册表与字段级权限节点（WO14）、可调参数变更单（WO12）、Shopify 自动恢复（WO13）、历史数据回填。

**公共测试与工具链配置（r1 补充，2026-12-18）**：本单不修改 `tests/conftest.py`、`pytest.ini`、`.github/workflows/*`、`.python-version`、`.nvmrc`、`requirements.txt` 的测试相关部分及 AGENTS.md 命令段，这些由 WO19 负责。本单需要的夹具写在本单新增的测试模块内（可复用 `tests/conftest.py` 现有的 `database` 等夹具，但不改它）。如确需改动公共配置，先书面提给项目经理，待 WO19 合并后从最新 `main` 同步再改，并在回报中单列。WO19 合并后，本单开工或交付前须同步最新 `main`，用 `ORFATE_TEST_DATABASE` 指定独立测试库（建议 `orfate_a3_test_wo11_codex`）。

## 约束

- 使用 `Codex` Git 身份，在本工单分支提交，不直接推 `main`。完成后由 Claude 审核，通过后再合并。
- 按规范 v0.4 §6.1 现行合并流程（WO21、WO25 已实施）：只推本工单分支；本机用 `orfate-gh pr create` 开 PR；独立审核记录写在分支外；审核和 gate 通过后，由项目负责人批准及合并。
- 本单涉及数据库结构，属高风险：审核为 Claude + Antigravity 交叉复核。第 1 步设计说明经 Claude 书面通过后，才能写迁移 0033。
- 本地测试用独立库：`ORFATE_TEST_DATABASE=orfate_a3_test_wo11_codex`（仅字母数字下划线）。提交前运行 `ruff check`、`ruff format --check`、全量 `pytest` 与 `python tools/check_work_orders.py --work-orders docs/work-orders --releases docs/releases`。
- 领取后把本文件以 `docs/work-orders/WO11-trace-system-foundation.md` 入分支，覆盖仓库里的 r0 副本。
- 不改写他人提交、不强推、不删除远端分支。
- 迁移需能在空库从 0001 升到 0033，并能在已有 0032 数据的库上升级；写明回退方式。

## 0033 阶段审核补充（2026-12-18）

Claude 审核 `dcbf1b3` 通过，批准步骤 3–9 继续；本单发布 N 按双写桥接执行。迁移 0033 保持 operations 原行可更新；同一事务写原状态和 operation_reversals，新读取统一使用 operation_effective。0034 仍为独立后续发布草稿，须移除桥接、确认无旧镜像并另行审核后才能实施。项目负责人要求继续执行。按 WO25 交接文件命名回报。详细裁决已落实至 [设计说明](../design/WO11-trace-foundation.md)。

## 回报格式

工单号、基线与最终提交、变更文件、设计说明链接、命令与实际结果、证据位置、剩余缺口（含第 6 步未处理的写入点）、外部环境状态（应为“未改动”）、下一步建议。

## 修订记录

| 修订号 | 日期 | 修订人 | 变更内容 | 原因 |
| --- | --- | --- | --- | --- |
| r0 | 2026-12-18 | Claude | 首次下发 | — |
| r1 | 2026-12-18 | Claude | 补充与 WO19 的文件边界：不改公共测试与工具链配置；WO19 合并后同步 main 并使用独立测试库 | WO19 开工前核查（Codex） |
| r2 | 2026-12-18 | Claude | 基线更新为 b89dc5f；补充过渡期合并规则、高风险交叉复核、独立测试库与工单校验命令 | WO19、WO20 已合并，Codex 尚未开工 |
