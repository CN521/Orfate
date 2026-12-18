# WO11-r2｜追溯系统底座设计说明（设计关卡）

| 项目 | 内容 |
| --- | --- |
| 领取 | 2026-12-18，项目负责人下达 WO11-r2，基线 `b89dc5f8dc953a08b3451c2b914e25212532cd4f`，分支 `codex/wo11-trace-foundation` |
| 执行 / 审核 | Codex / Claude（Antigravity 按台账参与后续高风险复核） |
| 依据 | 技术手册卷 4 v1.0.5 §13.1–13.5、管理工具升级规格 v1.0.3 §2.7、§2.8、§7.6、[WO10 差距表](../upgrade/WO10-gap-table.md)、[WO11 原工单](../work-orders/WO11-trace-system-foundation.md)；r1 公共测试配置边界及负责人 r2 基线指令 |
| 状态 | Claude 2026-12-18 设计审核通过（附条件，设计基线 `352e72d`）；本修订落实必须条件后开始 0033，0034 单独保留，暂不合并 |

## 1. 数据模型与现有记录关系

追溯事件记录行为、结果和对象，字段值沿用 `change_history`，撤销继续使用 `operations` 加密快照；商品详情的变动记录是追溯查询。新增表拟采用 PostgreSQL 16 下列结构（设计字段，非迁移脚本）。

| 表 | 字段与约束 |
| --- | --- |
| `trace_events` 事件头 | `id bigint identity PK`；`event_no uuid unique`、`occurred_at timestamptz`、`request_no uuid NULL`；`actor_type`（staff/customer/system/external/unknown）、`actor_id bigint NULL`；`session_hash bytea NULL`、`network_hash bytea NULL`、`device_hash bytea NULL`、`credential_hash bytea NULL`（UA 不存）、`device_context_status`；`action` 受控代码、`result`（in_progress/applied/rejected/failed/blocked/abandoned）及 `result_code`、`source`（admin_user/system/external/unknown）、`operation_no text NULL`（非空唯一）、`batch_no text NULL`、`reason_code`（受控原因，必要时附脱敏说明）；`caused_by_event_id bigint NULL` 仅指向已存在事件。 |
| `trace_event_objects` 对象与影响 | `id bigint identity PK`、`event_id bigint FK`（RESTRICT）、`object_type text`（服务端允许列表）、`object_id text`（内部记录编号的规范形式）、`relation`（direct/reference/global）、`field_name text NULL`（允许的实际字段）、`change_history_id bigint NULL FK`（RESTRICT）。唯一约束包含事件、对象、关系、字段及历史记录 ID（空值按同一值判断）。字段有值的成功记录与既有历史行关联；同一历史行可关联多个实际受影响对象。失败尝试可只记录经认证的目标与字段名，不写未经授权的原值。 |
| `trace_event_documents` 单据关联 | `event_id bigint FK`（RESTRICT）、`document_type text`（operation/approval/batch/request/alert/drift/undo 等允许列表）、`document_ref text`（受控内部编号）；三列唯一，支持未来需求单、变更单扩展。业务对象和单据引用不级联删除。 |
| `operation_reversals` 撤销关系 | `original_operation_no text PK FK operations.operation_no`、`undo_operation_no text FK operations.operation_no`（延迟约束，允许 `WriteUnit.finish` 在同一事务内落快照）、`occurred_at timestamptz`、`external_impacts jsonb`（仅既有安全外部引用）。每个原操作最多一次成功撤销；状态和外部影响由原操作与追加关系推导。 |

索引：事件时间 `(occurred_at DESC,id DESC)`、操作者 `(actor_type,actor_id,occurred_at DESC,id DESC)`、`operation_no` 唯一及 `batch_no`；对象 `(object_type,object_id,event_id)`、`change_history_id`；单据 `(document_type,document_ref,event_id)`。查询使用事件时间及 ID 复合游标；多对象事件按 `EXISTS` 去重，先鉴权再分页。`request_no` 只用于串联同一请求多阶段事件，不作为幂等键；已存在的操作号、审批号和任务幂等键继续使用。外部告警用现有去重规则，实际新增或发生变化时追加事件。

