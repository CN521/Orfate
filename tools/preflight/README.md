# F1 上线前只读检查

由对应环境的运维人员收集证据，用报表账号执行。脚本输出检查结论、计数、受控配置名称和业务对外编号。生产数据库使用配置了 `sslmode=verify-full` 的只读副本，脚本要求登录用户与当前用户均为 `role_readonly`，并使用只读事务。迁移 `0024` 部署后可查询专用视图，包括阶段 E 的订单留存查询。

在项目目录运行本地检查。数据库连接从 `ORFATE_PREFLIGHT_DATABASE_URL` 读取。主题检查沿用店铺的 Playwright 和 Chrome。

```powershell
python -m tools.preflight
```

检查测试或生产发布候选时，指定证据文件与导出的候选样式表。让证据文件和导出的样式表位于 Git 忽略的本地目录。使用 `--environment staging` 检查测试环境，用 `--environment production` 检查生产证据。Playwright 自带 Chromium 或 Edge 可选 `--browser chromium` 或 `--browser msedge`。

```powershell
python -m tools.preflight --environment staging --evidence intake/workspace/f1/evidence.json --theme-css intake/workspace/f1/orfate.css
```

退出码 `0` 表示所列检查全部通过，`1` 表示发现差异，`2` 表示仍有待核验项。报告中的 `unverified` 需要补证据或修复读取环境。本地状态用于本地验收。生产发布还需按卷 6 完成阶段 E 联调、恢复演练和人工验收。

## 证据准备

以 [证据模板](evidence.example.json) 为起点。填实际环境、24 小时内采集时间、部署的 Git 完整提交编号，以及正式主题候选中实际生效样式表的 SHA-256。主题使用多张样式表时，按实际加载顺序合并。脚本在 1440、834、390 像素宽度下核对 12 种配色的生效变量，并检查原色深色按钮。

| 项目 | 证据来源 |
|---|---|
| `runtime` | 按 [参数基线](runtime_baseline.json) 的单位填入有效参数，例如运行时配置、镜像版本对应的常量和 AWS 监控规则。缺少有效配置的键可省略。D7、D9、D25、D28 中待决的业务值另行确认。数据库同时核对 `pieces.numbering`、紧急停止默认状态及生效审批规则。 |
| `network` | 将公网 ALB 每个监听器的 `describe-listeners` 条目及其全部 `describe-rules` 条目分别放入 `listeners[].listener` 和 `listeners[].rules`。将实际 ALB 的所有安全组条目放入 `security_groups`，填写店铺目标组 ARN。将授权外部探测的状态码及公网资产清点结果填入 `public_probes` 与 `perimeter_review`。如存在其他对外入口，将其纳入清点。对管理、录入与健康路径核对 404，店铺代理 GET 与 Shopify 回调 POST 使用未签名的探测，核对 401 或 403。[AWS ALB 规则字段](https://docs.aws.amazon.com/boto3/latest/reference/services/elbv2/client/describe_rules.html) |
| `secrets` | 对 `storefront`、`admin`、`intake`、`worker`、`beat`、`migration`、`backup` 分别保存 `configured_arn`、`describe` 和 `list_versions`，分别来自实际发布配置、`DescribeSecret` 与完整分页的 `ListSecretVersionIds`。从实际 ECS 任务定义导出 `injection`，其中 `environment_names` 只含普通变量的名称，`secrets` 只含 `name` 与 `valueFrom`。脚本检查当前有效版本、凭证来源及普通环境变量中的凭证名。[Secrets Manager 元数据说明](https://docs.aws.amazon.com/secretsmanager/latest/apireference/API_DescribeSecret.html) |
| `secret_scan` | 填同一发布提交的 CI 凭证扫描结论。现有 CI 使用 `gitleaks git` 和 `--redact=100` 扫描 Git 历史。证据仅含提交编号、范围、工具和发现数量。 |
| `offsite` | 放入异地桶 `GetObjectLockConfiguration` 结果与最近一次成功的数据库备份、媒体清单两份 `HeadObject` 元数据。数据库填 `daily` 或 `monthly`，媒体填 `media`。通过锁定模式、保留时间、对象时效和大小验证这两个样本，数据库和媒体两项备份任务状态另从报表视图读取。[S3 对象保留字段](https://docs.aws.amazon.com/AmazonS3/latest/API/API_ObjectLockRetention.html) |
| `restore_drill` | 填演练完成时间、实测 `rpo_seconds` 与 `rto_seconds`，以及 `checks` 中的 `database`、`media`、`services`、`decrypted_fields` 和 `smoke_tests` 五项结论。使用最近一季度的演练记录。 |

目录检查按已上架商品的有效构成计算覆盖，每种元素至少要有一件严格占首位的商品。编号检查统计已分配号码，软删除仍保留其号码。历史号段按现存首号核对，当前号段按编号设置核对。空目录会报缺少元素覆盖。订单留存检查沿用阶段 E 的条件，空订单库会在报告显示登记订单数为零。

需要单独查看订单留存缺项时，可用同一个报表 DSN 执行 `python -m tools.audit_order_retention`，结果为空数组表示该环境没有匹配到缺项。
