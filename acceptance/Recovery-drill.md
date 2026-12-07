# 本地备份恢复演练

依据[卷 4 §14.3][vol4]和[卷 6 §4.7][vol6]。Codex 于 2026-11-24（香港时间）在当前项目用候选提交 `8828f90` 构建应用及备份镜像。演练使用两个临时 PostgreSQL 16 实例、独立的源和目标 Redis、Docker 内部网络及合成数据。对象存储收发由内存中的 S3 接口样例模拟。实际执行了项目备份程序、pg_dump、age、数据库备份下载校验及 pg_restore。

## 记录

| 核验项 | 结果 |
| --- | --- |
| 加密数据库备份 | 通过。用 role_backup 连续生成两份加密归档，备份状态均为成功。篡改下载内容后，现有拉取工具拒绝摘要不匹配的归档。 |
| 恢复到空库 | 通过。预建角色后用 role_migrate 解密并恢复到另一实例，用时 1.417 秒。验证版本 0024、原访客测算记录、附件记录及恢复点边界。备份后新增的合成记录没有进入恢复库。[PostgreSQL 恢复命令][pg-restore] |
| 附件版本 | 通过。重放首轮与增量两份加密清单，恢复 3 个历史版本，应用 1 个删除标记。当前附件的 SHA-256 与恢复库一致。 |
| 启动应用 | 通过。关闭源数据库、源店铺进程与源 Redis 后，用新 Redis 启动 Storefront、Admin、Intake、Worker、Beat，五个进程均通过服务模板的健康检查。启动到通过业务探测为 8.812 秒。 |
| 数据解密与入口 | 通过。恢复后签名探活成功。无签名请求返回 403。有签名但缺访客代码的读请求返回 404。携带原测试代码取回相同测算结果。用原幂等键重试仍是同一笔测算。 |
| 算法参考验收 | 同一候选的需求引擎 311 条无差异、产品构成参考 27 项通过。[算法日志][reference] |

备份阶段到恢复服务验证完成共 **12.609 秒**。镜像构建和初始造数在计时开始前完成。本地时长只反映这组样本和本机环境。演练使用临时密钥，输出仅保存校验摘要、计数和结论。[机器记录][report]

## 在本地重现

从仓库根运行以下 PowerShell 命令。镜像标签可在各自构建后按同一标签传给脚本。本地 Docker 需已有 postgres:16-alpine 与 redis:7-alpine。

~~~powershell
$Revision = git rev-parse --short HEAD
$AppImage = "orfate-recovery:$Revision"
$BackupImage = "orfate-recovery-backup:$Revision"
docker build -t $AppImage .
docker build -f infra/aws/backup.Dockerfile -t $BackupImage infra/aws
.venv/Scripts/python -m tools.rehearse_restore --application-image $AppImage --backup-image $BackupImage
.venv/Scripts/python -m tools.verify_reference
~~~

脚本只在本地 Docker 引擎创建临时资源。运行结束时清理本轮网络、容器及临时密钥。[演练脚本](../tools/rehearse_restore.py)

## 测试环境异地加密备份与离线恢复实测（2026-12-06）

2026-12-06（台北时间）在 AWS `us-east-1` 测试环境完成真实异地加密备份与本机离线解密恢复闭环（全程私钥保存在本机离线路径，未上传 AWS、未写入 Git）：

| 核验项 | 结果与证据 |
| --- | --- |
| 异地桶与对象锁 | Backblaze B2 `us-east-005` 私有加密桶 `orfate-test-offsite-backup`（endpoint `https://s3.us-east-005.backblazeb2.com`），已开启 S3 Object Lock（无桶级默认保留，由备份程序按对象分别写入 `COMPLIANCE` 保留期），绑定单桶最小权限 Application Key。 |
| 首次真实 ECS 备份 | 为测试 RDS 初始化 `role_backup`（只读导出）与 `role_backup_report`（仅 `settings`/`alerts` 状态回写），将 8 项配置写入 Secrets Manager `orfate/test/ecs/backup`（临时私网 CloudShell `orfate-test-backup-init` 用毕删除清零）。手动触发 `orfate-test-operations-backup:5`（任务 `2cc75c7487b24042b30ff24090673287`）退出码 `0`，日志输出 `backup_success`，CloudWatch 收到 `Orfate/orfate-test-operations` / `BackupSucceeded = 1.0`（`2026-12-06T04:22Z`）。 |
| 异地落盘与 `COMPLIANCE` 校验 | Backblaze B2 确认落盘 **7 个 `COMPLIANCE` 锁定 + SHA-256 校验**密文对象：数据库归档 `database/daily/2026-12-06/042132.dump.age`（`29,257,015` 字节，保留至 `2027-01-05`，SHA-256 `eb2261dbd279cbbe69fda9ab7b5e6a59c35dbb166816d247a997ad699ccdf8c3`），以及 5 个加密媒体对象与 `media/2026-12-06/042132/manifest.age`（`2,030` 字节，保留至 `2028-12-05`，SHA-256 `2b1310207e95401bcb80403850fb13d83cbe3ba32266e95a1b4a8664b2049a57`）。 |
| 每日定时调度 | CloudFormation 变更集 `enable-staging-backup-schedule` 更新 `orfate-test-operations` 至 `UPDATE_COMPLETE`（`BackupScheduleState=ENABLED`，无资源替换）。 |
| `pull_backup.py` 拉取与离线解密恢复 | 本机通过 `infra/aws/pull_backup.py` 直连 Backblaze B2 校验 `COMPLIANCE` 锁与 SHA-256 并拉取两份密文；在隔离 Docker 网络内以离线 `age` 私钥（只读挂载、内存解密不落明文）解密数据库归档（`0.222s`，明文 `29,249,679` 字节）并通过 `pg_restore --no-owner --exit-on-error --single-transaction` 恢复至空 `postgres:16-alpine` 容器，耗时 **`2.254s`**（解密 + 恢复合计 **`2.476s`**）。核验 `alembic_version = 0029`、`products = 6`（含全部 5 款已同步 Shopify 的五行手串 `ORFATE-DEV-TEST-PIECE` / `ORF-DEMO-WOOD-01` / `ORF-DEMO-FIRE-01` / `ORF-DEMO-EARTH-01` / `ORF-DEMO-WATER-01`）、`readings = 3`、`guest_readings = 1`、`orders = 3`、`media_files = 4`、`settings = 1`；解密媒体清单（`0.005s`）核验 5 条有效对象记录（`catalog-uploads/` 及 4 张天然石样图）与 `0` 条删除标记。演练后临时容器、网络及拉取密文已全部清理。 |

