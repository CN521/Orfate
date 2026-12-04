# Orfate AWS 测试环境交接

交接日期为 2026-12-04（台北时间）。唯一同步分支为 `CN521/Orfate` 的 `origin/feat/antigravity-continue`。接手先 `git fetch origin`、`git pull --ff-only`，查阅最近 5 条提交及 [F2 记录](F2-verification.md)、[F3 记录](F3-acceptance.md)。部署和推送按轮班制执行。

## 当前环境

- AWS `us-east-1` 的 7 套测试栈已全部就绪：`orfate-test-network`、`orfate-test-tailscale`、`orfate-test-foundation-prerequisites`、`orfate-test-foundation-v3`、`orfate-test-application-key`、`orfate-test-services` 和 `orfate-test-operations`（`CREATE_COMPLETE`，11 个资源，`BackupScheduleState=DISABLED`、`StorefrontProbeUrl=""`，3 条 CloudWatch 告警就绪，占位密钥 `orfate/test/ecs/backup` 由存储 KMS 密钥加密）。RDS 已迁移至 `0029`，测试自动备份保留 1 天。Redis、内外 ALB、ACM 和 Tailscale 私网通路已验证。
- `orfate-test-services`（32 个资源）已通过变更集 `set-staging-publication-id` 于 `2026-12-04T08:47:53Z` 达到 `UPDATE_COMPLETE`，`ActivateServices=true`、`StorefrontAccountsEnabled=true`、`StorefrontCommerceEnabled=true`、`ShopifyIdentityProbe=false`、`ShopifyLocationId=gid://shopify/Location/90572259518`、`ShopifyPublicationId=gid://shopify/Publication/219110736062`。五个 ECS 服务（`storefront:4`、`admin:3`、`intake:1`、`worker:4`、`beat:1`）均为 `desired=1 / running=1 / pending=0`，全部任务及 `orfate` 容器健康；三个 ALB 目标组（Storefront、Admin、Intake）均为 `healthy`。当前 5 个 0.5 vCPU / 1 GiB 任务处于运行计费状态（计算费用估算约 USD 0.123/小时，日志、流量与抵扣另计；若阶段性闲置可审批缩容回 `ActivateServices=false`）。
- 六份 ECS 运行配置保存于 AWS Secrets Manager `orfate/test/ecs/`。Storefront 和 Worker 的 Shopify 凭据已写入和回读核验，配对的是 `Orfate Dev` 应用和开发店 `orfate-dev-bpug5ck1.myshopify.com`。后台的 `ORFATE_ADMIN_DATABASE_URL` 已改为 `postgresql://` 并经实测生效；`storefront`、`worker`、`admin` 三份测试密钥均已写入同源测试专用 32 字节 `ORFATE_LOCAL_READING_KEY`。测试域名解析已就绪（私网走 Route 53 私有托管区 + Tailscale Split DNS，公网 `api-test` 走 Cloudflare DNS only）；开发店 `orfate-dev-10`（13 项权限已授权）的 App Proxy 指向 `https://api-test.zhonghaohao.win/proxy` 并通过 V10a/V10b 实测与访客测算落库回读，旧 ngrok Webhook 已删除，开发店现仅保留 6 条指向 `https://api-test.zhonghaohao.win/webhooks/shopify` 的 Webhook 订阅；生产环境配置尚未切换。
- 服务栈使用 `a8c967d` 构建的测试应用镜像，摘要为 `sha256:0b1f324c611d54d1230305785c9ced03fe9ccbffeac8982e8a5f99c33b1ab106`。备份镜像摘要为 `sha256:9452c24dca1f5dbcefa13e508dd658c43025b43b20b6e9b3d1db010f4ffdee70`。镜像在 `orfate-test-foundation-v3` 输出的 ECR。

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
9. 在 AWS `us-east-1` 创建 KMS 加密占位项 `orfate/test/ecs/backup` 并经变更集 `create-staging-operations-disabled` 部署 `orfate-test-operations`（`CREATE_COMPLETE`，11 个资源，`BackupScheduleState=DISABLED`、`StorefrontProbeUrl=""`）。在开发店后台对 `Orfate Test Piece` 执行无损临时标签增删触发两次真实 `products/update` Webhook：`StorefrontLogs` 于 `09:03:11.448Z` 与 `09:03:36.132Z` 记录 `POST -> 200 OK`，`WorkerLogs` 同步消费，`08:48Z` 以来双日志组均 0 `ERROR`。生产环境未改动。

## 建议下一步（需另行确认范围）

1. **费用控制（建议阶段性闲置时执行）**：当前 5 个 ECS 任务持续运行（约 USD 0.123/小时）；若今天联调结束，可通过变更集将 `ActivateServices` 暂切回 `false` 停用 Fargate 计算费用（其余基础设施、DNS 和 `operations` 栈均保留）。
2. **后台业务走查与产品经理体验**：产品经理设备接入 Tailscale 并获批 ACL 后，可直接访问 `https://admin-test.zhonghaohao.win/`（由 `owner-test` 按需创建测试员工账号）。
3. **SNS 告警订阅与异地备份实跑**：确认告警接收邮箱并订阅 `Urgent`/`Important` SNS 主题，待确定异地对象锁存储服务商后填入 `orfate/test/ecs/backup` 并开启定时备份演练。
4. **GitHub Actions 发布流水线与 V10c 上传/延迟复测**：按 `infra/aws/README.md` 配置 GitHub `test` 环境 OIDC 变量，以及在测试入口复测 V10c（2/12/16 MiB 上传与响应延迟）。
