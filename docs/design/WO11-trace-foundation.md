# WO11-r2｜追溯系统底座设计说明（设计关卡）

| 项目 | 内容 |
| --- | --- |
| 领取 | 2026-12-18，项目负责人下达 WO11-r2，基线 `b89dc5f8dc953a08b3451c2b914e25212532cd4f`，分支 `codex/wo11-trace-foundation` |
| 执行 / 审核 | Codex / Claude（Antigravity 按台账参与后续高风险复核） |
| 依据 | 技术手册卷 4 v1.0.5 §13.1–13.5、管理工具升级规格 v1.0.3 §2.7、§2.8、§7.6、[WO10 差距表](../upgrade/WO10-gap-table.md)、[WO11 原工单](../work-orders/WO11-trace-system-foundation.md)；r1 公共测试配置边界及负责人 r2 基线指令 |
| 状态 | 待设计审核。本文仅交付步骤 1，0033、业务代码及测试实现须在 Claude 设计审核通过后开始 |

## 1. 数据模型与现有记录关系

追溯事件记录行为、结果和对象，字段值沿用 `change_history`，撤销继续使用 `operations` 加密快照；商品详情的变动记录是追溯查询。新增表拟采用 PostgreSQL 16 下列结构（设计字段，非迁移脚本）。

| 表 | 字段与约束 |
| --- | --- |
| `trace_events` 事件头 | `id bigint identity PK`；`event_no uuid unique`、`occurred_at timestamptz`、`request_no uuid NULL`；`actor_type`（staff/customer/system/external/unknown）、`actor_id bigint NULL`；`session_hash bytea NULL`、`ip_enc bytea NULL`、`user_agent_hash bytea NULL`、`credential_hash bytea NULL`、`device_context_status`；`action` 受控代码、`result`（in_progress/applied/rejected/failed/blocked/abandoned）及 `result_code`、`source`（admin_user/system/external/unknown）、`operation_no text NULL`（非空唯一）、`batch_no text NULL`、`reason_code`（受控原因，必要时附脱敏说明）；`caused_by_event_id bigint NULL` 仅指向已存在事件。 |
| `trace_event_objects` 对象与影响 | `id bigint identity PK`、`event_id bigint FK`（RESTRICT）、`object_type text`（服务端允许列表）、`object_id text`（内部记录编号的规范形式）、`relation`（direct/reference/global）、`field_name text NULL`（允许的实际字段）、`change_history_id bigint NULL FK`（RESTRICT）。唯一约束包含事件、对象、关系、字段及历史记录 ID（空值按同一值判断）。字段有值的成功记录与既有历史行关联；同一历史行可关联多个实际受影响对象。失败尝试可只记录经认证的目标与字段名，不写未经授权的原值。 |
| `trace_event_documents` 单据关联 | `event_id bigint FK`（RESTRICT）、`document_type text`（operation/approval/batch/request/alert/drift/undo 等允许列表）、`document_ref text`（受控内部编号）；三列唯一，支持未来需求单、变更单扩展。业务对象和单据引用不级联删除。 |
| `operation_reversals` 撤销关系 | `original_operation_no text PK FK operations.operation_no`、`undo_operation_no text FK operations.operation_no`（延迟约束，允许 `WriteUnit.finish` 在同一事务内落快照）、`occurred_at timestamptz`、`external_impacts jsonb`（仅既有安全外部引用）。每个原操作最多一次成功撤销；状态和外部影响由原操作与追加关系推导。 |

索引：事件时间 `(occurred_at DESC,id DESC)`、操作者 `(actor_type,actor_id,occurred_at DESC,id DESC)`、`operation_no` 唯一及 `batch_no`；对象 `(object_type,object_id,event_id)`、`change_history_id`；单据 `(document_type,document_ref,event_id)`。查询使用事件时间及 ID 复合游标；多对象事件按 `EXISTS` 去重，先鉴权再分页。`request_no` 只用于串联同一请求多阶段事件，不作为幂等键；已存在的操作号、审批号和任务幂等键继续使用。外部告警用现有去重规则，实际新增或发生变化时追加事件。

**状态分层。** §2.7 的来源四类用于事件；§7.6 商品视图的五类根据 `relation` 与事件来源推导：本商品、经由引用、全局规则、外部、来源不明。影响对象在事件成功事务内按当时引用关系落表，未来 WO13/WO14 等接入派生字段时复用；查询时不重新推算历史引用关系。草稿/进入编辑、敏感查看归员工行为，提交修改后才归对象的变动记录；自然经营指标变化不算编辑事件。审批过程等状态推进均新增事件和关联，历史行不更新。

## 2. 撤销兼容与迁移边界

