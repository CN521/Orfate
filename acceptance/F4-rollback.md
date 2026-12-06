# F4 回退手册与演练记录

依据[阶段 F 的 F4][phase-f]和[卷 6 §6.2][vol6]。回退计时从执行第一项回退操作开始，到旧版服务恢复健康并通过业务探测结束。

## 发布前记录

- 技术负责人记录 AWS 账户、区域、服务栈与运维栈、应用及备份的 ECR 镜像摘要、候选提交、模板版本和服务启用状态。确认两份旧镜像仍在 ECR。
- 数据库负责人记录当前 Alembic 版本和迁移影响，保存发布前快照并确认可用。现有流水线在生产迁移前创建并等待 RDS 快照，测试环境演练另存快照证据。
- 店铺负责人记录已发布主题的名称、ID、版本和关键开关，保留该主题。回退记录写明操作人、时间、触发原因和探测结果。

## 先关闭故障功能

1. 在 Shopify **在线商店 → 模板 → 自定义 → 模板设置**关闭受影响功能并保存。购物袋和收藏使用 `orfate_bag_enabled`。结账、订单、持有、售后和邮件偏好也有独立开关。切换主题时核对旧主题的相应开关仍为关闭。[主题开关定义](../frontend/storefront/theme/config/settings_schema.json)
2. 在本地启动配置中将对应 API 变量设为 false 后重启受影响进程。购物袋使用 `ORFATE_STOREFRONT_BAG_ENABLED`，本地主题预览使用 `ORFATE_PREVIEW_BAG_ENABLED`。关闭后用带有效签名的购物袋请求验证 HTTP 503 和 service_paused，再验证探活仍为 HTTP 200。[API 门控](../app/storefront/bag_session.py) · [环境变量](../.env.example)
3. AWS 服务模板已接线 ShopifyIdentityProbe。当前购物袋等业务变量默认关闭，模板没有这些业务开关的独立参数。如果候选版本在 ECS 任务定义中开启了业务变量，通过对应的持久化栈配置将变量设为 false，更新受影响服务并复查。涉及待发出的 Shopify 异步写入时，可按管理工具的既有权限和审批流程冻结写入队列。[服务模板](../infra/aws/services.json) · [紧急停止](../README.md#b2-管理工具)

## 切回主题

在目标店的 **在线商店 → 模板**中，按留档的名称和 ID 从草稿列表找到上一版。核对其功能开关并预览首页、商品和受影响流程，确认后发布该版。复查已发布主题 ID、App Proxy 探活与已关闭功能的界面状态。新版本进入草稿列表。[Shopify 主题发布说明][shopify-themes]

## 切回服务器与备份镜像

AWS 发布脚本在服务更新、冒烟或备份镜像更新失败时会尝试恢复旧镜像配置。对于已完成的发布，用上一版镜像摘要更新现有 CloudFormation 服务栈与运维栈。旧镜像兼容升级后的 schema 时，可先回退镜像。若须回退 schema，先按下一节停写并执行迁移，再恢复旧镜像及服务启用状态。[发布脚本](../infra/aws/release.py)

以下 PowerShell 变量从发布记录填写。核对 STS 账户、AWS 区域及两个现有栈的环境归属，再审阅变更集。使用已审阅模板及包含 @sha256: 的旧 ECR 镜像 URI。PreviousActivation 是发布前已记录的 true 或 false。保留故障功能的关闭配置。

~~~powershell
aws sts get-caller-identity --profile $ReleaseProfile --region $Region --query Account --output text
aws cloudformation deploy --profile $ReleaseProfile --region $Region `
  --stack-name $ServiceStack --template-file $ServiceTemplate --capabilities CAPABILITY_IAM `
  --parameter-overrides "ImageUri=$PreviousImageUri" "ActivateServices=$PreviousActivation" `
  --no-fail-on-empty-changeset
if ($LASTEXITCODE) { throw 'Service stack update failed' }

aws cloudformation deploy --profile $ReleaseProfile --region $Region `
  --stack-name $OperationsStack --template-file $OperationsTemplate --capabilities CAPABILITY_IAM `
  --parameter-overrides "BackupImageUri=$PreviousBackupImageUri" --no-fail-on-empty-changeset
if ($LASTEXITCODE) { throw 'Operations stack update failed' }
~~~

复查备份计划及调度镜像。对启用的应用服务，确认五个 ECS 服务达到目标任务数、实际运行旧摘要、任务健康，并确认 Storefront、Admin、Intake 三个目标组健康。发布脚本的 `smoke` 包含服务、镜像与目标组检查。记录签名探活、受影响功能和积压任务的处理结果。[CloudFormation deploy][aws-deploy] · [ECS services-stable][ecs-stable]

## 回退数据库

1. 确认实际 schema、旧应用兼容性、可用快照及数据影响。0024 → 0023 仅移除七个预检视图，业务表保留。0023 → 0022 涉及营销同意和发送历史，迁移会拒绝直接降级。其他迁移即使定义了 downgrade，也逐项检查是否删除列、表或其他业务数据。[迁移 0024](../alembic/versions/0024_preflight.py) · [迁移 0023](../alembic/versions/0023_element_email.py)
2. 切到维护状态，将当前运维栈的 `BackupScheduleState` 设为 `DISABLED`，记录原值。沿用上节的服务栈部署命令，仅覆盖 `ActivateServices=false`，保留候选镜像。等 Storefront、Admin、Intake、Worker、Beat 的运行数均为 0，处理其他正在执行的任务。确保快照可用。若发布后已有实际付款、退款、库存或客户状态变化，保留差异供对账并由负责人确认恢复点。
3. 对本次可逆路径，使用包含 0024 的候选镜像及 role_migrate。先运行 `python -m alembic current` 确认当前版本是 0024，再运行 `python -m alembic downgrade 0023`。完成后再次执行 `python -m alembic current`，核对版本为 0023，并确认预检视图已移除且业务记录完整。旧服务镜像恢复前，服务栈的 MigrationTask 可提供候选镜像。若已回退应用镜像，使用独立登记的候选迁移任务定义。[迁移环境](../alembic/env.py) · [迁移任务定义](../infra/aws/services.json)

从同环境栈输出取得 Cluster、PrivateSubnets、MigrationSecurity 和 MigrationTask。网络和命令覆盖 JSON 保存在证据目录。使用 PowerShell 7，分别为核对版本、执行降级和复核版本运行一次。每次都确认任务容器退出码与迁移日志。

~~~powershell
$network = @{ awsvpcConfiguration = @{
  subnets = @($PrivateSubnets -split ',')
  securityGroups = @($MigrationSecurity)
  assignPublicIp = 'DISABLED'
} }
$override = @{ containerOverrides = @(@{
  name = 'orfate'
  command = @('python', '-m', 'alembic', 'downgrade', '0023')
}) }
$network | ConvertTo-Json -Depth 6 | Set-Content -Encoding utf8NoBOM $NetworkFile
$override | ConvertTo-Json -Depth 6 | Set-Content -Encoding utf8NoBOM $OverrideFile

$run = aws ecs run-task --profile $ReleaseProfile --region $Region --cluster $Cluster `
  --task-definition $CandidateMigrationTask --launch-type FARGATE --platform-version 1.4.0 `
  --network-configuration "file://$NetworkFile" --overrides "file://$OverrideFile" --output json |
  ConvertFrom-Json
if ($LASTEXITCODE -or $run.failures.Count -or $run.tasks.Count -ne 1) { throw 'Migration task failed to start' }
$taskArn = $run.tasks[0].taskArn
aws ecs wait tasks-stopped --profile $ReleaseProfile --region $Region --cluster $Cluster --tasks $taskArn
if ($LASTEXITCODE) { throw 'Migration task did not stop as expected' }
$result = aws ecs describe-tasks --profile $ReleaseProfile --region $Region --cluster $Cluster `
  --tasks $taskArn --query 'tasks[0].containers[0].exitCode' --output json | ConvertFrom-Json
if ($LASTEXITCODE -or $null -eq $result -or $result -ne 0) { throw 'Migration task did not succeed' }
~~~

核对版本时将 command 数组最后两项替换为单个 current。迁移定义默认执行 upgrade head，降级须使用显式命令覆盖。如迁移失败，保留维护状态并检查专用任务日志。[ECS run-task][ecs-run]

4. 需要恢复快照时，从批准的恢复点恢复到新 RDS 实例。在隔离环境用旧应用核对 schema、业务计数与密文可读性，核对 Shopify 付款、退款、库存和待处理任务，确定丢失窗口与补录方式。再切换应用连接和任务配置，保留原库用于对账。[RDS 快照恢复][rds-restore] · [灾备流程](../infra/aws/README.md#备份与告警)
5. 恢复旧镜像、原定服务运行数和备份调度。通过数据库版本、服务健康、交易探测与主题验收后，按故障处置结论恢复受影响的开关。记录用时和剩余问题。

## 本地演练记录

Codex 于 2026-11-24（香港时间）使用 E7 的 `3930ce0` 作为旧版，F3 的 `f6714c2` 作为候选。两版分别从对应 Git 提交构建 Docker 镜像和 Shopify 主题 ZIP。在独立 Docker 内部网络中使用临时 PostgreSQL 16、Redis 7、回环主题服务与合成数据。五个进程使用 AWS 服务模板中的启动和健康探测命令，发布前生成临时数据库逻辑转储及摘要。

| 操作 | 用时 | 结果 |
| --- | ---: | --- |
| 关闭购物袋开关 | 5.922 秒 | 签名购物袋接口返回 503，签名探活仍为 200，候选主题关闭了购物袋入口。 |
| 切回上一版主题 | 0.438 秒 | 同一回环端口返回旧主题 CSS，摘要匹配旧版，购物袋保持关闭。 |
| 切回上一版服务器镜像 | 14.703 秒 | Storefront、Admin、Intake、Worker、Beat 运行旧镜像并通过探测。该旧镜像在 0024 上可启动并通过签名探测。 |
| 回退数据库并恢复进程 | 16.641 秒 | 停机完成 0024 → 0023，预检视图移除，两条演练记录均保留。五个进程恢复并通过探测。 |
| **完整本地回退** | **37.766 秒** | 自关闭开关到旧镜像、旧主题和旧 schema 的验证完成。 |
| 验证有损迁移保护 | 1.968 秒 | 另行验证 0023 → 0022 被拒绝，版本和演练记录保持原状。 |

[计时及摘要][report] · [运行日志][run-log] · [旧主题 ZIP][previous-zip] · [候选主题 ZIP][candidate-zip]

计时不含镜像构建和发布前备份制作。异地备份的数据库与媒体恢复见 [恢复演练记录](Recovery-drill.md)。

## AWS 测试环境实地回退演练记录（2026-12-06）

2026-12-06（台北时间）在 AWS `us-east-1` 测试账号（`045878926067`）对真实运行中的 `orfate-test-services` 与 `orfate-test-operations` 栈完成从当前版本 `6a9e601` 回退至上一已验证版本 `803879a`（同属 Alembic `0029` 兼容 schema），完成全 TLS 探活核验后平滑滚回 `6a9e601`。全程使用 `UsePreviousTemplate=True` 原地保留所有业务参数与栈标签，变更集审查仅允许不可变的 `AWS::ECS::TaskDefinition` 创建新修订，5 个 `AWS::ECS::Service` 与 `DailyBackupSchedule` 均为 `Replacement: False`。

| 阶段 | 时间（UTC）与耗时 | 实测结果与证据 |
| --- | --- | --- |
| 基线与 RDS PITR 核对 | `04:38Z` | 确认 `orfate-test-services` 运行 `6a9e601`（`@sha256:066280f1...`）、`orfate-test-operations` 运行 `backup-6a9e601`（`@sha256:087d93f8...`），上一版 `803879a` 双镜像（`@sha256:53db556a...` / `@sha256:5a0ca4b4...`）均在 ECR 可用；测试 RDS `orfate-test-foundation-v3-database-l9dlyw7s8rqb` 自动备份可用（`BackupRetentionPeriod=1`，自动快照 `2026-12-04-05-45` 与 `2026-12-05-08-52` 为 `available`，`LatestRestorableTime = 2026-12-06 04:32:23Z`）。 |
| **实地回退至 `803879a`** | `04:42:28Z → 04:45:45Z`<br>**总计 `197.13 秒`**（CFN `181.03s`） | 执行变更集 `f4-drill-rollback-services-803879a` 与 `f4-drill-rollback-ops-803879a`，双栈均达 `UPDATE_COMPLETE`。5 个 ECS 服务（`admin:8`、`beat:6`、`intake:6`、`storefront:9`、`worker:9`）均确认 `desired=1 / running=1 / pending=0`、容器 `HEALTHY` 且镜像切回 `803879a`；`orfate-test-operations-backup:6` 切回 `backup-803879a` 且 `BackupScheduleState=ENABLED`；3 组 ALB 目标组（`Admin` / `Intake` / `Storefront`）均 `healthy`。 |
| 回退版端到端 TLS 探活 | `04:46Z` | Windows 本机经 Tailscale 与公网全 TLS 直连复测全部通过：`admin-test` `/` 200 & `/admin/v1/auth/session` 401、`intake-test` `/healthz` 200、`api-test` `/` 404 & `/proxy/v1/ping` 403。 |
| **平滑滚回 `6a9e601`** | `04:48:19Z → 04:51:37Z`<br>**总计 `197.29 秒`**（CFN `181.06s`） | 执行变更集 `f4-drill-rollforward-services-6a9e601` 与 `f4-drill-rollforward-ops-6a9e601`，双栈均达 `UPDATE_COMPLETE`。5 个 ECS 服务（`admin:9`、`beat:7`、`intake:7`、`storefront:10`、`worker:10`）与 `orfate-test-operations-backup:7` 全部恢复至 `6a9e601` 且 `HEALTHY`，3 组 ALB 目标组均 `healthy`，`BackupScheduleState=ENABLED` 保持不变；Windows 全 TLS 复测通过。 |

**测试环境边界说明**：本次已完成 AWS 服务端与备份镜像的真实回退/滚回计时（约 **3 分 17 秒**）及 RDS 连续时间点恢复窗口确认；开发店已发布主题仍为 `Horizon`（草稿主题 `#160807059646` 未发布，故本次未触碰已发布主题），正式店主题切换回退与生产 RDS PITR 建新库演练留待生产上线前签署。

## 重现本地演练

提取两个提交到当前项目内的独立目录。Windows 上使用 Python tarfile 按 UTF-8 解包，保留算法目录原名。对两份源码分别运行 docker build，将镜像标记为下列标签。进入各自的 frontend/storefront，安装锁定依赖并运行 npm run package。已有同锁依赖时可用目录联接复用。运行器需要本地已有 postgres:16-alpine 和 redis:7-alpine。

~~~powershell
.venv/Scripts/python -m tools.rehearse_rollback `
  --previous-image orfate-f4:3930ce0 --candidate-image orfate-f4:f6714c2 `
  --previous-theme intake/workspace/f4/previous-utf8/frontend/storefront `
  --candidate-theme intake/workspace/f4/candidate-utf8/frontend/storefront
~~~

脚本在本地 Docker 临时网络和回环预览环境运行，结束时清理本轮容器与网络。计时与合成数据核验摘要写入 intake/workspace/f4/rehearsal-*/。[演练脚本](../tools/rehearse_rollback.py)

[phase-f]: <../../Orfate系统建设技术交接包V1.0.2/C.Orfate 系统AI实施指令/Orfate_系统实施指令_阶段F_v1.0.3.md#3-任务>
[vol6]: <../../Orfate系统建设技术交接包V1.0.2/A.Orfate 系统技术手册/Orfate_系统技术手册_卷6_实施与运维_v1.0.3.html#s6-2>
[shopify-themes]: https://help.shopify.com/en/manual/online-store/themes/managing-themes/publishing-themes
[aws-deploy]: https://docs.aws.amazon.com/cli/latest/reference/cloudformation/deploy.html
[ecs-stable]: https://docs.aws.amazon.com/cli/latest/reference/ecs/wait/services-stable.html
[ecs-run]: https://docs.aws.amazon.com/cli/latest/reference/ecs/run-task.html
[rds-restore]: https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/USER_RestoreFromSnapshot.html
[report]: ../intake/workspace/f4/rehearsal-0f5c352e/report.json
[run-log]: ../intake/workspace/f4/rehearsal.log
[previous-zip]: ../intake/workspace/f4/previous-utf8/frontend/storefront/dist/orfate-theme.zip
[candidate-zip]: ../intake/workspace/f4/candidate-utf8/frontend/storefront/dist/orfate-theme.zip
