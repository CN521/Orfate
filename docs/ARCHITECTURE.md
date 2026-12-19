# Orfate 架构

本页描述仓库当前结构。外部部署及验证进度见 [项目状态](PROJECT_STATUS.md)，运维操作见 [AWS 运维说明](../infra/aws/README.md)。

## 入口和部署边界

| 使用方 | 请求链路 | 关键边界 |
|---|---|---|
| 顾客 | Shopify Liquid 页面及 TypeScript → `/apps/orfate/v1/*` → Shopify App Proxy → 公网 ALB → `app.storefront` 的 `/proxy/v1/*` | 服务端核对签名、店铺域名和时间窗，并从已签名参数取得顾客身份。空顾客编号表示访客。前台获取的付款链接指向 Shopify 托管结账。 |
| Shopify 事件 | Shopify → 公网 ALB → `POST /webhooks/shopify` → PostgreSQL 收件记录 → Redis/Celery Worker | 对原始请求字节校验 HMAC，按投递 ID 去重。保留投递元数据与资源编号，Worker 根据主题查询必要的 Shopify 状态并对账。 |
| 管理人员 | 浏览器 → Tailscale 私网 → 内部 ALB → `app.admin` 的首页、静态资源及 `/admin/v1/*` | React 管理台产物由管理 API 提供。认证包括账号密码和第二因素，超级管理员使用 WebAuthn。服务端按角色与字段权限处理访问，敏感操作需要重新验证。 |
| 录入人员 | `intake/` 本地页面 → 私网 HTTPS → `app.intake` 的 `/intake/v1/*` | 管理 API 签发录入令牌。录入服务负责批次、文件、预览和提交，媒体使用私有存储。`/healthz` 是录入 API 健康入口，本地录入界面由 `python -m intake.local` 启动。 |
| 后台任务 | Celery Beat 调度 → Redis → Celery Worker → PostgreSQL、Shopify Admin GraphQL 或对象存储 | Worker 与 Beat 无入站 HTTP，Beat 保持单实例。Shopify Admin API 固定 `2026-10`，后台按查询成本调度并处理可重试错误。 |

应用镜像通过不同命令运行 Storefront、Admin、Intake、Worker、Beat。部署另有迁移任务定义和独立的备份镜像。三个 HTTP 进程均提供 `/healthz`，健康响应只表示对应进程可响应。测试部署的公网监听匹配 `/proxy/v1/*`、`/webhooks/shopify`，内网监听按后台和录入的主机名分流。测试环境通过 Tailscale 子网路由和 Split DNS 解析 Route 53 私有托管区，公网 API 使用 Cloudflare DNS only CNAME。

## 前端

- **顾客店铺**在 [`frontend/storefront/`](../frontend/storefront/)。`theme/` 包含 Liquid、JSON 模板和翻译文件，`src/` 包含 TypeScript 页面逻辑及 `api.ts` 请求封装，`preview/` 和 `tools/preview.mjs` 提供本地样本和预览。真实店铺使用 Shopify 语言选择与本地化链接。模拟预览数据和真实 Shopify 开发店验证需分别记录。
- **后台**在 [`frontend/admin/`](../frontend/admin/)，使用 React、Ant Design、TypeScript 和 Vite。根 [Dockerfile](../Dockerfile) 在构建阶段生成后台资源，`app.admin` 提供首页和 `/assets`。浏览器 Origin 要与 `ORFATE_ADMIN_ORIGIN` 一致，后台写操作检查来源。
- **本地录入工具**在 [`intake/`](../intake/)。本机保留录入和设备交互，服务端统一校验批次内容并写库。由用户操作的授权与令牌不作为开发样本保存。

## 后端模块

| 模块 | 职责 |
|---|---|
| [`app/storefront`](../app/storefront/) | 顾客账户、档案、测算、查验、目录、购物袋、结账、订单、持有、售后和邮件偏好。路由从 `app.storefront` 统一装配。 |
| [`app/algorithms`](../app/algorithms/) 与 [`vendor`](../vendor/) | 校验、映射请求并调用封存计算实现。进程预热、参考校验与顾客字段投影位于适配层。需求引擎和配件构成按版本与校验和管理。 |
| [`app/admin`](../app/admin/) 与 [`app/admin_system`](../app/admin_system/) | 管理认证、角色权限、审批、告警和工作台，编排库、采购、商品、库存、作品、履约和售后模块。 |
| [`app/orders`](../app/orders/)、[`app/inventory`](../app/inventory/) 与 [`app/pieces`](../app/pieces/) | 本地订单生命周期、库存预留和流水、作品编号及绑卡等业务状态。 |
| [`app/shopify`](../app/shopify/) 与 [`app/tasks`](../app/tasks/) | App Proxy、Webhook 收件与去重，Admin GraphQL、镜像、异步草稿、履约、取消/退款和对账。Celery Beat 按计划派发后台任务。 |
| [`app/core`](../app/core/) | 错误响应、日志脱敏、加密、事务服务层、审计、撤销和紧急停止等共用能力。 |

