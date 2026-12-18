# Orfate 项目状态

本页更新至 2026-12-07（台北时间）工单 01–07 全部本地工程闭环（含 T1.1/T1.2、WO06 E-2/E-3、E-1 staging 缩容 `0/0`、WO07 原生 200% 缩放、VoiceOver 五流程实机语音、购物袋慢响应异步焦点回归及 264 张截图完整性核验与设计签收包就绪，提交 `e797283` / `8ddef87`）。2026-12-18 起按 AGENTS.md 采用 Claude 项目经理与独立审核、Codex / Antigravity 开发分工和独立工单分支。原接力分支 `origin/feat/antigravity-continue` 的同步另待项目负责人同意。AWS、Shopify 和 GitHub 外部状态来自 [F2 最新复核](../acceptance/F2-verification.md#法务网络和灾备) 和 [F3 实测](../acceptance/F3-acceptance.md#aws-测试环境启动核验)。继续联调前以实时查询为准。

## 已完成和已验收

| 领域 | 目前证据 |
|---|---|
| 店铺主题 | Shopify Liquid 主题和本地预览可用，包含天然石手串样图、测算、目录、账户、购物袋、结账和订单页面。English／简体中文切换已在开发店预览验证，包括刷新保持和 390px 页头。2026-12-05 已按 `Orfate_店铺预览_v4.7.html` 完成阶段 3 全部页面 1:1 视觉、菜单栏与控件交互对齐：Songmont 式纯文字顶栏（深炭色测算页自动切换暗底顶栏）、分组左侧抽屉与四列页脚、全局底部 Toast、84svh 主视觉左右箭标轮播、列表页 `modebar`、测算页 Step 1 双按钮与 Step 2 全部 `v4.7` 控件（公历/农历 4 下拉联动 + 1900–2100 农历转公历算法、3 下拉出生时间、可搜索城市组合框、3 按钮性别切换、纯 CSS 抗 CSP 下拉箭标与仪式遮罩）、结果页五列矿物卡与复制访客码、我的主页自定义矿物进度条、购物车/订单/查单页 `bg2` 顶部与面包屑、商品详情实底「为谁选购」、暗底 FAQ 手风琴、双列查验页与结账编号进度条；Theme Check 0 错误/0 警告、`design-audit.mjs` 36 组 1,527 项全过、单元测试 4/4、Playwright 31/31 全过（含 WCAG AA 与 320/390px 零溢出），并经 `--nodelete --only` 精准推送至开发店草稿主题 `#160807059646`（保留原功能开关，未改动已发布主题 `Horizon`）。正式照片、全站业务文案和 Shopify 托管页面的译文完整度仍待验收。2026-12-18（WO23）修复顶栏购物袋触发链接在动态模块加载完成前激活会跳转 `/cart` 的竞态，改为入口脚本同步拦截并在模块就绪后打开抽屉，消除慢响应焦点测试间歇失败。 |
| 测算与账户 | 封存参考算法已接入，既有默认参考验收记录为需求引擎 311 条和产品构成 27 项。本地和开发店已覆盖访客测算、结果回读和登录后保存；开发店经 AWS App Proxy 已完整通过 **V10a**（ping）、**V10b**（访客、登录、退出三态，探针验完已关闭）与 **V10c**（2/12/16 MiB 附件上传、视频 Range 播放拖动、付款轮询中断手动恢复，以及受控延迟 0–55s 通过 / 65s 504 定位约 60 秒代理超时上限，临时探针已全量拆除）。2026-12-06 已上线 OpenAI 兼容中英文双语流式 AI 测算解读（`7b79e99` → `e0cd63d`、Alembic `0030`）并在 AWS 测试环境接入 DeepSeek（`deepseek-chat`）实测通过：英文（21 段 / 1,189 字符、`23.12s`）与 `/zh` 简体中文（15 段 / 367 字、`16.72s`）均实时流式输出至 `ready`，完结自动清空 `inputs_enc`、仅传 14 项无 PII 结构化字段、支持跨语言按需生成缓存并验证超时保护。 |
| 订单与履约 | 开发店直连 AWS 的首次访客交易已跑通加购、USD 56.00 报价、异步草稿、Shopify 测试网关、`orders/paid` 投递和落库。订单为 `paid`，支付链接清除，可售库存由 1 减至 0，访客查单返回 200。开发店另有隔离环境验证漏收补拉、草稿到期、发货、仓位对账、原路退款和未发货已付款取消的证据。真实承运商送达、正式支付与生产联调待验收。 |
| 后台与录入 | 后台已具备账号权限、审批、库与采购、商品、库存、实拍图、发货、售后与 AI 解读管理等模块的源码与验证。2026-12-05–06 已完成多阶段后台升级并上线 `https://admin-test.zhonghaohao.win/`：① 阶段 1 按 `Orfate_店铺预览_v4.7.html` 风格完成暖米石色 + 五行矿物色系 UI、4 组业务导航、中文结构化采购/配件表单、色卡测色引导入口及超管运营字段权限修复；② 阶段 2（`803879a`）上线后台直接新建/编辑商品、商品传图（经 S3 `catalog-uploads/*` + Shopify Staged Uploads）与一键推送 Shopify 双向同步；③ `e04e70a` 升级「系统 → AI 接口与提示词版本」界面，支持 `OpenAI 兼容接口`（DeepSeek/OpenAI/OpenRouter）版本管理、回落率统计与中英文失败解读一键重试。AWS 测试后台已在 Chrome 经 Tailscale 使用测试超管登录并绑定 WebAuthn Passkey。录入工具拥有本地页面，AWS 录入 API 可经 Tailscale 访问，已验证 `/healthz`；真实素材的完整录入流程待验收。 |
| 测试基础设施 | AWS `us-east-1` 精确保留 7 套活跃测试栈（历史回滚空栈/空桶/空 ECR 已退役）。测试库为 PostgreSQL 16.16、Alembic `0032`（2026-12-07 经 `Orfate AWS release` Run `47761117723` 部署 `2dba109` 完成升级，通过 8/8 线上实测及 WO06 E-2/E-3 实网闭环）。全部 3 条 CloudWatch 告警（`PublicErrorRate`、`BackupFailureAlarm`、`BackupMissingAlarm`）均为 `OK`，每日异地加密备份保持 `ENABLED`。WO06 验毕后已按 **E-1** 将 `orfate-test-services` 的 `ActivateServices` 缩回 `false`（5 个 ECS 服务当前 `0/0`，其余参数、数据、S3 与每日 B2 备份完整保留；下次联调切回 `true` 约 2 分钟恢复在线）。详见 [F3 实测](../acceptance/F3-acceptance.md#aws-测试环境启动核验) 与 [WO07 视觉验收报告](../acceptance/WO07-VISUAL-ACCESSIBILITY-REPORT.md)。 |
| Shopify 联调 | Orfate Dev 应用最近记录为 `orfate-dev-12`（ID `1281575190529`，2026-12-07 经 Admin GraphQL `currentAppInstallation.accessScopes` 只读回读确认为 **21 项展开权限**，含 9 项 `write_*` + 9 项自动伴生 `read_*` + 3 项只读 `read_customers`/`read_discounts`/`read_locations`，对应 OAuth 最小去重集合 12 项），开发店为 `orfate-dev-bpug5ck1.myshopify.com`。App Proxy 指向 AWS 测试入口，六条开发店 Webhook 指向 AWS。2026-12-06 已补齐开发店全部内页（`about` 可见 + `how-it-works`/`our-world`/`faq`/`verify`/`wishlist`/`my-pieces` 与 `journal` 博客），经真实 S3 `catalog-uploads/*` + ECS Worker `product_upsert` 同步上架 4 款五行天然石手串（木 `ORF-DEMO-WOOD-01`、火 `ORF-DEMO-FIRE-01`、土 `ORF-DEMO-EARTH-01`、水 `ORF-DEMO-WATER-01`），配合既有金/水样品 `ORFATE-DEV-TEST-PIECE` 实现全五行 5/5 `ACTIVE` 覆盖；同步修复中文 Shopify Unicode handle 卡片过滤与列表首屏闪烁（`1617e2f`，Release Run `47618492043` + 草稿主题 `#160807059646`），线上 `/listing` 与 `/products/cards` 均完整返回全部 5 款手串。验证码、Passkey、访问凭据和付款链接都由所属系统管理。 |
| 发布与运维准备 | 远端 `main` 已建立并设为默认分支，GitHub `test` 环境已锁定仅允许 `main` 部署（策略 ID `69513975`）。`Orfate CI` 与 `Orfate AWS release` OIDC `test` 发布已多次端到端验证通过（最近 `79aa4d9` Run `47640111157`，`production` 作业安全阻断于审批）。2026-12-06 已全部完成测试环境运维、预检与核心功能实测闭环：① SNS 双主题邮件告警确认与全部 3 条 CloudWatch 告警转 `OK`；② Backblaze B2 `COMPLIANCE` 对象锁异地加密备份上线与 `BackupScheduleState=ENABLED` 每日定时备份；③ 本机离线 `age` 解密 + 空库 `postgres:16` 恢复演练（`2.476s`）；④ AWS 实地 F4 回退与滚回演练（`197.13s` / `197.29s`，含 RDS PITR 核验与全 TLS 探活）；⑤ `tools/preflight` 测试环境 F1 全 17 项只读总检（云/网络/密钥/B2/主题 6 项 + 数据库 7 项全过，修复 `ORFATE_ADMIN_DATA_KEY_ARN` 误报）；⑥ DeepSeek 中英文双语流式 AI 解读实测上线；⑦ Shopify 隐私合规三项 Webhook（V11b）上线、F2 补充 02 并发库存幂等实测通过，开发店归档 2 件旧孤儿品并导入 25 条 `zh-CN` 商品/页面译文；⑧ 实体作品卡查验 `/proxy/v1/verify` 与私有实拍图 `/proxy/v1/verify/photo`（`StorefrontRuntimeRole` 最小权限 S3/KMS 只读）全链路实测闭环；⑨ 后台阶段 2 传图 S3 + 建品 + ECS Worker 推 Shopify 全链路实测闭环并零残留清理；⑩ F5 72 小时值守日报链路在测试环境真实 24 小时 UTC 窗口实地跑通，并退役清理 `orfate-test-foundation` / `orfate-test-foundation-v2` 全部回滚遗留空栈、空桶与空 ECR。`StorefrontProbeUrl` 因开发店密码门设计按预期留空，正式无密码生产店启用。 |

### 首期推荐规则核验（2026-12-07）

- **本地验收已关闭。** 隔离 PostgreSQL 16／Redis 上独立重跑 11/11 通过，覆盖默认排序、分区成员、利润率维度禁用、异常回落和告警。
- **staging 配置回读通过。** 一次性 AdminTask 在只读事务中确认 `merch_rules` 0 行、两类开放目录告警 0 条。任务已退出。
- **开发店默认排序核验通过。** 未发布草稿的五款有属性测试商品返回顺序与 staging 只读快照一致，有货筛选保序，重复请求顺序一致。无属性目录为空，正式目录及个性化排序另行验收。验收后五个 staging ECS 服务恢复为 `0/0/0`。
- **验收状态。** 卷 5 §4.12 计为部分覆盖。矩阵共 69 项，已通过 3、部分覆盖 46、待验证 4、待签署 9、二期 7。证据见 [F3 staging 核验](../acceptance/F3-acceptance.md#首期推荐规则-staging-核验2026-12-07) 和 [首期验收矩阵](../acceptance/FIRST-RELEASE-MATRIX.md)。

### WO09 后台出生资料修复（2026-12-18）

- Claude `a34fd3d` 经 Codex 独立复核后合并候选 `09a6d47`。修复前复现 `InvalidTag`，修复后 UTC 隔离 PostgreSQL 16 / Redis 全量 220 项通过。卷 5 §4.11 保持部分覆盖，待浏览器和目标环境验证。见 [F3 WO09](../acceptance/F3-acceptance.md#后台完整出生资料读取修复2026-12-18)。本轮无外部系统变更。

### WO18 开发流程规范入仓（2026-12-18）

- 项目负责人于 2026-12-18 15:14（UTC+8）批准的 [开发流程规范 v0.4](DEVELOPMENT_PROCESS.md) 随 WO18 入仓，合并后进入试运行，配套 [模板](templates/)、[工单台账](work-orders/README.md)（补登 WO01–WO22）和首批 [裁决记录](decisions/README.md) ADR-0001～0005。GitHub 分支保护、机器账户与合并方式设置在 WO21 由项目负责人执行，此前按规范 §6.1 过渡期规则合并。WO18 已合并（`642da0f`），Codex 最终复审通过，合并后 CI 全绿（Run `50249788462`）；r2 审核记录已归档（`5004983`）。本轮无外部系统变更。

## 正在推进与已知问题

- **产品经理自助体验**已完成独立只读账号预演。用户在已接入 Tailscale 的设备上完成首次登录和两步验证，用普通员工账号读取了测试商品、库存和订单，账号管理接口拒绝访问。产品经理本人在其设备和独立账号上的体验、真实素材录入仍待验收。[测试后台](https://admin-test.zhonghaohao.win/) · [F3 预演记录](../acceptance/F3-acceptance.md#aws-测试环境启动核验)
- **自动发布安全与可用性（测试环境已闭环；生产侧待升级 GitHub 计划）**。2026-12-04 已通过 `Orfate CI`（`47364610718`）与 `Orfate AWS release`（`47365726702`）端到端实测验证 `test` 自动发布：`orfate-test-release` 信任策略严格锁定 GitHub 不可变 ID `sub`（`repo:CN521@50309542/Orfate@1478791413:environment:test`），`OrfateTestReleasePolicy` 保持最小权限（`ecs:RunTask` 限定测试迁移任务 + `ecs:cluster` 条件、`iam:PassRole` 按服务拆分、`iam:PutRolePolicy` 仅限 `BackupSchedulerRole-*`、对自身及 `orfate-test-services-*` 经模拟确认拒绝）；`release.py` 已补齐 `compact_template()` 与 `stack_tags()`。私有免费仓库调用 `branches/main/protection` 返回 HTTP 403，正式生产发布前需升级 GitHub Pro/Team 以开启 `main` 分支保护与 `production` 人工审批人。[AWS 交接复核](../acceptance/AWS-staging-handoff.md#codex-接班复核)
- **告警和异地备份（测试环境已闭环）**。2026-12-06 已完成：① 两个 KMS 加密 SNS 主题（`Urgent`、`Important`）邮件订阅确认与可控测试告警实投（`MessageId` `8f4ab80f...` / `7ce2a5a7...`）；② Backblaze B2 `us-east-005` 私有加密 + `COMPLIANCE` 对象锁桶 `orfate-test-offsite-backup` 接入，ECS `BackupTask`（`2cc75c74...`）首次实跑 `backup_success` 并落盘 7 个 `COMPLIANCE` 锁定对象（DB 保留 30 天、媒体及清单保留 730 天），CloudWatch 记入 `BackupSucceeded = 1.0`，且已通过变更集 `enable-staging-backup-schedule` 开启每日定时备份（`BackupScheduleState=ENABLED`）；③ 本机以 `pull_backup.py` 拉取校验并用离线 `age` 私钥完成内存解密与 `postgres:16` 空库 `pg_restore` 恢复验证（总耗时 `2.476s`，核对 `alembic_version=0029`、5 款五行手串及 5 条媒体清单记录）。现有测试 RDS 自动备份保留 1 天；正式环境异地桶、正式离线密钥托管与 RDS PITR 留待生产上线前签署。[恢复演练记录](../acceptance/Recovery-drill.md#测试环境异地加密备份与离线恢复实测2026-12-06)
- **V10c 上传、延迟、流式播放与付款轮询（已完成闭环）**。开发店草稿主题经 App Proxy 和 AWS 测试环境已完成 2 MiB 照片、12 MiB 视频及 16 MiB 混合附件上传（混合附件首试中断后同键重试 200、24.51 秒），12 MiB 视频重载后可播完并拖动（HTTP 206 及匹配 `Content-Range`）；实测通过付款轮询 6 次耗尽、`Check payment status` 离线中断降级（`ERR_INTERNET_DISCONNECTED`，不重复下单）及恢复网络后手动找回付款链接；并经临时测试探针配对实测确认 Shopify App Proxy 0–55 秒延迟全部返回 200、65 秒返回 504（直连公网 ALB 65 秒仍返回 200），实证代理超时上限约 60 秒（临时探针已全量拆除并确认恢复 404）。[完整实测数据](../acceptance/F2-verification.md#上传与响应延迟)
- **已修复的历史故障**。后台会话的 500 由 Psycopg 连接串前缀不兼容引起，测试后台换为 `postgresql://` 后未登录返回 401。Worker 原健康检查总超时 4 秒，低配 Fargate 上导入耗时约 7.45 秒；模板改为 20 秒并已在 AWS 验证健康。当前没有确认的这两项复发证据。
- **模板体积（已解决发布传输余量）**。`infra/aws/services.json` 原始文件为 51,136 字节，2026-12-04 已在 `infra/aws/release.py` 增加 `compact_template()` 自动以紧凑 JSON 传参（实测压缩后 28,969 字节，距 CloudFormation 51,200 字节上限保留 22 KB+ 余量，同时仓库源文件保持易读）。

## 待处理事项清单（2026-12-07 确认）

> 详细执行清单与签署表单见 [T1 接入与上线核对单](T1-AND-LAUNCH-CHECKLIST.md) 与 [F2 裁决与签署启动包](../acceptance/F2-DECISION-AND-SIGNOFF-PACK.md)。以下均为明确暂缓或待对应职能书面拍板的开放项：

1. **T1.3 真实色号与天然石实拍录入验收（延后）**：T1.1（Tailscale 最小权限直连）与 T1.2（同事独立账号 `yunpeng` 首登两步验证与权限隔离）已通过；待真实天然石 RAW 照片与色卡到位后，再走通 `intake.local` 色卡测色、色号建档及跨机一致性核对。
2. **S-03 运费与发货前取消手续费（D7 / D9，待定）**：美国包邮门槛、基础运费与超月免费 3 次后取消手续费，留待开业前由运营/财务书面确认。
3. **S-03 退换货期限与手串重串政策（D25，待定）**：签收后退换窗口、回寄运费承担、换货差价规则及手串免费重串服务，留待法务/售后书面确认。
4. **S-05 事务邮件与短信通道选型（D31 / V6，待定）**：事务邮件服务商（AWS SES / Postmark）及首期是否开通短信，留待法务确认 TCPA 换号短信授权（V6）后再定案。
5. **S-06 美国首发承运商与自动签收天数（V4 / D24，待定）**：首发承运商（USPS / UPS / FedEx）及无送达回调自动签收兜底天数（当前代码默认 14 天）与打包台方案，留待实单测试 `DELIVERED` 回传后再定案。
6. **其余 F2 商业、法务、内容与生产治理签署（S-01 / S-02 / S-04 / S-07 / S-08 / S-09，待签署）**：正式店支付网关与逐单手续费核对、美国各州销售税与留存年限、律师审定英文政策页/GPC/像素声明、跨境合规与供应商 DPA、5600K 正式商拍与实体防伪卡、正式英文文案与 AI 提示词定稿、升级 GitHub Pro/Team（解锁 `main` 保护与 `production` 人工审批）、开通生产独立 AWS 账号并配置 `StorefrontProbeUrl` 与生产 3 位超管硬件密钥。
7. **WO07 `v4.7` 264 张视觉截图设计人工签收（待办，可与 S-01–S-09 并行）**：步骤 1 已核验 264/264 张 PNG 全部可读（`0` 损坏/`0` 断链，`4d2c10d..89cb891` 视觉零差异），交互审阅画廊（`intake/workspace/f3/visual-2026-12-07T05-45-59.534Z/review-gallery.html`）、离线内部压缩包（`intake/workspace/f3/orfate-wo07-visual-264-4d2c10d.zip`，`58.14 MB`）与签收台账（[WO07-DESIGN-SIGNOFF-LEDGER.md](../acceptance/WO07-DESIGN-SIGNOFF-LEDGER.md)）均已就绪；当前已签收 `0` / 有差异 `0` / 待复验 `0` / 待审阅 `264`，待设计负责人择期审阅并书面签收后回写关闭（正式 5600K 商拍到位后另复验深色模式中心像素）。
8. **WO07 其余暂缓／建议项**：iOS / Android × Instagram / TikTok 四组真机内置浏览器验证（补充 04，当前暂缓，待恢复通知后再安排）；固定 `x86_64` AVX-512 节点严格浮点模式留档（卷 2 §4.7 建议项；当前 `arm64` 默认容差 311/0 与 27/27 已登记）；WO08 正式上线暂不启动。*(注：WO06 E-2 开发店草稿 `#160807059646` 原生 Shopify Inbox、E-3 staging + Klaviyo 实网闭环及 E-1 staging 缩容 `0/0` 均已于 2026-12-07 完成。)*

## Git 与仍需确认的资料

本次交接开始时 `feat/antigravity-continue` 已与远端对齐，`git status --porcelain=v1 --untracked-files=all` 为空。没有待保留的已跟踪修改、暂存修改或未跟踪文件。常规 Git 状态不包含被忽略的本机数据和凭据。

`README.md` 引用的 `Orfate_店铺预览_v2.7.5.html` 在本次工作区根目录未找到，也不在当前 Git 跟踪列表。如果后续设计必须比对这份源稿，需要用户提供或指明确切位置。现有 Shopify 主题工程和已跟踪的预览素材可直接从仓库恢复。
