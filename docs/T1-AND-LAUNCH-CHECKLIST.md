# Orfate 同事接入（T1）与正式上线一页纸核对单

> **适用基线**：AWS `us-east-1` 测试环境与开发店草稿 `Orfate v2.7.5`（`#160807059646`）已于 2026-12-06 全部完成工程与运维演练闭环（详见 [PROJECT_STATUS.md](PROJECT_STATUS.md)、[F2-verification.md](../acceptance/F2-verification.md)、[F3-acceptance.md](../acceptance/F3-acceptance.md)、[F5-launch.md](../acceptance/F5-launch.md)）。本文汇总剩余全部需要**人员协作、商业/法务决策及正式生产配置**的执行项，可直接按节逐项打勾。

---

## 一、同事接入与真实录入验收（T1，测试环境）

### 1.1 Tailscale 最小权限接入（2026-12-07 已通过）
- [x] 确认同事已加入 Tailnet（`cn521.github`，`yunpeng` / `2d55bnkwzt@privaterelay.appleid.com`）且本机设备处于 `Connected` 状态。
- [x] 在 Tailscale Admin Console 的 Access Controls 中，为同事账号新增最小权限 `grants`（参照现有测试账号规则）：
  - 允许 `10.70.2.0/24`、`10.70.3.0/24` 的 **TCP `443`**（内网后台与录入 ALB）。
  - 允许 `10.70.0.2/32` 的 **UDP/TCP `53`**（VPC Split DNS，用于解析 `admin-test.zhonghaohao.win` 与 `intake-test.zhonghaohao.win`）。
  - 禁止 SSH / PostgreSQL / 公网子网与全通放行；保存策略后用 Policy Test 验证 `443` 放行、`5432`/`22` 拒绝。
- [x] 同事本机验证直连解析（无需 `--connect-to`）：
  - `https://admin-test.zhonghaohao.win/` 返回登录页；
  - `https://intake-test.zhonghaohao.win/healthz` 返回 `{"status":"ok"}`。

### 1.2 独立后台员工账号与 Passkey（2026-12-07 已通过）
- [x] 超管登录 `https://admin-test.zhonghaohao.win/` →「账号与权限」新建同事独立员工账号 `yunpeng`（不共用 `owner-test`），含 `intake.submit` 与业务权限。
- [x] 通过离线 Argon2 哈希与一次性私网任务初始化 12 位以上强密码（密码未入日志、未入聊天）。
- [x] 同事在本人设备登录 `https://admin-test.zhonghaohao.win/` 完成两步验证绑定，确认超管账号管理与紧急停机入口被隔离拒绝。

### 1.3 真实素材录入与业务流程验收（暂缓，待真实色卡与 RAW 素材到位后执行）
- [ ] 同事本机安装录入工具依赖并启动本地界面：
  ```powershell
  python -m pip install -r intake/requirements.txt
  $env:ORFATE_INTAKE_URL = "https://intake-test.zhonghaohao.win"
  python -m intake.local
  ```
- [ ] 同事在测试后台使用本人账号 + 新鲜两步验证签发 **1 小时录入令牌**，粘贴到 `http://127.0.0.1:8765/`。
- [ ] 使用真实天然石 **RAW 照片 + 色卡** 完成一次端到端验收：
  - 色卡拟合（CAM16-UCS 色差达标）→ 提交新色号与配件资料 → 确认后台「色号库 / 配件库」可查、RAW 留在本机、仅参考 JPEG 上传至私有 S3；
  - 在后台「商品」页体验新建/编辑商品、传图并一键同步到 Shopify 开发店；
  - 体验一次「产品构成工作台」预览计算与保存、及「订单 → 打包绑卡 → `/zh/pages/verify` 查验（含发货实拍图）」。
- [ ] 将验收日期、脱敏结论与发现项补记到 [F3-acceptance.md](../acceptance/F3-acceptance.md)。

---

## 二、正式上线前商业、内容与法务确认（F2 开放项）