基线的 [ServiceLayer.undo](../../app/core/service.py#L403) 锁定 `operations` 行并更新 `status`、`version`、`updated_at` 和 `external_impacts`；[工作台](../../app/admin/workspace.py#L57) 与 [审核列表](../../app/admin/governance_routes.py#L196) 直接读取原状态。直接加只追加触发器会使正常撤销失败。拟保留既有 `operations` 行作为不可变的原操作快照，保存原有 `status` 值（含历史已撤销记录），从 `operation_reversals` 得到有效状态 `undone`，合并原外部影响与撤销新增引用；服务层和旧 API 共用该投影，既有返回形状、权限、30 日时间窗、版本冲突、批量与 Shopify 联动撤销语义保持。撤销事务先保留现有全局/批次锁，再按原操作 ID 升序取事务级 advisory lock（单笔和整批共用同一锁键域），重读状态、检查唯一关系后锁业务行及校验版本；成功时追加关系、撤销历史和事件，与恢复业务值及 outbox 一起提交。若只读旧 operation 行，避免 `FOR UPDATE` 对 UPDATE 权限的依赖。

0033 拟复用 `reject_ledger_change()`，为 `operations` 和新增只追加表加 UPDATE/DELETE/TRUNCATE 拒绝触发器，撤销业务角色的对应权限；不改历史行。原 `change_history` 与 `access_log` 触发器保持。兼容旧有 `change_history` 查询、旧快照解密及历史已撤销状态，去除业务代码中对 `operations` 的 UPDATE；调整现有撤销测试从有效状态投影核验，并将 `tests/test_shopify_reversal.py` 中事后 UPDATE 模拟异常的用例改成在初始写入时构造等价合成情况，禁止绕过只追加约束。迁移验证空库 0001→0033、隔离库 0032→0033，含既有 active/undone 记录。发布顺序未来须明确与旧代码兼容期；一旦启用只追加约束，旧撤销代码不可继续运行。回退以受控的测试快照恢复/兼容版本为依据，禁止为降级删除已产生的新审计记录。

**留存差异（需确认）。** 手册 §13.1 规定变更历史永久只追加，§13.2 规定快照保留/撤销窗口 30 天，升级规格 §2.7 规定追溯只增不改。建议永久留存脱敏的事件、对象、单据和撤销关系，保留现有 30 日撤销限制；现有 `operations.before_snapshot` 加密快照不迁移、不重写。若 30 天要求物理删除过期快照，需要批准将未来加密快照独立于不可变操作头存放及专用保留策略，并对既有快照另行裁决。WO11 不擅自实施历史清理或延长已批准的敏感数据留存规则，须在设计审核中确认方案后实施。

## 3. 事件入口与事务

| 类型 | 基线入口与写入方式 |
| --- | --- |
| 管理业务新增、编辑、删除、恢复、批量执行、撤销 | [service.py](../../app/core/service.py) 的 `transaction` / `WriteUnit.finish`：同一事务新增事件、对象及单据；保留字段历史和快照行为。每次提交形成一个操作事件（无字段变化的有效业务行为也可追加事件）。已有操作号唯一键保证重试不重复记成功，真正的第二次请求仍可有独立尝试事件。 |
| 登录、MFA、重验、重验消费、退出 | [routes.py](../../app/admin/routes.py) / [auth.py](../../app/admin/auth.py)：在认证事务内记结果，登录成功以完成第二因素为准，密码通过记 in_progress；失败未知账号不记录其输入值。重验成功与一次性票据实际消费分开记录，禁止保存票据、挑战或凭据原文。 |
| 权限授予/撤销、审批提交/同意/驳回/撤回/执行、紧急启停 | [governance_routes.py](../../app/admin/governance_routes.py)、[approvals.py](../../app/admin_system/approvals.py)、[routes.py](../../app/admin/routes.py)；通过同一事务的事件写入器，关联审批号/操作号、实际负责人及规则，Worker 自动执行保留批准单据来源。 |
| 敏感查看 | [customer_routes.py](../../app/admin/customer_routes.py)、[workspace.py](../../app/admin/workspace.py)、[procurement_routes.py](../../app/admin/procurement_routes.py)、[shipping_routes.py](../../app/admin/shipping_routes.py)：双写 `access_log` 与新事件，单事务，原审计及告警保留。敏感返回必须等审计提交成功；查询仅记动作、对象及字段类别，禁止返回审计值。 |
| 直接 SQL 与业务特殊入口 | [packing.py](../../app/orders/packing.py) `audit` 已手写 operations/history，扩为同事务写事件、不重复写历史。管理端供应链、库存、售后、参数、权限以及受控删户函数等按后续步骤 6 逐条盘点，能复用服务层则接入，否则在原事务补事件；记录文件:行号和测试。 |
| 外部/不明差异 | [mirror.py](../../app/shopify/mirror.py#L138) 的 `record_difference` 检测/更新差异，同事务新增事件并关联既有 drift/alert；有可信外部主体证据才标 external，否则 unknown。已有差异去重保持；数值自动恢复可追加观测恢复事件，追溯的异常关闭需 [shopify_routes.py](../../app/admin/shopify_routes.py) 人工处理结论事件。WO13 自动恢复逻辑不在本单。 |

请求上下文统一由后台 API 中间件建立请求 ID，认证依赖填可信 actor，清理时重置 context；同一 `request_no` 串联重验、执行与结果，Worker/Beat 显式传业务依据，不冒充员工。`source=system` 且单据/规则版本不可获得时记录来源待核实并关联告警。只记录规范化路由、对象、动作、结果码，拒绝/冲突/拦截等在业务回滚后用独立短事务追加（原事务内的失败记录会回滚），避免重复记事件；对在认证前被拦截的请求记录安全最小上下文，不泄漏目标是否存在。已成功业务写入与成功事件原子提交；审计失败则回滚，敏感返回失败；拒绝请求的审计失败仍拒绝、记录脱敏运维告警，不覆盖原错误为成功。运行中不得静默丢审计。商品或任务自然变化若属本单之外，步骤 6 回报待补入口，不声称已全覆盖前台与所有 Worker。

## 4. 权限、脱敏与设备

- 数据库：新增事件及关联表对 `role_admin`、`role_worker` 按实际写入端点授 INSERT、必要 sequence USAGE；`role_admin` 的读取通过最小列投影视图/按权限过滤查询，`role_worker` 仅需执行的内部关联查询。现有 storefront/intake 如执行 `ServiceLayer.transaction` 则仅授满足写入的权限，不给追溯查询权限；只读角色无敏感追溯查询。迁移所有者、既有备份角色按受控备份规则访问，所有业务角色禁止 UPDATE/DELETE/TRUNCATE，超管也走角色权限。
- `GET /admin/v1/trace`：对对象类型、操作者、单据编号建立服务端枚举和参数校验，必需至少一类筛选；按 `(occurred_at,id)` 倒序游标，默认 50，最大 100。本人行为可查；他人行为、跨员工安全/审批记录仅超管或既有明确系统治理读取权限可查；对象记录须具备所属模块读取权限，不获得受限字段详情。未知对象类型、未知字段权限归类默认不展示；对无权目标统一返回空/404 语义，不通过总数、筛选、聚合、排序、错误或单据链接泄露。沿用 [field_access.py](../../app/admin/field_access.py) 五组权限及 `workspace.permissions/allowed`；受限字段前后值固定显示“无权查看”，涉及成本、供应商、利润、联系、出生及新未知字段必须补全受控 `(table,field)` 映射（不能仅依赖列名重合）。无授权字段禁止作为过滤项；关联对象及单据逐项重新鉴权，未授权隐藏。既有客户、供应商、现金/成本字段分组仍须按其原接口边界。查询不返 `operations.before_snapshot`、密文或原始审计 JSON。
- 设备：仅后台员工上下文采集可信 `Request.client.host`（沿用内部 ALB 信任配置；未知地址置空，不直接信任客户端转发头）；IP 建议借现有 `Envelope` 加密（现有 admin snapshot 密钥类别、独立表/列/事件 ID 的 AAD，待设计批准），UA、设备及 WebAuthn credential ID 使用域分离的键控摘要，session 使用已存在 session token 哈希的域分离摘要。只保存标识摘要或密文；`device_context_status` 区分 unavailable/not_applicable/captured，未成功认证不声称已识别设备。员工 IP 密文仅供经批准的安全调查，WO11 查询不提供解密或明文返回；不采集顾客 IP 或浏览器原文。密钥不可用时记录原因并按审计策略处理，不保存明文或静默降级。该 IP 保存与调查策略及密钥保留期由 Claude 在设计关卡核对，涉及生产密钥和私有证据存档另获授权。
- 原因、外部影响、前后值使用 `_audit_json` / `audit_value` 并补充逐字段白名单和深层结构/自由文本校验，未知敏感字段默认抹除；仅保存受控编号和脱敏错误码，日志不记录请求体、查询自由文本、个人信息、秘钥、票据、访客码、付款链接。保留顾客删户后的匿名化关联，不将 PII 复制到追溯事件；测试覆盖历史值中可能残留的字段，禁止透传旧值。所有真实截图、账号和资源标识按 §2.1 私有归档规则处理。

## 5. 实施后的验收与设计待决

后续第 2–9 步按工单实施；在独立 PostgreSQL 16 空库 `ORFATE_TEST_DATABASE=orfate_a3_test_wo11_codex` 与独立 Redis 端口验证（UTC），只用合成数据。测试覆盖：迁移前后及业务角色权限、尝试改删清空被拒、成功同事务与失败回滚后单独事件、并发单笔/批次撤销唯一性及旧状态兼容、密码/MFA/重验/退出、权限与审批、敏感查看、紧急启停、Shopify 差异去重与人工关闭、对象及单据关联分页、字段越权和筛选侧信道、删户留存与敏感数据零明文、变更影响范围历史稳定性。全量 ruff/check、pytest、vendor 校验及 F3 回写在实现后执行。

请 Claude 审核并明确三项实施决策：① `operation_reversals` 及有效状态投影兼容方式，是否同意替代原行更新；② 原操作 30 天物理快照留存与只追加要求的处理、既有快照是否另开受控清理工单；③ 员工 IP 密文/摘要采集与授权访问、密钥留存和异常失败策略。上述决策确认后再编写 0033。WO11 不修改 WO19 公共测试配置、不做 UI、字段注册表、参数变更单、自动恢复及历史回填。此次只进行了源码与规范核对，没有实施或运行迁移，也未启动外部环境。