## 测试环境 `0031` 异地备份与 5/5 隔离全链路恢复实测（2026-12-07，工单 04）

2026-12-07（台北时间）在将 `804e315`（Alembic `0031`）经 `Orfate AWS release` Run `47725190537` 发布至 AWS `us-east-1` 测试环境后，补齐了 `0031` 样本与 F1 `backup.recovery_drill` 全部 5/5 校验项（`database`、`media`、`services`、`decrypted_fields`、`smoke_tests`）：

| 核验项 | 结果与证据 |
|---|---|
| `0031` 真实 ECS 备份 | 手动触发 `orfate-test-operations-backup:14`（任务 `3d127e3aa2464020a50384b4e589bca1`）退出码 `0`；Backblaze B2 `orfate-test-offsite-backup` 落盘 `COMPLIANCE` 锁定加密数据库归档 `database/daily/2026-12-07/010445.dump.age`（`29,295,972` 字节，保留 30 天）与增量媒体清单 `media/2026-12-07/010445/manifest.age`（`202` 字节，保留 730 天，本轮 0 新增/0 删除标记）。 |
| `pull_backup.py` 拉取与内存解密恢复 | 通过 `infra/aws/pull_backup.py` 校验 `COMPLIANCE` 对象锁与 SHA-256；在本机隔离临时 PostgreSQL `16.16` 集群中预建全部数据库角色后，以 `~/.orfate-staging-keys/orfate-test-backup.age.key` 内存管道解密（零明文落盘）并 `pg_restore --no-owner --exit-on-error --single-transaction`，总耗时 **`0.42s`**；媒体清单内存解密 `0.015s`。 |
| `0031` 结构、权限与密文字段核验 | 恢复库确认 `alembic_version = 0031`、`products = 8`、`variants = 12`、`readings = 8`、`guest_readings = 4`、`orders = 3`、`order_items = 4`、`pieces = 3`、`media_files = 4`、`ai_copy_versions = 2`、`settings = 3`、`staff = 2`；`points_ledger` 四角色（`role_storefront`/`role_admin`/`role_worker`/`role_readonly`）`SELECT` 授权均为 `true`、`uq_points_ledger_historical_backfill = true`、`public.delete_customer_account = true`；以测试环境同源密钥内存解密 `readings.result_enc` 成功（`key_count = 10`，未打印任何 PII）。 |
| 五进程启动与冒烟（`services` + `smoke_tests`） | 对接隔离恢复库与临时本地 Redis `8.12.1` 拉起 Storefront、Admin、Intake、Celery Worker 与 Celery Beat 全部 5 进程，启动并健康就绪耗时 **`9.26s`**（三 HTTP 服务 `/healthz = 200`、Worker `inspect ping = pong`、Beat 运行正常）；冒烟验证签名 `/proxy/v1/ping = 200`、未签名 `/proxy/v1/me = 403`、未认证 `/admin/v1/customers`、`/admin/v1/sales/orders`、`/admin/v1/system/settings` 均为 `401`。全流程 RTO **`37.661s`**（目标 ≤ 8 小时），演练完毕立即停止全部临时进程并删除临时目录与拉取归档。 |

## 测试环境签署（剩余生产前项）

1. 从获批异地桶读取锁定归档并校验密文摘要。用隔离账户的空库及私有版本化桶恢复。按清单核对附件版本、删除标记和实际对象访问，抽检数据库加密字段能用历史密钥解密。[异地备份流程](../infra/aws/README.md#备份与告警) · [S3 版本列表][s3-versions]
2. 启动五个服务，核对签名、数据边界、幂等与业务探测。运行卷 2 验收用例，再复核告警通知、对象锁和跨供应商传输。
3. 记录实际完成时刻、时间点恢复的数据丢失窗口和新环境恢复用时，核对 5 分钟 RPO 与 8 小时 RTO。AWS RDS、KMS、真实附件桶及异地供应商证据仍待验证。环境演练完成后，把结果填入 F1 证据中的 restore_drill。[F1 证据要求](../tools/preflight/README.md)

[vol4]: <../../Orfate系统建设技术交接包V1.0.2/A.Orfate 系统技术手册/Orfate_系统技术手册_卷4_Orfate服务器_v1.0.5.html#s14-3>
[vol6]: <../../Orfate系统建设技术交接包V1.0.2/A.Orfate 系统技术手册/Orfate_系统技术手册_卷6_实施与运维_v1.0.3.html#s4-7>
[pg-restore]: https://www.postgresql.org/docs/16/app-pgrestore.html
[s3-versions]: https://docs.aws.amazon.com/AmazonS3/latest/API/API_ListObjectVersions.html
[report]: ../intake/workspace/recovery/report.json
[reference]: ../intake/workspace/recovery/reference.log