## 数据库和数据处理

- PostgreSQL 16 保存业务与审计数据。迁移由 Alembic 管理，当前仓库 head 为 [`0032`](../alembic/versions/0032_klaviyo_worker_grants.py)（在 `0031` 基础上授予 `role_worker` 对 `klaviyo_unsubscribe_receipts` 的读写与 `outreach_contacts` 的插入权限以支持定时退订轮询）。使用独立角色区分顾客、后台、录入、Worker、迁移、只读及备份。初始化和授权脚本在 `tools/bootstrap_db_roles.sql`、`tools/bootstrap_backup_roles.sql`、`tools/grant_backup_access.sql`。PostgreSQL 云端连接使用 `sslmode=verify-full` 和镜像内 RDS CA，管理认证所用 Psycopg DSN 以 `postgresql://` 开头，Alembic 使用 `postgresql+psycopg://`。
- 业务更新、历史和加密快照由事务服务层统一写入，关键更新使用版本检查。账本或审计中设为只追加的表由数据库约束。敏感字段以 AES-256-GCM 封装，带表、字段及记录标识的上下文。KMS 包装数据密钥，查找摘要使用独立 HMAC 密钥。交接文档只引用配置项名称。
- Redis 是 Celery 消息代理，也保存部分运行状态缓存。紧急停止以 PostgreSQL 状态为准，Redis 保存副本。启用 TLS 的 AWS Redis 使用 `rediss://`。媒体、参考照片和 Shopify 原件使用私有 S3 媒体存储。
- 单地址结账先生成本地报价和库存预留，再由 Worker 建立 Shopify 草稿。顾客从同一报价查询付款链接进度；支付后 Webhook 和补拉流程核对 Shopify 实收及关联订单，再推进本地状态、清除付款入口、写库存流水。草稿创建、删除、发货、退款和漏收回补有各自的状态及幂等策略，详细条件见 [AWS Shopify 接入说明](../infra/aws/README.md#shopify-草稿订单接入)。

## 配置、测试与发布

- 本地参数见 [`.env.example`](../.env.example) 和 README。云环境按任务注入 Secrets Manager 配置。CloudFormation 的 `ActivateServices` 控制五类长期服务的任务数。`StorefrontAccountsEnabled`、`StorefrontCommerceEnabled`、`ReadingAiEnabled`、`StorefrontVerifyEnabled`、`KlaviyoOutreachEnabled` 均默认关闭，其中 `StorefrontCommerceEnabled` 控制测算、目录和交易相关开关，也决定 Storefront、Admin、Worker 是否注入测试读取密钥；`KlaviyoOutreachEnabled` 控制真实 Klaviyo HTTPS 发信与每 15 分钟退订抑制轮询（保持公网 2 路径不变）。验证期间使用的 `ShopifyIdentityProbe` 默认关闭。
- [`infra/aws`](../infra/aws/) 中的 CloudFormation 管理 VPC、Tailscale 路由器、RDS、ElastiCache、ALB、ECS、ECR、S3、KMS、CloudWatch、SNS 及调度。Worker 保留基于 Celery ping 的健康检查，总超时 20 秒。应用镜像和备份镜像分别构建，部署指向可验证的镜像摘要。
- [后端 CI](../.github/workflows/ci.yml) 用临时 PostgreSQL 与 Redis 跑检查、集成测试、参考验证和镜像构建，并在成功的 `main` 推送产出供发布使用的镜像归档。[主题 CI](../.github/workflows/storefront-ci.yml) 运行 TypeScript/Vite、Theme Check、Node 测试与 Playwright。[发布工作流](../.github/workflows/release.yml) 通过 GitHub Actions OIDC 使用对应 AWS 环境的发布角色，执行迁移、服务变更和冒烟，生产阶段另有审批与快照。当前自动发布的就绪状态见 [项目状态](PROJECT_STATUS.md#正在推进与已知问题)。

### WP0 发布 N+1（分两次发布）

N+1a 先发布不再更新原账本的新代码（兼容 0033 与旧镜像）：撤销在事务内保留紧急停机、批次与按操作 ID 排序的 advisory lock。原 operations 记录不加行锁、不更新；追加 operation_reversals 以及业务字段历史、追溯事件，所有当前状态和外部影响从 operation_effective 读取。确认 N+1a 已在测试环境发布并验证撤销后，再单独合并及发布 N+1b 的 0034，通过触发器和权限回收强制原账本只追加。0034 发布后不得回滚到仍更新原账本的镜像。