| 类别 | 待确认事项 | 责任角色 | 状态 |
|---|---|---|---|
| **素材与文案** | 正式天然石商品实拍图、品牌页（About / How It Works / World of Orfate / FAQ / Journal）正式中英文定稿 | 品牌 / 内容 | [ ] |
| **设计签收（WO07）** | 设计负责人逐项审阅并书面签收 264 张 `v4.7` 视觉截图（29 模板 × 适用配色 × 3 宽度；台账见 [WO07-DESIGN-SIGNOFF-LEDGER.md](../acceptance/WO07-DESIGN-SIGNOFF-LEDGER.md)，本机交互画廊与 58.14 MB 离线包已就绪）；正式商拍图到位后另复验深色模式作品图像素不变 | 设计负责人 | [ ] |
| **Shopify 正式店** | 正式店套餐、主域名、支付网关（Shopify Payments 等）、美国各州税率、运费模板、订单/发货邮件模板、托管登录/结账页中文译文复核 | 店铺运营 / 财务 | [ ] |
| **应用分发（V11a / V11b）** | 确认正式店与自建应用同组织归属、`2026-10` 权限清单、受保护客户数据授权，及 3 条隐私合规 Webhook（`customers/data_request`、`customers/redact`、`shop/redact`）正式登记 | 技术 / 隐私 | [ ] |
| **商业规则（V1b / V3a / V3b / V4）** | 确认亲友购买门槛/赠品口径（如首期启用）、12 小时预留/到期策略、退换货差价规则、首发承运商与真实运单 `DELIVERED` 事件、无回传自动确认天数 | 运营 / 物流 / 售后 | [ ] |
| **账户与客服（V5a / V5b / V7）** | 明确 Shopify 新版客户账户换邮箱/手机号策略与 D11 协同口径；确认客服入口（Shopify Inbox 选型与上下文脱敏） | 产品 / 客服 | [ ] |
| **法务与财务（V2b / V6 / V8a / V8b / 补充 05–06）** | 逐单手续费核对（V2b）；换手机号营销短信授权（V6）；DOJ 跨境访问与三地备份位置（V8a / D22）；IRS 税务留存年限（V8b）；美国各州隐私链接/GPC/像素声明（补充 05）与泄露通知矩阵（补充 06） | 法务 / 财务 | [ ] |
| **移动端兼容（补充 04）** | iOS / Android 真机在 Instagram、TikTok 内置浏览器验证 Shopify 客户账户发码登录、回跳与退出 | QA | [ ] |
| **供应商与外设（V9a / V9b / 补充 07–08）** | Tailscale 商用套餐与 Tailnet Lock 策略（V9a）；KMS 密钥保管与双人恢复流程（V9b）；Klaviyo 退订入口方案（补充 07）；各云/监控/地图/通知产品报价与退出条款归档（补充 08） | 运维 / 安全 / 采购 | [ ] |

---

## 三、GitHub 保护与生产 AWS 建栈参数清单

### 3.1 GitHub 仓库治理（上线前必做）
- [ ] 升级 GitHub 计划（Pro / Team）以解锁私有仓库分支保护与环境审批。
- [ ] 为 `main` 分支开启保护：要求 PR 审阅、要求 `Orfate CI`（`checks` + `image`）与 `Orfate Storefront CI` 全绿、禁止强推。
- [ ] 创建 GitHub `production` Environment：绑定仅允许 `main` 部署、配置至少 1 名人工审批人，并写入生产 6 项 `ORFATE_AWS_*` 变量（指向生产账号与生产 OIDC 角色）。

