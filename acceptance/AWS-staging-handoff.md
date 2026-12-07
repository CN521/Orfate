# Orfate AWS 测试环境交接

交接日期为 2026-12-04（台北时间）。唯一同步分支为 `CN521/Orfate` 的 `origin/feat/antigravity-continue`。接手先 `git fetch origin`、`git pull --ff-only`，查阅最近 5 条提交及 [F2 记录](F2-verification.md)、[F3 记录](F3-acceptance.md)。部署和推送按轮班制执行。

## 当前环境

- AWS `us-east-1` 的 7 套测试栈已全部就绪：`orfate-test-network`、`orfate-test-tailscale`、`orfate-test-foundation-prerequisites`、`orfate-test-foundation-v3`、`orfate-test-application-key`、`orfate-test-services` 和 `orfate-test-operations`（`CREATE_COMPLETE`，11 个资源，`BackupScheduleState=DISABLED`、`StorefrontProbeUrl=""`，3 条 CloudWatch 告警就绪，占位密钥 `orfate/test/ecs/backup` 由存储 KMS 密钥加密）。RDS 已迁移至 `0029`，测试自动备份保留 1 天。Redis、内外 ALB、ACM 和 Tailscale 私网通路已验证。
- `orfate-test-services` 沿用 GitHub `Orfate AWS release`（Run `47365726702`）发布的 `1311f7f` 镜像。2026-12-04 夜间缩容后，于 2026-12-05 通过专用变更集恢复 `ActivateServices=true`，五个 ECS 服务各 1 期望、1 运行、0 等待，三组 ALB 目标均健康。已验证保留原模板、镜像、其他参数和栈级标签。`StorefrontAccountsEnabled=true`、`StorefrontCommerceEnabled=true`、`ShopifyIdentityProbe=false`、`ShopifyLocationId=gid://shopify/Location/90572259518`、`ShopifyPublicationId=gid://shopify/Publication/219110736062`。[恢复记录](#2026-12-05-测试服务恢复)
- 六份 ECS 运行配置保存于 AWS Secrets Manager `orfate/test/ecs/`。Storefront 和 Worker 的 Shopify 凭据已写入和回读核验，配对的是 `Orfate Dev` 应用和开发店 `orfate-dev-bpug5ck1.myshopify.com`。后台的 `ORFATE_ADMIN_DATABASE_URL` 已改为 `postgresql://` 并经实测生效；`storefront`、`worker`、`admin` 三份测试密钥均已写入同源测试专用 32 字节 `ORFATE_LOCAL_READING_KEY`。测试域名解析已就绪（私网走 Route 53 私有托管区 + Tailscale Split DNS，公网 `api-test` 走 Cloudflare DNS only）；开发店 `orfate-dev-10`（13 项权限已授权）的 App Proxy 指向 `https://api-test.zhonghaohao.win/proxy` 并通过 V10a/V10b 实测与访客测算落库回读，旧 ngrok Webhook 已删除，开发店现仅保留 6 条指向 `https://api-test.zhonghaohao.win/webhooks/shopify` 的 Webhook 订阅；生产环境配置尚未切换。
- 服务栈当前运行 `803879a` 经 GitHub Actions CI/CD（Run `47502333408`）自动发布的测试应用镜像（前置经变更集 `grant-catalog-upload-s3-iam-v2` 为 `AdminRuntimeRole`/`WorkerRuntimeRole` 增补 `catalog-uploads/*` S3 与 KMS 最小权限），摘要为 `sha256:53db556af9f749f2e89ec0ba39ae4f84e50384a2804ed9e94cf324ab54a10358`。备份镜像摘要为 `sha256:5a0ca4b415a3c80daf122ffda34a38a612881afe8822a3ccdaf415cba6fdfc81`。镜像在 `orfate-test-foundation-v3` 输出的 ECR。
- **交接注意事项**：`infra/aws/release.py` 已内置 `compact_template()`（自动压缩 `services.json` 至 28,969 字节 < 51,200 上限）与 `stack_tags()`（自动透传现有栈级 `--tags`，防止清空标签）。GitHub Actions OIDC 测试发布角色为 `arn:aws:iam::045878926067:role/orfate-test-release`（信任策略严格限定不可变 ID `repo:CN521@50309542/Orfate@1478791413:environment:test`）；GitHub `test` 环境已锁定仅允许 `main` 分支部署（策略 ID `69513975`）。私有免费仓库的 `main` 分支保护返回 HTTP 403，正式上线前需升级 GitHub 计划启用分支保护与 `production` 审批人。

## 已完成的修复与本轮核验（Antigravity · 2026-12-04）

1. 核对 `orfate-test-services` 启动前为 `UPDATE_ROLLBACK_COMPLETE` 且五个服务均为 0 任务，核对修复模板 `infra/aws/services.json`（Worker 健康检查总超时 20 秒）紧凑 JSON SHA-256 为 `5e2621b2bbcb46edc8788c03ac42f0b816b989d5cba1e7eccdec0b0fcda6751c`。
2. 创建并审阅变更集 `activate-staging-5-tasks-92ad965`（`ActivateServices=true`，沿用其余参数与镜像摘要）：仅包含 5 个 ECS 服务 `DesiredCount` 0 → 1、`WorkerTask` 新修订（`:2`）及 `WorkerService` 任务定义指向更新，无非预期或破坏性替换。
3. 执行变更集并等待 `UPDATE_COMPLETE`；确认 5 个 ECS 服务均 1 运行、0 等待且任务/容器均 `HEALTHY`，三个 ALB 目标组均 1 个端口 8000 `healthy` 目标。
4. 经用户确认后完成私网与公网域名解析并实测通过（Windows 不再依赖 `--connect-to`，启用完整 TLS 校验）：
   - AWS Route 53 私有托管区 `admin-test.zhonghaohao.win`（`Z0807961YVVHPG8LVZ1I`）与 `intake-test.zhonghaohao.win`（`Z090451429S09WK77AF1U`）关联测试 VPC 指向内网 ALB；`orfate-test-router` 通告 `10.70.0.2/32`；Tailscale 批准路由、追加仅限 `10.70.0.2:53`（UDP/TCP）的 Grant 并配置两域 Split DNS；公网 `1.1.1.1` 确认无私网域名记录。
   - Cloudflare 为 `api-test.zhonghaohao.win` 添加 DNS only（灰云）CNAME 指向公网 ALB。
   - 直连探测全通过：`https://admin-test.zhonghaohao.win/` → 200、未登录 `/admin/v1/auth/session` → 401（`login_required`）、`https://intake-test.zhonghaohao.win/healthz` → 200（`{"status":"ok"}`）、`https://api-test.zhonghaohao.win/` → 404、未签名 `/proxy/v1/ping` → 403（`app_proxy_signature_invalid`）。
5. 经临时私网 CloudShell（`orfate-test-bootstrap`，`PrivateSubnetA` + `DbOperatorSecurityGroupId`，用毕已删脚本并移除临时环境）由用户隐藏输入密码初始化首个测试超管 `owner-test`（`id=1`、`super_admin`、`webauthn`、`active`）。用户已在真实 Chrome 浏览器经 Tailscale 访问 `https://admin-test.zhonghaohao.win/` 完成登录与 WebAuthn Passkey 绑定。
6. 在 Shopify Dev Dashboard 发布 `orfate-dev-9`（ID `1279199608833`），将 `Orfate Dev` 的 App Proxy 目标切换至 `https://api-test.zhonghaohao.win/proxy`（原有权限与配置不变）。开发店实测 V10a `/apps/orfate/v1/ping` 返回 HTTP 200 `{"status":"ok"}`；经变更集 `enable-identity-probe-v10b` 临时开启 `ShopifyIdentityProbe=true` 完成 V10b 三态实测（访客 `empty` → 顾客登录 `present` → 退出后 `empty`，均 HTTP 200）；随后经 `disable-identity-probe-v10b` 恢复 `ShopifyIdentityProbe=false` 并确认 `/apps/orfate/v1/identity-probe` 恢复 HTTP 404、`ping` 保持 HTTP 200。
7. 在 `infra/aws/services.json` 新增默认 `false` 的 `StorefrontAccountsEnabled` 与 `StorefrontCommerceEnabled` 参数（通过 `StorefrontCommerce` 条件保护 `ORFATE_LOCAL_READING_KEY`），通过 4 区 `cfn-lint`、Ruff 及 7 项 AWS 发布测试。在 AWS Secrets Manager 为 `storefront`、`worker`、`admin` 写入同源测试用 `ORFATE_LOCAL_READING_KEY`，执行变更集 `enable-staging-storefront-commerce` 达到 `UPDATE_COMPLETE`。开发店 `Orfate v2.7.5` 直连 AWS 实测：`GET /apps/orfate/v1/me` 返回 401、`GET /apps/orfate/v1/places?q=New+York&country=US` 返回 200、虚构测算 `POST /apps/orfate/v1/readings` 返回 200（`14ed1761-3389-4b69-b721-b4ebf584c6de`，Water）且刷新凭访客码从 AWS 测试 RDS 完整恢复。公网未签名 `POST /webhooks/shopify` 返回 401。
8. 在 Dev Dashboard 发布 `orfate-dev-10`（ID `1279259213825`）补齐 `read_customers`、`read_discounts`、`read_publications`、`write_publications` 并在开发店完成授权；删除旧 ngrok `ORDERS_PAID` 订阅（`1916294267070`），保留并补齐 6 条指向 `https://api-test.zhonghaohao.win/webhooks/shopify` 的订阅（`ORDERS_PAID`、`FULFILLMENTS_UPDATE`、`PRODUCTS_UPDATE`、`INVENTORY_LEVELS_UPDATE`、`CUSTOMERS_UPDATE`、`DISCOUNTS_UPDATE`）。实测客户端凭证令牌查询 `publications`、`products`、`customers`、`discountNodes` 零 `ACCESS_DENIED`，取得 Online Store `ShopifyPublicationId`（`gid://shopify/Publication/219110736062`）并经变更集 `set-staging-publication-id` 更新至 `orfate-test-services`（`UPDATE_COMPLETE`）。
9. 在 AWS `us-east-1` 创建 KMS 加密占位项 `orfate/test/ecs/backup` 并经变更集 `create-staging-operations-disabled` 部署 `orfate-test-operations`（`CREATE_COMPLETE`，11 个资源，`BackupScheduleState=DISABLED`、`StorefrontProbeUrl=""`）。在开发店后台对 `Orfate Test Piece` 执行无损临时标签增删触发两次真实 `products/update` Webhook：`StorefrontLogs` 于 `09:03:11.448Z` 与 `09:03:36.132Z` 记录 `POST -> 200 OK`，`WorkerLogs` 同步消费，`08:48Z` 以来双日志组均 0 `ERROR`。
10. 在 AWS 创建 GitHub OIDC 提供商（`token.actions.githubusercontent.com`）与最小权限角色 `orfate-test-release`（信任策略锁定 `repo:CN521/Orfate:environment:test`，策略 `OrfateTestReleasePolicy`）；在 GitHub `CN521/Orfate` 创建 `test` Environment 并写入、回读全部 6 个 `ORFATE_AWS_*` 发布变量。
11. 完成开发店直连 AWS 首笔端到端真实交易闭环：对齐 `Orfate Test Piece`（`ORFATE-DEV-TEST-PIECE`）可售 1 件后，访客在前台加购、确认 USD 56.00 报价并下单（`OF-69364DCF72E34E1A8D4B3E4F76B987BE`），AWS Worker 自动生成 Shopify 草稿付款链接；用户完成 Bogus Gateway USD 56.00 模拟支付后，Shopify 实投 `orders/paid` Webhook 至 AWS 消费落库。前台显示 `Payment received.` 且访客查单 200 显示 `Paid`；AWS 测试 RDS 确认订单为 `paid`（`gid://shopify/Order/8633988841662`、`has_payment_url=false`）、可售库存 1 → 0、`webhook_events` 四类共 9 条全部 `processed`。临时 `orfate-test-seed` 私网环境已删除；生产环境未改动。

## Codex 接班复核

已核实云端模板、服务健康和私网入口。首次 GitHub 发布前仍需保护 `main`、限定 `test` 环境来源并收敛 IAM。两个 SNS 主题暂无订阅，CloudWatch 发布所需的 KMS 授权待补。证据详见 [F2 复核](F2-verification.md#法务网络和灾备)。

## 2026-12-04 Codex 续班交接

接手 `CN521/Orfate` 的 `feat/antigravity-continue`。先按 [AGENTS.md](../AGENTS.md) 检查工作树和远端，再读 [项目状态](../docs/PROJECT_STATUS.md)、[架构](../docs/ARCHITECTURE.md) 及 [F2 V10c 实测](F2-verification.md#上传与响应延迟)。

### 已完成

- Shopify 开发店的 `/pages/aftersales` 已建立，使用默认页面模板。默认与专用模板复用 `snippets/aftersales-page.liquid`。售后开关只在 `Orfate v2.7.5` 草稿主题（`160807059646`）开启，Horizon 仍是已发布主题。
- AWS `us-east-1` 测试 RDS 保留一笔专用合成已送达订单 `OF-CA9035AB59734C168362736995DB2DC3`，有三件商品和三条已提交的售后记录。开发店顾客登录后，经 Shopify App Proxy 可看到这些记录。2 MiB 照片、12 MiB MP4、16 MiB 混合包均上传成功。混合包首试断开，同一表单和幂等键重试返回 HTTP 200，耗时 24.51 秒。视频首开失败，重载后播完 20 秒，并从片尾拖回约第 7 秒。Chrome 收到 HTTP 206 及匹配的 `Content-Range`。
- Theme Check 为 0 错误、0 警告。订单、售后、结账定向 Playwright 8 项通过。本地售后在一次性 PostgreSQL 和 Redis 上 9 项通过。样本在本机 gitignored 的 `intake/workspace/v10c-aws-20261204/`，在其他机器可用合成 JPEG 和可播放 MP4 重建。

### 2026-12-04 Antigravity 续班进展（V10c 全部收尾）

- **付款轮询中断与手动恢复**：已核对开发店稳定入口 `/apps/orfate/v1/ping`（200）及测试顾客登录态 `/apps/orfate/v1/me`（200），复用 `orfate-test-v10c-poll` 写入隔离合成报价/订单（`order_id=3`、`OF-AA10C0021EECFD4CB3448DA2D93B60BD`、`quote_id=66aa35b4-4777-4662-96f9-df2df92db16c`，零库存预留、`not_before=+24h` 避免派单）。Chrome 在 `/pages/checkout` 实测 6 次自动轮询 `preparing` 后呈现 `Check payment status`；离线点击触发 `GET /apps/orfate/v1/checkout/payment` `net::ERR_INTERNET_DISCONNECTED`，按钮保留且无重复 `POST /checkout`；切为 `ready` 并取消离线后再次点击，页面即恢复 `Your payment link is ready. Continue to Shopify payment`。验毕已清理合成记录并删除 `orfate-test-v10c-poll`。
- **受控延迟与代理超时上限**：经用户批准采用零代码改动方案，在测试环境临时部署 HMAC 鉴权 Lambda（`orfate-tmp-v10c-latency`）+ 公网 ALB 优先级 5 规则（`/proxy/v1/latency-probe`，实查公网 ALB `idle_timeout` 为 60 秒）配对实测：开发店 App Proxy `0/5/15/30/45/55` 秒均返回 HTTP 200，`65` 秒返回 HTTP 504（`Request timed out`）；直连公网 ALB 对照组未签名返回 403，已签名 `0/5/30/55/65` 秒均返回 HTTP 200（`65s` 为 `65.037s`）。实证 Shopify App Proxy 超时上限位于 55–65 秒（约 60 秒）。测毕已立即删除全部临时 AWS 资源（监听规则、目标组、Lambda、日志组、IAM 角色），直连与经 App Proxy 访问 `/latency-probe?delay=0` 均确认恢复 HTTP 404，`/apps/orfate/v1/ping` 保持 HTTP 200。
- **V10a / V10b / V10c 全部验收闭环**，当前 AWS 测试环境无任何残留临时探针或 VPC CloudShell 环境。
- **发布与告警前置安全收敛（2026-12-04 晚）**：
  - `infra/aws/foundation-prerequisites.json` 为 `StorageKey` 新增 `AllowCloudWatchAlarmEncryption` 并经 `allow-cloudwatch-kms-sns` 原地更新 `orfate-test-foundation-prerequisites` 达到 `UPDATE_COMPLETE`（回读验证生效，`RedisAuthSecret` 版本未变）。
  - 收敛 `orfate-test-release` OIDC 角色内联策略：移除 `iam:PutRolePolicy`、`ecs:RunTask` 严格限定 `orfate-test-services-migration:*` + `ecs:cluster` 条件、`iam:PassRole` 按目标服务拆分，4 项 `iam simulate-principal-policy` 正反模拟全部通过。
  - `infra/aws/release.py` 增加 `compact_template()`，自动将 CloudFormation 模板压缩为紧凑 JSON 后发布（`services.json` 28,969 字节 < 51,200 字节上限）；六套模板四区 `cfn-lint`、`ruff` 及 9 项 `tests/test_aws_release.py` 全部通过。
- **首次 GitHub Actions CI + AWS `test` OIDC 自动发布验收（2026-12-04 晚）**：
  - 建立远端 `main` 并切为默认分支，将 GitHub `test` 环境 `deployment_branch_policy` 锁定为仅允许 `main`（策略 ID `69513975`；私有免费仓库的 `main` 分支保护返回 HTTP 403，生产上线前需升级 GitHub 计划）。
  - 依次解决实跑中发现的 5 项真实问题：`.gitleaksignore` 精确忽略 2 条 `"orfate.guest-bag.v1"` 历史误报（`03fdbfa`）、`ci.yml` 增加 `--retry-all-errors` 修复 `docker-proxy` 启动瞬态 TCP RST（`ee5ad5f`）、`orfate-test-release` 信任策略精准锁定不可变 ID `sub`（`repo:CN521@50309542/Orfate@1478791413:environment:test`）、`release.py` 新增 `stack_tags()` 自动保留现有栈级 `--tags`（`1311f7f`，10/10 单测通过），以及 `OrfateTestReleasePolicy` 补齐最小 EC2 只读校验 / `orfate-test-*` ECS 打标 / 仅限 `BackupSchedulerRole-*` 的 `iam:PutRolePolicy`。
  - 提交 `1311f7f` 端到端绿灯：`Orfate CI` Run `47364610718` 双作业全绿；`Orfate AWS release` Run `47365726702` 的 `verified-ci`（5s）与 `test`（7m49s）全部成功，推送新镜像 `sha256:fcb866e8...` / `sha256:c1db328a...`、迁移完成、`orfate-test-services`（5 服务 + 3 ALB 健康）与 `orfate-test-operations` 更新完成，`production` 作业于审批检查安全阻断（1s）；发布后 Windows 全 TLS 复测全通过（`admin-test` 200/401、`intake-test` 200、`api-test` 404/403）。

### 历史交接快照（2026-12-04 Codex 交班待办，上述续班已全部清零）

- 原待办 1–3（V10c 付款轮询降级与恢复、受控延迟/超时上限、清理 `orfate-test-v10c-poll`）已全部验收关闭并拆除临时云资源；仅“产品经理独立账号的 Tailscale 实机体验”保留至下节待办。

## 2026-12-04 23:50 Antigravity 交班（供 Codex / 下一班接手）

- **Git 与分支状态**：
  - 仓库：`CN521/Orfate`（私有库），默认分支已切换为 `main`，接力分支仍为 `origin/feat/antigravity-continue`；交班时 `origin/feat/antigravity-continue` 与 `origin/main` 同步对齐，工作树干净（`git status --porcelain=v1 --untracked-files=all` 为空）。
  - 本轮关键提交链路：`82bf0d8`（V10c 付款轮询恢复）→ `70aded9`（V10c 受控延迟与 60s 代理超时上限）→ `4b0c355`（KMS CloudWatch 授权 + OIDC 策略收敛 + `compact_template()`）→ `03fdbfa`（`.gitleaksignore` 2 条历史误报）→ `ee5ad5f`（`ci.yml` `--retry-all-errors`）→ `1311f7f`（`release.py` `stack_tags()` 保留栈标签）→ `41d76b4`（CI/CD 验收文档）→ `ab11814`（测试 ECS 缩容记录）。
- **AWS `us-east-1` 测试环境实时状态**：
  - 7 套测试栈均处于完成态，**无任何残留临时探针、临时 Lambda 或临时私网 CloudShell 环境**。
  - **`orfate-test-services` 已缩容省费**：`ActivateServices=false`（变更集 `scale-down-staging-0-tasks`，`UPDATE_COMPLETE`），5 个 ECS 服务均为 `desired=0 / running=0 / pending=0`，Fargate 计算费已暂停；其余模板、镜像摘要（应用 `sha256:fcb866e8...` / 备份 `sha256:c1db328a...`）、业务开关（`StorefrontAccountsEnabled=true`、`StorefrontCommerceEnabled=true`、`ShopifyIdentityProbe=false`）、RDS（Alembic `0029`）、Redis、DNS、Secrets Manager、栈级标签（`Project=Orfate`、`Environment=test`）全部保留。
  - **拉起方式**：下次联调或产品经理体验前，执行变更集将 `ActivateServices` 设为 `true`（务必保留原参数与栈标签），或直接触发 `gh workflow run release.yml --repo CN521/Orfate --ref main` 即可自动滚动拉起 5 个服务并通过 5 服务 / 3 ALB 目标健康检查。
  - 测试 RDS 现存两条已核验业务记录：`id=1`（`OF-69364DCF72E34E1A8D4B3E4F76B987BE`，`paid`，测试交易闭环）与 `id=2`（`OF-CA9035AB59734C168362736995DB2DC3`，`delivered`，`customer_id=1`，3 条售后记录）；V10c 轮询合成记录 `id=3` 已删除。
- **CI/CD 与 GitHub 状态**：
  - `Orfate CI`（Run `47364610718`，提交 `1311f7f`）双作业（`checks` + `image`）100% 全绿。
  - `Orfate AWS release`（Run `47365726702`，提交 `1311f7f`）`verified-ci` 与 `test`（7m49s）端到端绿灯，`production` 作业在第 1 步审批检查安全阻断（1s，零生产接触）。
  - GitHub `test` 环境 `deployment_branch_policy` 已锁定仅允许 `main`（策略 ID `69513975`）；`orfate-test-release` 信任策略精确锁定不可变 ID `repo:CN521@50309542/Orfate@1478791413:environment:test`。
  - **已知平台限制**：私有免费仓库调用 `branches/main/protection` 返回 HTTP 403，正式生产上线前需升级 GitHub Pro/Team 以开启 `main` 分支保护和 `production` 环境人工审批人。
- **Shopify 开发店状态**：
  - `Orfate Dev` 当前版本 `orfate-dev-10`（ID `1279259213825`，13 项权限已授权），App Proxy 指向 `https://api-test.zhonghaohao.win/proxy`，6 条 Webhook 指向 `https://api-test.zhonghaohao.win/webhooks/shopify`；草稿主题 `Orfate v2.7.5`（`160807059646`）保留售后开关与中英文切换，已发布主题仍为 Horizon。

## 2026-12-05 测试服务恢复

已按用户确认经变更集 `resume-staging-5-tasks-20261205052706` 将 `ActivateServices` 切回 `true`。五个 ECS 服务和三个 ALB 目标组均健康，镜像、其余参数及标签与缩容时一致。后台、录入和 Shopify App Proxy 冒烟通过。产品经理独立账号、Tailscale 接入和真实素材录入仍待确认范围。[F3 恢复验收](F3-acceptance.md#aws-测试环境启动核验)

## 2026-12-05 只读预演后交接

- **从这里接手**。工作区为 `D:\电商项目\Orfate`，接力分支为 `origin/feat/antigravity-continue`。默认分支 `main` 在本次交接时仍为共同基线 `8641e5c`。先检查并保留本地改动，安全快进接力分支，再读 [AGENTS.md](../AGENTS.md)、[项目状态](../docs/PROJECT_STATUS.md)、[架构](../docs/ARCHITECTURE.md) 和 [F3 最新验收](F3-acceptance.md#aws-测试环境启动核验)。F5 页首的 AWS 测试环境状态是历史记录，以本页恢复记录和实时核查为准。[F5 上线关口](F5-launch.md#上线关口)
- **已完成**。`51cc8c1` 记录测试服务复启，`d38113e` 记录独立普通员工账号的只读预演。用户在已授权 Tailscale 的设备上完成新账号的首次登录及两步验证；浏览器实测商品、库存和订单详情可读，账号管理接口拒绝访问，未执行业务写入。初始化密码用的临时 CloudShell 已删除，预演账号保留供用户使用。V10a/V10b/V10c 和首次 AWS 测试自动发布均已完成，开发店继续使用未发布的 `Orfate v2.7.5` 草稿主题。
- **下一步**。先确认产品经理本人设备的 Tailscale 接入、独立账号及体验时间，按商品、库存和订单只读范围验收。真实素材录入单独完成，先确认录入负责人及一份获准用于测试的素材，再用具备 `intake.submit` 的操作账号验证「本机预览 → 提交 → 后台回读」。用户已完成预演，产品经理本人和真实素材仍待验收。
- **范围**。云端、权限、账号和测试数据变更前与用户确认范围。后续验收依次覆盖 SNS 邮箱投递、异地对象锁备份及恢复、AWS 测试回退。正式店、生产账户与生产部署留待 F5 收口。接力更新推送到 `origin/feat/antigravity-continue`。

## 下一班建议推进顺序（均需按范围先与用户确认）

1. **产品经理自助体验与真实素材录入**。2026-12-05 已完成用户本人用独立普通员工账号的只读预演，验证商品、库存和订单可读及账号管理不可访问。下一步确认产品经理本人设备的 Tailscale 接入、独立后台账号和体验时间，另为录入负责人确认账号权限及获准上传的素材。[F3 预演记录](F3-acceptance.md#aws-测试环境启动核验)
2. **SNS 告警邮箱订阅与异地备份演练**：`StorageKey` 已对 CloudWatch 告警开放加密 SNS 权限；待用户确认接收邮箱后订阅 `Urgent` / `Important` 两个 SNS 主题并实测投递；待确认异地对象锁存储服务商与凭据后填入 `orfate/test/ecs/backup`，开启 `BackupScheduleState=ENABLED` 完成备份与恢复演练。
3. **发布回退实测（F4）与生产上线门槛收口（F5）**：按 [F4 回退](F4-rollback.md) 补全测试环境受控回退演练证据；正式生产前升级 GitHub 计划启用 `main` 分支保护与 `production` 审批人，并逐项关闭 [F5 上线门槛](F5-launch.md#上线关口)（法务/隐私、正式域名/照片/文案、真实承运商与生产独立 AWS 账号）。

---

## 2026-12-06 21:30 Antigravity 完结交班（供 Codex 接手）

> **接手第一步**：先在仓库执行 `git fetch origin` 并确认 `feat/antigravity-continue` 与 `main` 对齐，阅读本节、[PROJECT_STATUS.md](../docs/PROJECT_STATUS.md) 与 [T1-AND-LAUNCH-CHECKLIST.md](../docs/T1-AND-LAUNCH-CHECKLIST.md)。**当前所有工程开发与 AWS staging 测试演练已 100% 闭环，测试 ECS 已应用户指令安全缩容至 0 省费。**

### 1. Git 与分支状态
- **仓库**：`CN521/Orfate`（私有库），`origin/feat/antigravity-continue` 与 `origin/main`（默认分支）同步推进，工作树干净（`git status --porcelain=v1 --untracked-files=all` 为空）。
- **12-05 至 12-06 关键提交脉络**：
  - `c46f3c4`：后台阶段 1 UI（`v4.7` 暖米石色 + 五行色系、结构化表单、色卡引导、超管运营字段权限修复）。
  - `803879a`：后台阶段 2 新建/编辑商品 + S3 `catalog-uploads/*` 传图 + Shopify Staged Uploads 双向同步。
  - `bab16bc` → `6d41048`：店铺前台主题阶段 3 全站 `v4.7` 1:1 视觉与控件对齐（含农历转公历、36 组 1,527 项设计变量、Theme Check 0/0、Playwright 31/31）。
  - `6a9e601`：开发店全站零 404 + 全五行 5 款手串上线 + `product_sync.py` 异步媒体镜像回退修复 + SNS 双主题实投。
  - `ed782bc` / `61367a1` / `1da6fcf`：Backblaze B2 `COMPLIANCE` 对象锁异地加密备份与离线恢复演练（`2.476s`）、AWS 实地 F4 回退/滚回演练（`197.13s` / `197.29s`）、F1 只读总检与 `ORFATE_ADMIN_DATA_KEY_ARN` 误报修复。
  - `7b79e99` → `e0cd63d`：OpenAI 兼容中英文双语流式 AI 测算解读（Alembic `0030`，DeepSeek `deepseek-chat` 实测 EN/ZH 均流式输出至 `ready`）。
  - `1617e2f`：修复中文 Shopify Unicode handle 卡片过滤与列表首屏闪烁（`catalog_data.py` + `collection.liquid` / `collection.ts`）。
  - `e04e70a` / `00950a1`：后台 `ReadingAI.tsx` 升级（OpenAI 兼容接口 + 回落率 + 双语重试）、Shopify 隐私合规三项 Webhook（V11b）上线、F1 9 项数据库只读总检与旧孤儿品归档。
  - `e6fb2de` → `79aa4d9`：实体作品卡查验 `/proxy/v1/verify` 与私有实拍图 `/proxy/v1/verify/photo` 接线（`StorefrontVerifyEnabled`、`ORFATE_LOCAL_PIECE_LOOKUP_KEY`、`StorefrontRuntimeRole` 最小权限 S3 `intake/piece-photos/*` + KMS 只读、`OrfateTestReleasePolicy` 增补 `StorefrontRuntimeRole-*` `PassRole`），CI（`47638864488`）与 OIDC Release（`47640111157`）全绿。
  - `3de2144` → `df1f9a4`：F5 72 小时值守日报 staging 实地演练、历史回滚空资源退役清理、开发店 `zh-CN` 译文导入实测、后台阶段 2 建品传图推 Shopify 线上闭环及 [T1-AND-LAUNCH-CHECKLIST.md](../docs/T1-AND-LAUNCH-CHECKLIST.md)。

### 2. AWS `us-east-1` 测试环境实时状态（Account `045878926067`）
- **活跃栈清单（精确 7 套，零残留）**：`orfate-test-network`、`orfate-test-tailscale`、`orfate-test-foundation-prerequisites`、`orfate-test-foundation-v3`、`orfate-test-application-key`、`orfate-test-services`、`orfate-test-operations`。历史回滚栈 `orfate-test-foundation` / `orfate-test-foundation-v2` 及各自遗留空 S3 桶 / 空 ECR 仓库均已安全删除退役；无任何临时 Lambda、ALB 探针或私网 CloudShell 残留。
- **`orfate-test-services`（当前已缩容省费）**：
  - 变更集 `pause-staging-5-tasks-20261206` 已将 `ActivateServices` 设为 `false`（`UPDATE_COMPLETE`，仅原地修改 5 个 `AWS::ECS::Service`，其余 26 项参数与 2 项栈标签完整保留），5 个 ECS 服务当前均为 **`desired=0 / running=0 / pending=0`**。
  - 在线模板与镜像对应提交 `79aa4d9`（Release Run `47640111157`），压缩模板 `32,071` 字节；业务参数保持 `StorefrontAccountsEnabled=true`、`StorefrontCommerceEnabled=true`、`ReadingAiEnabled=true`、`ReadingAiBaseUrl=https://api.deepseek.com/v1`、`StorefrontVerifyEnabled=true`、`ShopifyIdentityProbe=false`。
  - **拉起恢复方法**：联调前创建变更集将 `ActivateServices` 切回 `true`（务必 `UsePreviousTemplate=True` 并保留全部其他 26 项参数与栈标签），约 2 分钟即可完整恢复 5 服务与 3 组 ALB 目标健康。
- **RDS & Secrets Manager**：
  - RDS PostgreSQL 16.16 已迁移至 **Alembic `0030`**；`ai_copy_versions` 激活 `id=2`（`provider='openai'`、`model='deepseek-chat'`）；所有临时实测作品/订单/媒体均已硬删归零。
  - `orfate/test/ecs/storefront` 与 `orfate/test/ecs/admin` 已同步写入同源 32 字节 `ORFATE_LOCAL_PIECE_LOOKUP_KEY`；`orfate/test/ecs/worker` 已配置 `ORFATE_AI_API_KEY`。
  - **安全备忘**：用户曾早先在对话中粘贴过测试 DeepSeek Key（未入库/未入日志），如用户后续轮换更新了 `orfate/test/ecs/worker` 中的 `ORFATE_AI_API_KEY`，拉起或重启 `WorkerService` 即生效。
- **`orfate-test-operations`（持续护航）**：
  - `BackupScheduleState=ENABLED`（Backblaze B2 `us-east-005` `COMPLIANCE` 对象锁私有桶 `orfate-test-offsite-backup`，离线 `age` 私钥仅存本机，不上传 AWS）；3 条 CloudWatch 告警（`PublicErrorRate`、`BackupFailureAlarm`、`BackupMissingAlarm`）均为 `OK`，SNS 双主题邮件订阅已确认。
  - `StorefrontProbeUrl=""`（因 Shopify 开发店强制密码门，正式无密码生产店再启用）。

### 3. Shopify 开发店状态（`orfate-dev-bpug5ck1.myshopify.com`）
- **应用**：`Orfate Dev` 版本 `orfate-dev-12`（ID `1281575190529`，21 项权限已授权，含 `read_files`/`write_files`/`write_products`/`write_inventory`），App Proxy 指向 `https://api-test.zhonghaohao.win/proxy`，6 条 Webhook 指向 `https://api-test.zhonghaohao.win/webhooks/shopify`。
- **商品与译文**：已归档 2 件早期孤儿品，精确保持 **5 款五行手串 `ACTIVE`**（木 `ORF-DEMO-WOOD-01`、火 `ORF-DEMO-FIRE-01`、土 `ORF-DEMO-EARTH-01`、金/水 `ORFATE-DEV-TEST-PIECE`、水 `ORF-DEMO-WATER-01`）；已通过 Shopify 原生 CSV 导齐 5 款活跃手串标题/描述（`PRODUCT` 9 条）与 16 个可见内页标题 + `About`/`How it works`/`World of Orfate` 正文（`PAGE` 19 条）的 `zh-CN` 简体中文译文，前台 `/zh` 均已实测生效。
- **主题**：草稿主题 `Orfate v2.7.5`（`#160807059646`）已同步至最新构建（含 `v4.7`、双语 AI 解读与无闪烁目录）；已发布主题 `Horizon`（`#160759316670`）严禁改动。

### 4. 给 Codex 的下一阶段接手顺序与边界
- **全部工程与 staging 演练已清零，勿重复做已验收项**（F1 17 项、F2 技术项、F3、F4 回退与 B2 离线恢复、F5 日报演练、双语 AI、查验与实拍图、后台建品推 Shopify 均已留证归档）。
- **接手待办详见 [T1-AND-LAUNCH-CHECKLIST.md](../docs/T1-AND-LAUNCH-CHECKLIST.md)**：
  1. **T1 同事接入与真实录入验收**：先帮用户拉起 staging（`ActivateServices=true`），按清单给同事（`cn521.github`）配 Tailscale 最小权限 `grants`（443 + 53）、建独立后台员工账号与 Passkey，配合同事用真实 RAW 照片 + 色卡跑完 `intake.local` 录入与后台体验。
  2. **F2 商业/内容/法务收口**：随业务提供正式商拍图、正式文案与法务/财务签署结论逐项更新 [F2-verification.md](F2-verification.md)。
  3. **正式生产建栈与 F5 上线**：待用户升级 GitHub 计划（开启 `main` 分支保护与 `production` 人工审批人）并提供生产 AWS 账号/正式店信息后，按清单顺序部署生产 7 栈、跑生产候选 F1 预检并执行 F5 发布与 72 小时值守。
- **操作红线**：未经用户明确批准，不碰生产 AWS、不碰正式 Shopify 店、不改开发店已发布主题 `Horizon`、不改动 `vendor/`、绝不打印/提交任何凭据或 PII。

### 5. 工单 01 / 工单 02 增补：首期验收矩阵、决策签署包与待复核口径（2026-12-06）
- 已在 [FIRST-RELEASE-MATRIX.md](FIRST-RELEASE-MATRIX.md) 建立逐条覆盖卷 6 §5 验收总表与 F2 商业/法务签署清单的**首期验收矩阵**（基于仓库提交 `a6168f0` 与交接包 V1.0.2 各卷最新版技术手册核对，未执行外部环境变更）。
- 已在 [F2-DECISION-AND-SIGNOFF-PACK.md](F2-DECISION-AND-SIGNOFF-PACK.md) 起草工单 02《手册差异裁决与 F2 商业/法务签署启动包》（含 7 项手册差异裁决表与 9 大类商业/法务签字表，待项目负责人与各业务岗位拍板签署），并同步修正 [ARCHITECTURE.md](../docs/ARCHITECTURE.md#L36) 迁移 head 至 `0030`。
- 已将三处待闭环口径单列为 `待验证` 并纳入后续工单（详见 [三处口径差异专项复核](FIRST-RELEASE-MATRIX.md#三三处口径差异专项复核)）：① 仓库迁移（现已推进至 `0031`）/staging `0030` vs 12-06 离线恢复样本 `0029`；② 上文第 3 节所载 `orfate-dev-12` `21` 项权限与 `PROJECT_STATUS.md`/`F3-acceptance.md` 所载 `17` 项权限不一致，待经开发店只读回读核实；③ F1 非库 8 项（`1da6fcf`）与数据库 9 项（`00950a1`）分属不同旧提交且仓库缺少原始报告，待同一候选提交统一复跑留证。

### 2026-12-06 工单 02 裁决写回与工单 03 本地开发收口

- 项目负责人已于 2026-12-06 在 [F2-DECISION-AND-SIGNOFF-PACK.md](F2-DECISION-AND-SIGNOFF-PACK.md) 批准全部 7 项手册差异裁决的**方案 A**（F2 `S-01`–`S-09` 商业/法务签署仍保持开放）。
- 按裁决 03 与裁决 06 方案 A 已完成工单 03 本地开发、单测与管理台构建：新增可逆迁移 [`0031_first_release_phase2_grants.py`](../alembic/versions/0031_first_release_phase2_grants.py)（`points_ledger` 四角色 `SELECT` 授权、`uq_points_ledger_historical_backfill` 部分唯一索引、`public.delete_customer_account` 安全删除函数）、后台客户与档案（`customer_routes.py` + `Customers.tsx`）、首期订单与销售汇总（`sales_routes.py` + `Sales.tsx`，严格零利润计算）、受控系统参数（`settings_routes.py` + `SystemSettings.tsx`）以及店铺自助删户 `DELETE /proxy/v1/me`（`accounts.py`）。
- 本阶段未触碰 AWS staging、Shopify 开发店或任何外部环境；staging 5 个 ECS 仍保持缩容至 `0/0`（`ActivateServices=false`），待用户明确审批后执行工单 04（拉起 staging、部署 `0031`、只读回读 `orfate-dev-12` 权限、拉取新 B2 备份完成隔离恢复与统一候选提交 F1 预检）。

### 2026-12-07 工单 04 收口（`0031` 上线、21 项权限回读与统一 F1 归档）

- 经用户批准选 1：`804e315` 快进合并至 `main` 后通过 `Orfate CI`（Run `47673035720`，205/205 全绿）与 `Orfate AWS release`（Run `47725190537`，`test` 阶段 8m3s 成功，staging RDS 升级至 `0031`，5/5 ECS 与 3/3 ALB 目标健康；`production` 无审批自动拦停），公网 7 项与 Tailscale 私网 6 项探活全通过。
- 三处历史口径差异已全部查清并闭环：① Shopify 开发店 GraphQL 只读回读确认 `orfate-dev-12` 实授 **21 项展开权限**（OAuth 最小去重 12 项）及 6 条业务 Webhook，已统一修正 `PROJECT_STATUS.md`、`F3-acceptance.md` 与本交接记录；② `BackupTask`（`3d127e3aa2464020a50384b4e589bca1`）落盘 `0031` B2 `COMPLIANCE` 归档并在本机隔离 PostgreSQL 16 + Redis 完成 5/5 全链路恢复演练（总 RTO `37.661s`）；③ 针对同一候选提交 `804e315` 完成 17 项统一 F1 只读预检（`14 pass / 3 staging 预期 fail / 0 unverified`），精确定位 12-04 合成数据记录。
- 验毕已通过 CloudFormation 更新将 `orfate-test-services` 的 `ActivateServices` 缩回 `false`（5 个 ECS 均 `0/0`），保留全部测试栈配置与数据待命。

### 2026-12-07 工单 06 本地实现收口（Klaviyo HTTPS + Suppression 轮询 + Shopify Inbox 入口）

- 按裁决 04 方案 A 完成工单 06 全部本地开发与验证（零外部环境变更，staging 仍保持 `0/0`）：新增 [`app/outreach/klaviyo.py`](../app/outreach/klaviyo.py) `KlaviyoHttpTransport`（HTTPS 发信、抑制同步与 15 分钟 `sync_klaviyo_suppressions` 轮询回写 `consents`，保持公网严格 2 路径）、[`infra/aws/services.json`](../infra/aws/services.json) 默认关闭的 `KlaviyoOutreachEnabled` 接线、以及店铺主题原生 Shopify Inbox 触发与 FAQ 回落（[`frontend/storefront/src/support.ts`](../frontend/storefront/src/support.ts)）。待真实 Klaviyo API Key 与开发店 Shopify Inbox App Embed 就绪后即可经审批联调。
