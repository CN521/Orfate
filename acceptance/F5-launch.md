# F5 上线日检查与 72 小时值守

依据[阶段 F 的 F5][phase-f]和[卷 6 §6.1][vol6]。截至 2026-11-29（香港时间），开发店 `orfate-dev-bpug5ck1.myshopify.com` 的 App Proxy 已通过临时 HTTPS 隧道完成 `ping` 探活及顾客身份三态核验。按现有记录，AWS 测试环境尚未部署。本文件用于准备和交接，实际发布时间由技术负责人在上线条件通过后登记。

## 上线关口

| 关口 | 当前证据 | 签署条件 |
| --- | --- | --- |
| 测试环境与客户身份 | 开发店 App Proxy 经临时隧道通过 `ping`、顾客身份三态、购物袋令牌、幂等键、访客解读标头、小体积 JSON 和单段媒体 Range 样本，专用 staging 网络栈已删除 | 在 us-east-1 部署隔离测试环境，将开发店代理切至测试服务，复测顾客身份三态并验证实际业务请求。[部署与 V10](../infra/aws/README.md) |
| 真实交易与履约 | 本地已验证异步草稿和未付关闭，并用同一笔 Shopify 模拟订单串联付款补拉、发货查回、签收持有、部分退货退款和库存对账 | 在开发店验证草稿、测试支付、付款与删除并发、订单 Webhook、漏收回补、发货、部分退款及仓位库存，并留存脱敏结果。[本地交易验收](F3-acceptance.md#本地交易演练) |
| 正式店与外部决策 | F2 已对照公开资料，仍有店铺、供应商及项目规则待确认 | 确认正式店付款方式、税务、运费、政策页与 Shopify 通知模板。核实应用分发、权限、数据授权及首期适用外部事项。[F2 核实台账](F2-verification.md) |
| 上线前预检与首期验收 | 本地主题变量已通过。实际商品、只读副本、凭证、入口与其他环境检查需证据 | 同一候选提交的生产 F1 检查和首期 F3 必验项全部通过。完成真实商品和编号核验、逐页人工验收、生产数据留存审计。[F1 检查](../tools/preflight/README.md) · [F3 台账](F3-acceptance.md) |
| 回退、备份与告警 | F4 本地回退及备份恢复演练通过。运维模板包含备份、探活和错误率告警 | AWS 与开发店完成实际回退，验证异地恢复、时间点恢复和通知链路。[F4 手册](F4-rollback.md) · [本地备份恢复](Recovery-drill.md) · [备份与告警](../infra/aws/README.md#备份与告警) |
| 发布和监控授权 | 仓库已有 CI 与发布流程，日报在本地试算 | 使用已核验候选与生产审批记录。值守人员验证本环境 ALB、CloudWatch、店铺日志与数据库聚合查询可用。[发布工作流](../.github/workflows/release.yml) |

## 上线日执行顺序

1. 店铺负责人验收正式付款、税务、运费、政策页和通知模板。技术负责人核对前述关口、当前候选提交及当班分工。
2. 确认生产首期验收通过、恢复演练完成、备份与告警生效。留存旧主题 ID、应用与备份镜像摘要以及最新可用快照。
3. 将候选主题以未发布状态上传正式店。内部通过首页、测算、推荐、商品、购物袋和结账前流程，确认主题、App Proxy 与功能开关和审批记录一致。
4. 由店铺负责人发布主题，登记实际发布时间。团队按手册完成一笔真实下单及退款测试。另跟踪首笔实际订单付款、发货、签收与加入持有。证据填入相应验收记录，日报只留汇总统计。
5. 发布后分别在满 24、48、72 小时时整理一份运行摘要。异常先确认影响范围，按 F4 关闭受影响功能或回退。代码修复经分支、审阅、测试、发布。[F4 回退](F4-rollback.md)

## 日报指标与口径

以发布时刻为起点，连续三个 UTC 半开区间。每个区间含开始时刻，截止时刻归入下一区间。核对整个窗口的采集状态，只有来源可用且无记录时才填 0。采集缺失填 null，分母为 0 的比例也为 null。记录应用和 CloudWatch 告警各自的数量。

| 指标 | 数据来源及判定 |
| --- | --- |
| 店铺应用 5xx 错误率 | 使用生产公网 ALB 的 LoadBalancer 维度，与运维栈一致。求窗口内 HTTPCode_Target_5XX_Count 和 RequestCount 的 Sum，再用前者除以后者。AWS 以分钟归档时，两个指标采用相同边界和粒度。若已确认指标采集健康且有请求，当 AWS 省略零值的目标 5xx 样本时按 0 计。[运维模板](../infra/aws/operations.json) · [ALB 指标][alb] |
| 告警 | 数据库统计窗口内 alerts 的新增行，含此后已关闭的告警。CloudWatch 统计本环境值守告警进入 ALARM 的次数。同一告警在窗口内二次进入 ALARM 时计两次。 |
| Shopify 对账不一致 | 统计窗口内 shopify_drift 的新增差异，同时记录 shopify_sync_runs 成功完成数。新增差异数覆盖现有同步和 Webhook 检测到的差异。成功运行数为 0 时复核任务和配置。 |
| 引擎超时 | 对部署版本使用的 Storefront 日志组计数。等待计算槽位超时，或执行重试后仍超时，都会产生一个固定日志事件。只统计店铺 API 计算池的终止超时。[计算池](../app/algorithms/execution.py) · [CloudWatch Logs Insights][logs] |
| AI 回落比例 | 对窗口内已开始的解读生成尝试，用 failed 与 timeout 之和除以 ready、failed、timeout 之和。另列仍在处理的尝试。未发起生成而直接展示预写文案不会进入此比例，正式模型和生产样本需另验。[AI 状态落库](../app/reading_ai/workflow.py) |

引擎超时只查询目标环境的 Storefront 日志组和本报告窗口。仅导出超时总数。

~~~text
filter @message like /algorithm[.]pool_timeout$/
| stats count(*) as engine_timeouts
~~~

### 生成日报

从 CloudWatch 保存只含 alb_requests、alb_target_5xx、cloudwatch_alarm_transitions、engine_timeouts 的计数 JSON。以下命令使用示例时间，实际值取自发布记录。ReportDay 依次使用 1、2、3。第一次生成空模板时省略两个计数文件参数，使用生成的 from_utc、to_utc_exclusive 设定采集窗口。

数据库负责人通过已有授权连接运行聚合查询。查询在只读事务内执行，仅输出计数。本地用现有 role_admin 验证了读取权限。以下使用 PowerShell 7，LaunchReportService 指向已配置的授权连接。

~~~powershell
$ReleasedAt = '2026-11-24T08:00:00+08:00'
$ReportDay = 1
$Base = 'intake/workspace/f5'
New-Item -ItemType Directory -Force $Base | Out-Null
$Period = python -m tools.launch_summary --released-at $ReleasedAt --day $ReportDay | ConvertFrom-Json
if ($LASTEXITCODE) { throw 'Invalid report period' }

psql -XqAt -d "service=$LaunchReportService" -v ON_ERROR_STOP=1 `
  -v "window_start=$($Period.from_utc)" -v "window_end=$($Period.to_utc_exclusive)" `
  -f tools/launch_daily_counts.sql > "$Base/database-counts-$ReportDay.json"
if ($LASTEXITCODE) { throw 'Database counts query failed' }

python -m tools.launch_summary --released-at $ReleasedAt --day $ReportDay `
  --database-counts "$Base/database-counts-$ReportDay.json" `
  --cloud-counts "$Base/cloud-counts-$ReportDay.json" > "$Base/day-$ReportDay.json"
if ($LASTEXITCODE) { throw 'Daily summary failed' }
~~~

从任一来源取数失败时，以有证据的来源先生成摘要并保留空值。报告只含区间、计数和比例。原始日志、Shopify 对象标识、AI 提示词、客户字段及订单号不进入日报。[聚合查询](../tools/launch_daily_counts.sql) · [日报工具](../tools/launch_summary.py)

## 本地验证

使用临时 PostgreSQL 和合成数据，验证只读聚合的日期边界、告警与对账记录计数，以及 AI 已完成、失败、超时、待完成的区别。合成日报得到店铺错误率 2%、AI 回落比例 50%。验证缺失数据返回空值，拒绝 5xx 次数超过请求数等矛盾计数。后端回归 114 项通过。F1 在本地无报表数据库的情况下复查，1 项通过、16 项待核实。实际 72 小时报告从正式发布后开始。[合成日报][sample] · [汇总核验日志][summary-log] · [后端回归][backend-log] · [本地预检][local-preflight]

## AWS 测试环境日报实地演练（2026-12-06）

2026-12-06 在 AWS `us-east-1` 测试环境对真实 24 小时完整 UTC 窗口（`2026-12-05T10:00:00+00:00` 至 `2026-12-06T10:00:00+00:00`）实地验证 F5 值守采集与日报生成链路（零 PII、零凭据输出）：

- **CloudWatch ALB 与告警**：公网 Storefront ALB（`app/orfate-Publi-nBGu6Ejvjsp0/0fdad7415b1f8d69`）统计 `alb_requests = 538`、`alb_target_5xx = 1`（对应查验开关接线前的受控 `503 service_paused` 探测）；`orfate-test-operations` 3 条告警在窗口内共记入 `cloudwatch_alarm_transitions = 1`（`PublicErrorRate` 触发 1 次并已恢复 `OK`，`BackupFailureAlarm` / `BackupMissingAlarm` 均为 `0` 且当前 3 条全部 `OK`）。
- **CloudWatch Logs Insights**：对 Storefront 日志组执行 `filter @message like /algorithm[.]pool_timeout$/ | stats count(*) as engine_timeouts`，查询状态 `Complete`，结果 `engine_timeouts = 0`。
- **RDS `role_admin` 只读聚合**：通过一次性 `AdminTask`（`orfate-test-services-admin:16`，任务 `b0fb2edbc6d549a4ab8be4cd06462293`，退出码 `0`）在 `BEGIN READ ONLY` + `SET LOCAL statement_timeout = '15s'` 内执行 [launch_daily_counts.sql](../tools/launch_daily_counts.sql) 原文查询，验证线上 `role_admin` 权限无缺失：`application_alerts = 13`、`shopify_drift_opened = 4`、`shopify_sync_completed = 24`、`ai_ready = 5`、`ai_failed = 0`、`ai_timed_out = 0`、`ai_in_progress = 0`。
- **日报汇总输出**：经 `python -m tools.launch_summary --released-at 2026-12-05T10:00:00+00:00 --day 1` 汇总生成无错误（退出码 `0`），算出 `alb_target_5xx_pct = 0.1859%`、`ai_finished_attempts = 5`、`ai_fallbacks = 0`、`ai_fallback_pct = 0.0%`。同日亦验证 `WorkerService` 强制滚动重部署（`--force-new-deployment`，新任务 `e716b9c6...` 达到 `COMPLETED`/`HEALTHY`）与线上中文 DeepSeek 流式生成（`reading_id=8694f776-6b52-48ee-b0c5-23364f449686`，`ready`，196 字，10.81 秒）。正式 72 小时值守报告仍自生产发布时刻起算。

[phase-f]: <../../Orfate系统建设技术交接包V1.0.2/C.Orfate 系统AI实施指令/Orfate_系统实施指令_阶段F_v1.0.3.md#3-任务>
[vol6]: <../../Orfate系统建设技术交接包V1.0.2/A.Orfate 系统技术手册/Orfate_系统技术手册_卷6_实施与运维_v1.0.3.html#s6-1>
[alb]: https://docs.aws.amazon.com/elasticloadbalancing/latest/application/load-balancer-cloudwatch-metrics.html
[logs]: https://docs.aws.amazon.com/AmazonCloudWatch/latest/logs/CWL_QuerySyntax.html
[sample]: ../intake/workspace/f5/synthetic-day-1.json
[summary-log]: ../intake/workspace/f5/summary-check.log
[backend-log]: ../intake/workspace/f5/backend.log
[local-preflight]: ../intake/workspace/f5/local-preflight.json