**状态分层。** §2.7 的来源四类用于事件；§7.6 商品视图的五类根据 `relation` 与事件来源推导：本商品、经由引用、全局规则、外部、来源不明。影响对象在事件成功事务内按当时引用关系落表，未来 WO13/WO14 等接入派生字段时复用；查询时不重新推算历史引用关系。草稿/进入编辑、敏感查看归员工行为，提交修改后才归对象的变动记录；自然经营指标变化不算编辑事件。审批过程等状态推进均新增事件和关联，历史行不更新。

## 2. 撤销兼容与迁移边界

基线的 [ServiceLayer.undo](../../app/core/service.py#L403) 锁定 `operations` 行并更新 `status`、`version`、`updated_at` 和 `external_impacts`；[工作台](../../app/admin/workspace.py#L57) 与 [审核列表](../../app/admin/governance_routes.py#L196) 直接读取原状态。直接加只追加触发器会使正常撤销失败。新实现保留既有 `operations` 行作为原操作快照（0034 生效后才在数据库层强制只追加），保存原有 `status` 值（含历史已撤销记录），从 `operation_reversals` 得到有效状态 `undone`，有效 version 为原 version +1，updated_at 取撤销时间，合并原外部影响与撤销新增引用；服务层和旧 API 共用该投影，既有返回形状、权限、30 日时间窗、版本冲突、批量与 Shopify 联动撤销语义保持。撤销事务固定锁序：紧急停止锁（所有撤销入口）→ 批次锁（存在批次时）→ 按原操作 ID 升序取事务级 advisory lock（单笔和整批共用同一锁键域），重读状态、检查唯一关系后锁业务行及校验版本；成功时追加关系、撤销历史和事件，与恢复业务值及 outbox 一起提交。发布 N 保留原操作行锁及 UPDATE 桥接，发布 N+1 才删除原行锁和 UPDATE。

必须分两次发布：0033 仅新增表、索引、视图、授权及新表只追加触发器（复用 `reject_ledger_change()`），现有 `operations` 权限与更新行为保持兼容旧镜像；不改历史行。0034 单独提交/分支保存、暂不合并，只有不再 UPDATE operations 的新代码部署成功后，在下一次发布经批准执行 0034（为 operations 加 UPDATE/DELETE/TRUNCATE 拒绝触发器，并收回对应业务角色权限）。`infra/aws/release.py` 先迁移后换镜像，失败只回滚旧镜像、不回滚数据库，禁止同次发布启用两次迁移。原 `change_history` 与 `access_log` 触发器保持。兼容旧有 `change_history` 查询、旧快照解密及历史已撤销状态，发布 N 保留兼容桥接对 `operations` 的唯一 UPDATE；统一所有旧状态、version、external_impacts 的读取（service.py 撤销/预览/计划、workspace.py 工作台/预览、governance_routes.py 审核列表、inventory_routes.py 影响引用、tests/test_shopify_reversal.py 等）走同一有效状态投影，回报附完整 grep 清单；保持历史 undone 与新撤销的投影一致、version +1、整批原子、禁止重复撤销及保持现有撤销撤销单的语义、版本冲突与 Shopify 联动；补单笔与整批并发撤销同一操作的测试，验证只成功一次、无死锁。调整现有撤销测试从有效状态投影核验，并将 `tests/test_shopify_reversal.py` 中事后 UPDATE 模拟异常的用例改成在初始写入时构造等价合成情况，禁止绕过只追加约束。迁移验证空库 0001→0033、隔离库 0032→0033，含既有 active/undone 记录。发布顺序未来须明确与旧代码兼容期；一旦启用只追加约束，旧撤销代码不可继续运行。回退以受控的测试快照恢复/兼容版本为依据，禁止为降级删除已产生的新审计记录。

**留存决定（已批准）。** Claude 同意永久保存事件、对象、单据和撤销关系；项目负责人于 2026-12-18 17:28（UTC+8）选择保持现状、不删除。`before_snapshot` 保持原结构，不迁移、不重写、不清理、不拆分快照存储；30 天仅作为撤销时间窗。

### 0033 阶段审核裁决（2026-12-18）

本次候选仅含发布 N：原操作 ID 升序取得 advisory lock，再对原行按 ID 升序取 FOR UPDATE；重新读取 operation_effective，在同一事务内保持旧 UPDATE 的 status/version/updated_at/external_impacts 语义，同时 INSERT operation_reversals、撤销历史和追溯事件。当前原行已 undone 的情况不再叠加 version 或外部影响，旧镜像只 UPDATE 也保持可读。已有 0034 独立草稿不合并。发布 N+1 前确认没有旧镜像，并先处理停写及回滚边界，避免迁移先行使仍含桥接 UPDATE 的 N 镜像失效。

`change_history.id` 的列级 SELECT 用于 INSERT RETURNING id，字段行关联到事件对象；不扩大历史值的读取权限。storefront 当前无 ServiceLayer.transaction 调用，暂维持 0033 原授权；如后续接入按工单补最小写权限。管理端已认证上下文使用域分离 HMAC；事件查询使用绑定当前员工的加密时间/ID 游标，不返回全局顺序 ID。敏感来源不写请求原文，原有安全告警保留，拒绝事件每动作/结果/已知员工每分钟最多一条（未知员工共享桶），由事务级 advisory lock 去重。

## 3. 事件入口与事务

| 类型 | 基线入口与写入方式 |
| --- | --- |
| 管理业务新增、编辑、删除、恢复、批量执行、撤销 | [service.py](../../app/core/service.py) 的 `transaction` / `WriteUnit.finish`：同一事务新增事件、对象及单据；保留字段历史和快照行为。每次提交形成一个操作事件（无字段变化的有效业务行为也可追加事件）。已有操作号唯一键保证重试不重复记成功，真正的第二次请求仍可有独立尝试事件。 |
| 登录、MFA、重验、重验消费、退出 | [routes.py](../../app/admin/routes.py) / [auth.py](../../app/admin/auth.py)：在认证事务内记结果，登录成功以完成第二因素为准，密码通过记 in_progress；失败未知账号不记录其输入值。重验成功与一次性票据实际消费分开记录，禁止保存票据、挑战或凭据原文。 |
| 权限授予/撤销、审批提交/同意/驳回/撤回/执行、紧急启停 | [governance_routes.py](../../app/admin/governance_routes.py)、[approvals.py](../../app/admin_system/approvals.py)、[routes.py](../../app/admin/routes.py)；通过同一事务的事件写入器，关联审批号/操作号、实际负责人及规则，Worker 自动执行保留批准单据来源。 |
| 敏感查看 | [customer_routes.py](../../app/admin/customer_routes.py)、[workspace.py](../../app/admin/workspace.py)、[procurement_routes.py](../../app/admin/procurement_routes.py)、[shipping_routes.py](../../app/admin/shipping_routes.py)：双写 `access_log` 与新事件，单事务，原审计及告警保留。敏感返回必须等审计提交成功；查询仅记动作、对象及字段类别，禁止返回审计值。 |
| 直接 SQL 与业务特殊入口 | [packing.py](../../app/orders/packing.py) `audit` 已手写 operations/history，扩为同事务写事件、不重复写历史。管理端供应链、库存、售后、参数、权限以及受控删户函数等按后续步骤 6 逐条盘点，能复用服务层则接入，否则在原事务补事件；记录文件:行号和测试。 |
| 外部/不明差异 | [mirror.py](../../app/shopify/mirror.py#L138) 的 `record_difference` 检测/更新差异，同事务新增事件并关联既有 drift/alert；有可信外部主体证据才标 external，否则 unknown。已有差异去重保持；数值自动恢复可追加观测恢复事件，追溯的异常关闭需 [shopify_routes.py](../../app/admin/shopify_routes.py) 人工处理结论事件。WO13 自动恢复逻辑不在本单。 |

请求上下文统一由后台 API 中间件建立请求 ID，认证依赖填可信 actor，清理时重置 context；同一 `request_no` 串联重验、执行与结果，Worker/Beat 显式传业务依据，不冒充员工。`source=system` 且单据/规则版本不可获得时记录来源待核实并关联告警。只记录规范化路由、对象、动作、结果码，拒绝/冲突/拦截等在业务回滚后用独立短事务追加（原事务内的失败记录会回滚），避免重复记事件；对在认证前被拦截的请求仅记录安全相关动作，按同类安全事件去重（固定时间窗口，复用现有登录告警阈值设计；实现回报列去重/防刷上限），不泄漏目标是否存在。已成功业务写入与成功事件原子提交；审计失败则回滚，敏感返回失败；拒绝请求的审计失败仍拒绝、记录脱敏运维告警，不覆盖原错误为成功。运行中不得静默丢审计。商品或任务自然变化若属本单之外，步骤 6 回报待补入口，不声称已全覆盖前台与所有 Worker。

## 4. 权限、脱敏与设备

- 数据库：新增事件及关联表对 `role_admin`、`role_worker` 按实际写入端点授 INSERT、必要 sequence USAGE；`role_admin` 的读取通过最小列投影视图/按权限过滤查询，`role_worker` 仅需执行的内部关联查询。现有 storefront/intake 如执行 `ServiceLayer.transaction` 则仅授满足写入的权限，不给追溯查询权限；只读角色无敏感追溯查询。迁移所有者、既有备份角色按受控备份规则访问，所有业务角色禁止 UPDATE/DELETE/TRUNCATE，超管也走角色权限。
- `GET /admin/v1/trace`：对对象类型、操作者、单据编号建立服务端枚举和参数校验，必需至少一类筛选；按 `(occurred_at,id)` 倒序游标，默认 50，最大 100。本人行为可查；他人行为、跨员工安全/审批记录仅超管或既有明确系统治理读取权限可查；对象记录须具备所属模块读取权限，不获得受限字段详情。未知对象类型、未知字段权限归类默认不展示；对无权目标统一返回空/404 语义，不通过总数、筛选、聚合、排序、错误或单据链接泄露；测试覆盖通过筛选、总数、排序探测无权对象。沿用 [field_access.py](../../app/admin/field_access.py) 五组权限及 `workspace.permissions/allowed`；受限字段前后值固定显示“无权查看”，涉及成本、供应商、利润、联系、出生及新未知字段必须补全受控 `(table,field)` 映射（不能仅依赖列名重合）。无授权字段禁止作为过滤项；关联对象及单据逐项重新鉴权，未授权隐藏。既有客户、供应商、现金/成本字段分组仍须按其原接口边界。查询不返 `operations.before_snapshot`、密文或原始审计 JSON。
- 设备（必须）：只在管理端员工已认证后采集，认证前的失败和拦截记 unavailable，不存设备信息。可信 `Request.client.host` 按既有 IPv4 /24、IPv6 /64 网段规则，仅使用新域 `orfate:trace-network` 的 HMAC，禁止存 IP 原文、IP 密文或可逆 IP；与 `admin_devices.network_hash` 不可互相比对。设备 cookie 哈希、已认证 session token_hash、经认证的 WebAuthn credential ID 分别派生域分离 HMAC，UA 不存；不存票据。摘要密钥复用已配置的 MFA 密钥进行域分离派生，不可用则业务写入失败回滚、敏感读取拒绝，不得降级为空值冒充已采集。安全调查若确需 IP 原文，另开工单经负责人批准留存期限和访问审批。
- 原因、外部影响、前后值使用 `_audit_json` / `audit_value` 并补充逐字段白名单和深层结构/自由文本校验，未知敏感字段默认抹除；仅保存受控编号和脱敏错误码，日志不记录请求体、查询自由文本、个人信息、秘钥、票据、访客码、付款链接。保留顾客删户后的匿名化关联，不将 PII 复制到追溯事件；测试覆盖历史值中可能残留的字段，禁止透传旧值。所有真实截图、账号和资源标识按 §2.1 私有归档规则处理。

## 5. 实施后的验收与设计待决

后续第 2–9 步按工单实施；在独立 PostgreSQL 16 空库 `ORFATE_TEST_DATABASE=orfate_a3_test_wo11_codex` 与独立 Redis 端口验证（UTC），只用合成数据。测试覆盖：迁移前后及业务角色权限、尝试改删清空被拒、成功同事务与失败回滚后单独事件、并发单笔/批次撤销唯一性及旧状态兼容、密码/MFA/重验/退出、权限与审批、敏感查看、紧急启停、Shopify 差异去重与人工关闭、对象及单据关联分页、字段越权和筛选侧信道、删户留存与敏感数据零明文、变更影响范围历史稳定性。全量 ruff/check、pytest、vendor 校验及 F3 回写在实现后执行。

设计审查及项目负责人决定已确认上述三项；0033 可以开始。0034 必须单独保留并在新实现部署后的下一次发布经批准执行。WO11 不修改 WO19 公共测试配置、不做 UI、字段注册表、参数变更单、自动恢复及历史回填。此次设计修订单独提交，未运行迁移或操作外部环境。