### 3.2 生产 AWS 7 栈部署核对（仅在生产账号执行，勿与测试混用）
按 [infra/aws/README.md](../infra/aws/README.md) 顺序部署：
1. [ ] `orfate-prod-network`：生产独立 VPC CIDR（与测试 `10.70.0.0/22` 及默认 VPC 不重叠）、双可用区公私子网与 NAT。
2. [ ] `orfate-prod-tailscale`：生产专用路由节点，批准生产私有子网与 VPC DNS 路由，仅向授权员工放行 TCP `443` 与 DNS `53`。
3. [ ] `orfate-prod-foundation-prerequisites`：生产 KMS `StorageKey`（含 CloudWatch SNS 授权）与 `RedisAuthSecret`。
4. [ ] `orfate-prod-foundation`：生产多可用区 RDS PostgreSQL 16（**自动备份保留期 ≥ 14 天**、开启只读副本供 F1 报表核验）、ElastiCache Redis（开启 TLS）、加密 S3 媒体桶、不可变 ECR、内外 ALB（绑定正式域名 ACM 证书）。
5. [ ] `orfate-prod-application-key`：生产独立应用主密钥（开启自动轮换），按职责分别初始化 6 份 Secrets Manager 项（`admin`/`storefront`/`intake`/`worker`/`beat`/`migration`）及 `backup`。
6. [ ] `orfate-prod-services`：填入生产 `ShopifyShopDomain`、`ShopifyLocationId`、`ShopifyPublicationId`、`AdminHost`、`ReadingAiBaseUrl`；按审批开启 `StorefrontAccountsEnabled`、`StorefrontCommerceEnabled`、`ReadingAiEnabled`、`StorefrontVerifyEnabled`；写入同源 `ORFATE_LOCAL_READING_KEY`、`ORFATE_LOCAL_PIECE_LOOKUP_KEY` 与生产 `ORFATE_AI_API_KEY`。
7. [ ] `orfate-prod-operations`：接入生产 **Backblaze B2 `COMPLIANCE` 对象锁桶** 与离线保管的生产 `age` 公私钥对（私钥永不上传 AWS）；确认双 SNS 告警邮箱订阅生效；开启 `BackupScheduleState=ENABLED`；设置无密码正式店的 `StorefrontProbeUrl`（如 `https://<正式域名>/apps/orfate/v1/ping`）；跑通一次生产离线恢复演练与 F4 回退演练。

---

## 四、上线日执行与 72 小时值守速查（F5）

### 4.1 同一候选提交的上线前关口
- [ ] 对生产候选提交执行 **F1 全量 17 项预检**（非库 8 项 + 生产只读库 9 项全过）：
  ```powershell
  python -m tools.preflight --environment production --evidence intake/workspace/f1/prod-evidence.json
  ```
- [ ] 记录回退基线：旧发布主题 ID、当前稳定应用/备份镜像摘要、最新 RDS 快照与 PITR 时间点。
- [ ] 将候选主题以**未发布草稿**上传正式店，内部走通首页、测算 + AI 解读、推荐、商品详情、购物袋、结账前流程与查验页，核对无误后由店铺负责人点击发布并登记精确发布时间 `ReleasedAt`（含时区）。
- [ ] 正式发布后完成 1 笔真实下单与原路退款验证，并跟踪首笔真实顾客订单付款 → 发货 → 签收 → 加入持有。

### 4.2 发布后 24h / 48h / 72h 日报命令（`ReportDay` 依次取 `1`、`2`、`3`）
```powershell
$ReleasedAt = '2026-XX-XXTXX:XX:XX+08:00'
$ReportDay  = 1
$Base       = 'intake/workspace/f5'
New-Item -ItemType Directory -Force $Base | Out-Null

# 1. 生成当前 UTC 窗口边界（from_utc / to_utc_exclusive）
$Period = python -m tools.launch_summary --released-at $ReleasedAt --day $ReportDay | ConvertFrom-Json

# 2. 在生产只读连接（BEGIN READ ONLY）采集数据库计数
psql -XqAt -d "service=$LaunchReportService" -v ON_ERROR_STOP=1 `
  -v "window_start=$($Period.from_utc)" -v "window_end=$($Period.to_utc_exclusive)" `
  -f tools/launch_daily_counts.sql > "$Base/database-counts-$ReportDay.json"

# 3. 结合 CloudWatch ALB / 告警 / Logs Insights 计数 JSON 生成零 PII 日报
python -m tools.launch_summary --released-at $ReleasedAt --day $ReportDay `
  --database-counts "$Base/database-counts-$ReportDay.json" `
  --cloud-counts "$Base/cloud-counts-$ReportDay.json" > "$Base/day-$ReportDay.json"
```

---

## 附：测试环境费用控制提示
- 测试环境 5 个 0.5 vCPU / 1 GiB Fargate 服务常开计算费用约 **\$0.123/小时**（约 \$90/月）；如联调间歇数日无需访问，可将 `orfate-test-services` 参数 `ActivateServices` 暂设为 `false` 缩容至 0（数据与配置完整保留），需要预览时改回 `true` 约 2 分钟即可恢复。
