# AWS 环境、发布与灾备

对应技术手册卷 4 §2、§14、§15 与卷 6 §2。模板采用 ECS Fargate、RDS PostgreSQL 16、ElastiCache Redis、S3、ECR、CloudWatch 和 SNS。每套环境使用独立 AWS 账户、VPC 和密钥。美国区域、实例规格、专用网络、域名、异地服务商和各份备份的存放国家由负责人确认。

## 部署顺序

1. 负责人确认开发、测试、生产三个账户和美国区域。在各账户启用主账号硬件安全密钥及账单告警，并完成 D20 的专用网络接入。
2. 测试环境使用 `us-east-1` 的专用 VPC。若尚未创建，先按下方步骤创建 staging 网络。公有子网承载公网 ALB，私有子网承载应用、RDS 和 Redis。私有任务须能访问 ECR、CloudWatch、Secrets Manager 等 AWS API，备份任务须能访问获批的异地 HTTPS 端点。内部 ALB 仅从批准的专用网络网段接收 HTTPS。为公网和内网入口准备对应 ACM 证书及 DNS。
3. 负责人部署 [底座模板](foundation.json)，传入网络、存储 KMS、Redis AUTH 对应的 Secrets Manager ARN、区域可用的 PostgreSQL 16 小版本及容量。每个环境分别创建初始镜像，推送到底座的 ECR，记录应用与备份镜像摘要。[Amazon RDS TLS 证书说明](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/UsingWithRDS.SSL.html)
4. 在专用网络内由数据库负责人初始化空库角色。先用数据库所有者执行 `tools/bootstrap_db_roles.sql` 和 `tools/bootstrap_backup_roles.sql`，再用 `role_migrate` 运行 Alembic 与 `tools/grant_backup_access.sql`。生产发布只给迁移任务注入 `role_migrate` 的连接信息。各进程的用户独立认证，批准的凭证仅存在各自的 Secrets Manager 项中。
5. 负责人部署 [五类进程模板](services.json)，初始传入应用镜像摘要，保留 `ActivateServices=false`。再部署 [备份与告警模板](operations.json)，初始保留 `BackupScheduleState=DISABLED`。验证后启用备份，确认两个 SNS 主题的订阅。用于 SNS 加密的 KMS 密钥策略须授权 CloudWatch 服务在通知渠道使用密钥。[CloudWatch 告警发送到加密 SNS](https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/Notify_Users_Alarm_Changes.html)
6. 在 GitHub 私有仓库建立 `test` 和 `production` 环境，并保护 `main`。将 CI、审阅和真实 `vendor/` CODEOWNERS 设为合并要求。生产环境启用 required reviewers。验证后手动启动 `Orfate AWS release`。[GitHub 环境审批记录](https://docs.github.com/en/rest/actions/workflow-runs#get-the-review-history-for-a-workflow-run)

每个 GitHub 环境分别配置下面的变量。OIDC 信任应限定本仓库和对应环境，每个发布角色只拥有本账户相关栈、集群、镜像库和快照的权限。[AWS GitHub OIDC 凭证配置](https://github.com/aws-actions/configure-aws-credentials)

| 变量 | 内容 |
|---|---|
| `ORFATE_AWS_ACCOUNT_ID` | 对应 AWS 账户 ID |
| `ORFATE_AWS_REGION` | 获批的美国商业区域 |
| `ORFATE_AWS_RELEASE_ROLE_ARN` | 本环境的 GitHub OIDC 发布角色 |
| `ORFATE_AWS_FOUNDATION_STACK` | 底座栈名称 |
| `ORFATE_AWS_SERVICE_STACK` | 应用服务栈名称 |
| `ORFATE_AWS_OPERATIONS_STACK` | 备份和告警栈名称 |

流水线从同一提交的成功 CI 取镜像，先迁移和部署测试环境。正式阶段验证本次运行已有生产审批，再比对两种镜像摘要、创建并等待 RDS 快照、执行迁移、更新服务和冒烟检查。冒烟失败会回到上一个应用和备份镜像设置。数据库恢复按恢复演练和审批流程执行。生产上云验收还需验证测试环境的实际入口和参考算法的验收口径。

发布后的主动回退、可逆迁移和本地演练记录见 [F4 回退手册](../../acceptance/F4-rollback.md)。

## us-east-1 staging 网络

1. 在测试 AWS 账户确认与现有 VPC、计划接入的 D20 专用网络及其他互通网段均不重叠的 IPv4 CIDR。模板接受 `/16` 至 `/22`，并从该地址段划分四个 `/24` 子网。确认账户在本区域至少有两个可用区和一个 NAT 网关及弹性 IP 配额。
2. 由有权限的人员在 `us-east-1` 的 CloudFormation 中用 [staging-network.json](staging-network.json) 创建 `orfate-test-network` 栈，传入获批的 `VpcCidr`。每个可用区各有一个公有和一个私有子网，都关闭了自动分配公网 IP。两个私有子网共用一个 NAT 网关作为测试出站路径。NAT 所在可用区故障时，两边的公网出站均受影响，跨区出站也可能计费。[AWS 公有与私有子网示例](https://docs.aws.amazon.com/vpc/latest/userguide/vpc-example-private-subnets-nat.html)
3. 栈创建成功后，将 `VpcId`、`PublicSubnets`、`PrivateSubnets` 和 `DbOperatorSecurityGroupId` 四个同名输出填入底座模板，并设 `EnvironmentName=test`。数据库初始化主机使用输出的数据库操作员安全组。内网访问仍需按 D20 完成路由并填写实际的 `PrivateAdminCidr`。

### Tailscale 测试子网路由

1. Windows 测试设备加入项目 tailnet 后，在测试账户用 [路由器模板](tailscale-router.json) 创建 `orfate-test-tailscale`。使用现有测试 VPC 和与 NAT 网关同可用区的第一个私有子网。模板创建一台仅出站 HTTPS 的 `t3.micro` 和仅供该实例使用的 Systems Manager 角色。实例无公网地址和入站规则。
2. 在 Systems Manager 确认实例在线，经 Session Manager 核对 `tailscaled` 服务。由 tailnet 管理员审核访问策略，仅允许获批测试人员访问测试私有子网的 TCP 443。首次加入在交互会话执行 `sudo tailscale up --hostname=orfate-test-router --accept-dns=false --advertise-routes=10.70.2.0/24,10.70.3.0/24`，打开服务生成的登录链接，并在 Tailscale Machines 确认该设备与两条路由。启动模板中没有认证密钥。
3. 保留 Tailscale 的默认源地址转换。以 CloudFormation 输出 `RouterPrivateIp` 的单个 `/32` 作为底座的 `PrivateAdminCidr`。部署内网 ALB 和私有解析后，从已加入的 Windows 验证后台和录入的 HTTPS，从未授权客户端验证访问被拒绝。更换路由器时同时更新这个入站来源。[Tailscale AWS 子网路由](https://tailscale.com/docs/install/cloud/aws) · [子网路由源地址转换](https://tailscale.com/docs/features/subnet-routers)

## 密钥与入口

- 测试账户缺少存储密钥和 Redis AUTH 密钥时，可用 [密钥准备模板](foundation-prerequisites.json) 创建 `orfate-test-foundation-prerequisites`。将 `StorageKeyArn` 和 `RedisAuthSecretArn` 两项输出用于底座。AWS 生成 Redis AUTH 值并保存在 Secrets Manager。退役环境时先核对 RDS 快照、ECR 和 S3 的加密依赖，再安排清理保留的密钥资源。
- 按 D23 配置主密钥保管与数据密钥。应用的主密钥、数据库存储 KMS 和备份接收方公钥用途各异。各 Secrets Manager JSON 对象的键与模板中 `ContainerDefinitions.Secrets` 的名称一致。
- PostgreSQL 的连接参数应指定 `sslmode=verify-full` 和 `sslrootcert=/etc/ssl/certs/orfate-rds.pem`。后台认证直接使用 Psycopg，`ORFATE_ADMIN_DATABASE_URL` 须采用 `postgresql://` 前缀。Alembic 的 `ORFATE_DATABASE_URL` 采用 `postgresql+psycopg://` 前缀。应用和备份镜像都包含 AWS 公开 CA 包。生产报告通过 `ReportingDbHost` 指向私有只读副本，使用 `role_readonly`。Redis 凭据按本环境注入，使用 TLS URI。配置或轮换凭据后重新启动使用该密钥的任务。[AWS RDS CA 包来源](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/UsingWithRDS.SSL.html) [ElastiCache TLS](https://docs.aws.amazon.com/AmazonElastiCache/latest/dg/in-transit-encryption.html)
- 公网访问仅通过 `/proxy/v1/*` 和 `/webhooks/shopify`。`/healthz` 由容器和负载均衡器探测。店铺外部探测通过 Shopify 店铺的 App Proxy 公网地址访问 `/apps/orfate/v1/ping`。按环境绑定开发店或正式店，待相应业务阶段接入时再开启实际订阅。
- 管理和录入使用内部 ALB 上不同的私有域名。Worker 和 beat 无入站端口，beat 更新配置同一时刻最多运行一个实例。[ECS Fargate 服务配置](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-ecs-service.html)
- 管理任务分别传入 `AdminHost`、`AdminProxyCidrs`、`AdminSecretArn` 和应用主密钥 `AdminDataKeyArn`。代理参数只包含内部 ALB 所在专用子网的 CIDR，并保留 ALB 的追加模式。陌生地点告警使用来源 IPv4 /24 或 IPv6 /64 网段的带密钥摘要。专用网络可能让不同设备经同一出口访问，设备告警独立判断。[ALB 转发请求头](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/x-forwarded-headers.html)
- 管理方以有授权的部署身份运行 `python -m tools.wrap_admin_data_key <KMS ARN>`。将命令输出的 JSON 字符串写入管理环境密钥项的 `ORFATE_ADMIN_SNAPSHOT_KEYS`。同一命令加 `--purpose hash` 生成独立的查找密钥，结果写入 `ORFATE_ADMIN_LOOKUP_KEY`。轮换快照数据密钥时追加新条目，更新 `active` 并保留历史密钥编号。管理运行身份只解包两类密钥，部署身份负责生成。其余管理配置包括 `ORFATE_ADMIN_DATABASE_URL`、`ORFATE_ADMIN_MFA_KEY` 和 `ORFATE_CELERY_BROKER_URL`。
- 管理工具需要在测试环境用真实通行密钥、私有 ALB、KMS、Redis 和通知链路验收。登录安全告警目前写入管理工具，由超级管理员查看。
- B3 的 Worker 密钥项加上与管理服务相同的 `ORFATE_ADMIN_SNAPSHOT_KEYS`，数据库身份仍为 `role_worker`。Worker IAM 任务角色只解包快照数据密钥。迁移到 `0004` 后检查 Beat 发出的 `app.tasks.approval_jobs` 和 Worker 的到期执行、提醒及过期作废。
- 用 `AdminHardwareRoots` 提供批准的硬件安全密钥证明根证书，值为 PEM 字符串的 JSON 数组。加急只接受通过根证书校验的单设备 WebAuthn 凭据。已有普通通行密钥可登录，新登记受信硬件的操作由账号管理方在测试环境核实。专用网络设备吊销由专用网络服务接入。
- B4 管理任务密钥项增加 `ORFATE_ADMIN_SUPPLIER_KEYS`。由有权限的部署身份运行 `python -m tools.wrap_admin_data_key <KMS ARN> --purpose data:supplier_contact`，将输出 JSON 作为该键的字符串值。保留历史密钥编号，Worker 无需此密钥。
- B5 录入服务独立配置 `IntakeSecretArn`，保存 `ORFATE_INTAKE_DATABASE_URL`（账号 `role_intake`）和与管理端相同的 `ORFATE_ADMIN_SNAPSHOT_KEYS`。传入媒体桶使用的存储密钥 ARN `IntakeMediaKeyArn`。媒体桶保持私有，录入任务只写 `intake/` 对象，正式 `media_files` 记录随批次事务写入。迁移到 `0006` 后从专用网络验证令牌、参考图和重复提交。本地测试可用 `ORFATE_INTAKE_STAGING_DIR` 代替 S3。
- C1 先在测试环境应用迁移 `0007`。传入开发店的 `ShopifyShopDomain`、可售库存仓位 `ShopifyLocationId` 和在线商店渠道 `ShopifyPublicationId`，后两项使用 Shopify GraphQL 全局 ID。私有 Worker 走 HTTPS 访问店铺 Admin API 与 Shopify CDN，原件写入同一私有媒体桶的 `shopify-originals/` 路径，使用媒体存储 KMS 密钥。
- C1 的 `WorkerSecretArn` 增加 `ORFATE_SHOPIFY_CLIENT_ID`、`ORFATE_SHOPIFY_CLIENT_SECRET` 和 `ORFATE_SHOPIFY_MIRROR_KEYS`。同一组织下安装自定义应用后，Worker 可使用客户端凭证换取短期令牌。运行 `python -m tools.wrap_admin_data_key <KMS ARN> --purpose data:shopify_mirror`，将输出 JSON 作为镜像密钥项的字符串值。店铺入口使用应用的 Webhook 签名密钥。[Shopify 客户端凭证授权](https://shopify.dev/docs/apps/build/authentication-authorization/client-credentials-grant)
- C4 在迁移 `0009` 后通过本地录入工具测试实拍图批次。管理任务仅可读取私有媒体桶内的 `intake/piece-photos/` 对象，并通过 S3 使用 `IntakeMediaKeyArn` 解密。浏览器从有作品模块权限的管理 API 读取图片。
- 在开发店授权商品、库存、客户、发布和折扣的相应读写权限，核对受保护客户数据审批，并按 `app/shopify/topics.py` 登记商品、库存、客户和折扣主题到公网上的 `/webhooks/shopify`。从「系统」核验对账成功、合成价格修改的告警和批量熔断。对缺失 Webhook 的恢复测试使用开发店验证，图片原件用私有媒体对象核对。[Shopify Webhook 订阅](https://shopify.dev/docs/apps/build/webhooks/subscribe)

## D2 开发店身份核验（V10）

1. 测试服务栈的 `ShopifyShopDomain` 使用 `orfate-dev-bpug5ck1.myshopify.com`。确认公网 ALB 的店铺目标组通过 `/healthz` 健康检查，并由 Secrets Manager 注入开发应用对应的 App Proxy 签名密钥。直接访问测试服务的 HTTPS `/proxy/v1/ping`，预期因缺少 Shopify 签名返回 403。
2. 在 Shopify Dev Dashboard 的开发应用版本中添加 App Proxy。应用授权范围加入 `write_app_proxy`，前缀为 `apps`，子路径为 `orfate`，目标 URL 为测试服务的公网 HTTPS 地址加 `/proxy`。将应用安装到启用新版客户账户的开发店。先通过 `https://orfate-dev-bpug5ck1.myshopify.com/apps/orfate/v1/ping` 确认 Shopify 转发与签名校验成功，再临时设 `ShopifyIdentityProbe=true`。[Shopify App Proxy 配置](https://shopify.dev/docs/apps/build/online-store/app-proxies)
3. 若店铺启用了访问密码，先在浏览器中进入店铺。保持店铺访问会话，分别以顾客未登录、登录并返回店铺、退出后的状态访问 `/apps/orfate/v1/identity-probe`。使用客户账户扩展发出的请求会有不同的身份行为，本次核验使用店铺会话。[签名参数说明](https://shopify.dev/docs/apps/build/online-store/app-proxies/authenticate-app-proxies) · [客户账户扩展](https://shopify.dev/docs/apps/build/customer-accounts/capabilities#app-proxy)
4. 记录三个响应的 HTTP 状态和 `customer_parameter`。访客及退出后预期为 `empty`，登录后预期为 `present`。若登录后为 `empty` 或 `missing`，在开发店复核后将 V10 记为与手册不符。签名、时间窗或店铺校验失败返回 403，此时先检查代理配置。验收记录只需保存状态。
5. 完成核验后将 `ShopifyIdentityProbe` 恢复为 `false`，确认探测路径返回 404。切到测试服务后按 V10c 复测上传和响应延迟。[开发店临时隧道实测](../../acceptance/F2-verification.md#上传与响应延迟)

## Shopify 草稿订单接入

迁移 `0025` 增加草稿发送记录。异步结账在订单与库存预留的同一事务入队，每笔订单仅入队一次，草稿请求以订单号为关联加密。Worker 在调用 Shopify 前提交 `sending` 状态。创建结果不明时按订单标签查询并核对草稿，最多尝试六次恢复。查询为空时继续等待，超过恢复次数后进入 `review` 并产生告警。只有已确认发生在创建前的暂时失败可以重新排队。Shopify 的草稿创建接口未声明支持 `@idempotent`。[Worker 实现](../../app/shopify/draft_dispatch.py) · [创建草稿](https://shopify.dev/docs/api/admin-graphql/2026-10/mutations/draftOrderCreate) · [幂等接口](https://shopify.dev/docs/apps/build/apis/graphql-admin/implementing-idempotency) · [按标签查询草稿](https://shopify.dev/docs/api/admin-graphql/2026-10/queries/draftOrders)

草稿适配器在创建前试算，并在创建后核对金额、付款链接域名和预留截止时间。订单仍可付款时，Worker 将草稿 ID 和加密后的付款链接写入订单，同时清除草稿请求中的联系方式副本。浏览器按原报价查询进度，登录账户或原访客凭证才能读取付款链接。入口开关 `ORFATE_SHOPIFY_DRAFT_CHECKOUT_ENABLED` 与 Worker 开关 `ORFATE_SHOPIFY_DRAFT_WORKER_ENABLED` 默认关闭。联调时各进程使用相同店铺域名和付款链接域名配置。[草稿试算](https://shopify.dev/docs/api/admin-graphql/2026-10/mutations/draftOrderCalculate) · [本地结账测试](../../tests/test_checkout_shopify.py)

迁移 `0026` 后，取消或到期先隐藏付款链接。确定从未发送的任务可直接关闭。已创建的草稿在确认删除后，Worker 每隔两分钟按标签查一次 Shopify 订单，两次查询均未找到关联订单后才取消本地订单。删除结果不明或发现关联订单时保留库存预留并告警。紧急停写暂停草稿创建和删除。Shopify 可删除已完成草稿并保留由它生成的订单，开发店还需验收并发支付和索引延迟。[Shopify 草稿删除行为](https://help.shopify.com/en/manual/fulfillment/managing-orders/create-orders/create-draft#delete-a-draft-order) · [订单查询](https://shopify.dev/docs/api/admin-graphql/2026-10/queries/orders)

通过开发店核对 `read_draft_orders`、`write_draft_orders`、`read_orders`、实际预留效果和付款链接域名。Shopify 模式的付款回调会核对草稿关联和实收金额。已付款取消由退款 Worker 处理。[付款核对](../../app/shopify/order_reconciliation.py) · [退款与对账](#shopify-退款与对账)

## Shopify 发货与库存对账

迁移 `0029` 增加发货记录。管理 API 和 Worker 使用同一个 `ORFATE_SHOPIFY_FULFILLMENT_ENABLED` 开关，默认关闭。提交时固定本地拣货、卡片、照片、承运商和运单号。Worker 按 `ORFATE_SHOPIFY_LOCATION_ID`、单件序号和规格确认 Shopify 发货明细，并在提交前复查。发货结果不明时按订单和运单查询。确认仓位、明细、运单及成功状态后，才更新本地订单、作品和照片归属。仓位或回执不一致时转人工核对。开发店需要核对商家自管仓位的发货读写权限、订单读取权限和承运商回传。[Shopify 发货接口](https://shopify.dev/docs/api/admin-graphql/2026-10/mutations/fulfillmentCreate) · [发货 Worker](../../app/shopify/fulfillment_dispatch.py)

`ORFATE_SHOPIFY_INVENTORY_AUDIT_ENABLED` 默认关闭。开启时，库存 Webhook 和每小时拉取会比较配置仓位的 Shopify `available` 与本地可售数。存在未付款的 Shopify 草稿预留、待写库存操作或规格映射不唯一时暂缓比较。差异在管理端供核对，库存调整仍经现有库存流程处理。开发店需要验证真实支付、取消、退货与仓位库存状态的变化。[Shopify 库存状态](https://shopify.dev/docs/apps/build/inventory-management-apps/manage-quantities-states) · [库存对账测试](../../tests/test_shopify_sync.py)

## Shopify 退款与对账

迁移 `0027` 增加退款请求记录。受信业务代码可用同一个操作键入队一次。Worker 查询已付款订单，核对订单标签、美元实收和已退金额，找到对应的一笔成功原交易后保存完整退款请求与幂等键。涉及单件退货时，调用方提供已确认归属的 Shopify 明细 ID，Worker 再核对可退数量。Shopify 侧使用 `NO_RESTOCK`，库存由业务流程按处置结果更新。多笔原支付和未知的历史退款转人工核对。[退款适配器](../../app/shopify/refunds.py) · [Shopify 退款接口](https://shopify.dev/docs/api/admin-graphql/2026-10/mutations/refundCreate)

发送超时或进程中断后，Worker 先按退款记录中的固定备注查询。需要重试时，在准备完成后的 23 小时内复用同一幂等键和请求体。Shopify 的幂等记录保留 24 小时，过期后自动恢复只查询远端。退款记录存在但交易仍在处理时继续轮询。订单归属、原支付交易、金额和币种吻合且退款交易确认成功后，才将退款 ID 和金额一次性写回订单。冲突会留下记录和告警。[幂等保留期](https://shopify.dev/docs/apps/build/apis/graphql-admin/implementing-idempotency) · [退款交易状态](https://shopify.dev/docs/api/admin-graphql/2026-10/objects/Refund) · [Worker 实现](../../app/shopify/refund_dispatch.py)

迁移 `0028` 接通已付款取消和售后审批。在联调环境中，店铺 API、管理 API 与 Worker 使用同一个 `ORFATE_SHOPIFY_REFUND_WORKER_ENABLED` 开关，默认关闭。已付款取消按申请时的月度次数和确认手续费入队，同时暂停本地发货。退款成功后，Worker 单独向 Shopify 发送取消，确认订单的 `cancelledAt` 后回补库存、释放打包并关闭本地订单。取消接口禁用额外退款和 Shopify 自动回库。取消请求超时后只查状态。零退款金额走订单关闭流程。[Shopify 订单取消](https://shopify.dev/docs/api/admin-graphql/2026-10/mutations/orderCancel) · [订单测试](../../tests/test_orders.py)

已付款订单的退货和运输问题退款沿用现有审批，并用草稿的单件序号和规格核对 Shopify 退款明细。退款确认后才执行已选库存处置、旧卡作废、持有解除和结案。若退款或处置异常，保留已确认的退款记录并将案例转人工核对。开发店验收需确认实际支付渠道、退款结果、远端发货同步和库存回补。[售后测试](../../tests/test_aftersales.py)

## 漏收付款回调的订单对账

待真实草稿订单接入并验证读取范围后，在授权的测试 Worker 配置中打开 `ORFATE_SHOPIFY_ORDER_RECONCILIATION_ENABLED=true`。订单状态处理沿用 `ORFATE_LOCAL_ORDERS_ENABLED`。Shopify 应用需验证 `read_orders` 与 `read_draft_orders`。每小时任务查询最近两小时更新的已付订单，仅取订单 ID、标签及草稿关联的付款核对字段。[订单查询](https://shopify.dev/docs/api/admin-graphql/2026-10/queries/orders) · [订单权限与付款字段](https://shopify.dev/docs/api/admin-graphql/2026-10/objects/Order) · [草稿关联与权限](https://shopify.dev/docs/api/admin-graphql/2026-10/objects/DraftOrder)

在开发店用一笔受控测试订单保留付款证据并模拟漏投。对账应补上本地付款状态、按原价记录订单明细并扣一次库存。随后投递该订单的签名付款 Webhook 并再次运行对账，复核库存流水只有一次付款扣减。草稿关联、金额或币种不符以及过期订单保持原状态，在管理端告警里人工核对。超过本地预留期限的支付走人工复核，避免重开已释放库存的订单。[本地对账测试](../../tests/test_orders.py)

## 备份与告警

1. RDS 启用时间点恢复，自动备份默认保留 14 天。日常任务用独立只读角色执行 `pg_dump`，边导出边经 age 加密。每日归档锁定 30 天，每月首日归档锁定 365 天。异地桶的生命周期策略应分别按 `database/daily/`、`database/monthly/` 和 `media/` 配置。
2. 备份任务对媒体桶的版本做增量导出。受保护的加密清单保存原对象键、版本与删除标记；下载的加密对象校验 SHA-256。媒体归档的两年转存规则在异地服务商配置。选择服务商时核对 S3 API 所需的对象锁、分段上传、校验和与留存期限查询能力。
3. 备份与异地传输凭证放入运维栈的 `BackupSecretArn`。备份端需要读取源媒体、使用已批准的异地端点并写入对象锁。备份解密私钥保存在恢复方，任务只持有接收方公钥。对第三份保留，在批准国家的本地服务器安排每日运行 `python infra/aws/pull_backup.py <backup_directory>`，提供独立只读异地凭证和 `ORFATE_OFFSITE_*` 配置，运行环境安装备份镜像相同版本的 boto3 与 psycopg。下载完成会校验密文并原子写入本地文件。
4. 备份状态写入 `settings.backup_status` 和 `settings.media_backup_status`，失败会写 `alerts`，CloudWatch 同时观察失败及缺失的成功指标。店铺外部探测连续三次失败或 ALB 应用错误率超过 2% 通知紧急主题，备份失败通知重要主题。其余业务告警随对应模块接入。
5. 每季度从异地副本在隔离账户演练。先核对密文 SHA-256，解密后用 `pg_restore --no-owner --exit-on-error` 恢复到空库，预先建立转储中已授权的数据库角色。按加密媒体清单恢复版本和删除标记，验证三类 API、Worker、beat 与密文可读性，记录 RPO 5 分钟与 RTO 8 小时的演练结果。

## 本地验证

加密备份下载、空库恢复、附件版本重放和服务启动见 [本地恢复演练](../../acceptance/Recovery-drill.md)。

```powershell
cfn-lint --regions us-east-1 us-east-2 us-west-1 us-west-2 --template infra/aws/staging-network.json infra/aws/tailscale-router.json infra/aws/foundation-prerequisites.json infra/aws/foundation.json infra/aws/services.json infra/aws/operations.json
docker build -t orfate-a6:local .
docker build -f infra/aws/backup.Dockerfile -t orfate-a6-backup:local infra/aws
```

本地验证只使用临时 PostgreSQL、Redis 和生成的数据。跨供应商传输、SNS 接收、GitHub 环境控制和 AWS 测试环境的五进程联调属于实地验收。
