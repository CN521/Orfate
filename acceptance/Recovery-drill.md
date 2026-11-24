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

## 测试环境签署

1. 从获批异地桶读取锁定归档并校验密文摘要。用隔离账户的空库及私有版本化桶恢复。按清单核对附件版本、删除标记和实际对象访问，抽检数据库加密字段能用历史密钥解密。[异地备份流程](../infra/aws/README.md#备份与告警) · [S3 版本列表][s3-versions]
2. 启动五个服务，核对签名、数据边界、幂等与业务探测。运行卷 2 验收用例，再复核告警通知、对象锁和跨供应商传输。
3. 记录实际完成时刻、时间点恢复的数据丢失窗口和新环境恢复用时，核对 5 分钟 RPO 与 8 小时 RTO。AWS RDS、KMS、真实附件桶及异地供应商证据仍待验证。环境演练完成后，把结果填入 F1 证据中的 restore_drill。[F1 证据要求](../tools/preflight/README.md)

[vol4]: <../../Orfate系统建设技术交接包V1.0.2/A.Orfate 系统技术手册/Orfate_系统技术手册_卷4_Orfate服务器_v1.0.5.html#s14-3>
[vol6]: <../../Orfate系统建设技术交接包V1.0.2/A.Orfate 系统技术手册/Orfate_系统技术手册_卷6_实施与运维_v1.0.3.html#s4-7>
[pg-restore]: https://www.postgresql.org/docs/16/app-pgrestore.html
[s3-versions]: https://docs.aws.amazon.com/AmazonS3/latest/API/API_ListObjectVersions.html
[report]: ../intake/workspace/recovery/report.json
[reference]: ../intake/workspace/recovery/reference.log
