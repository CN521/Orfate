# F2 待核实事项清单

核对日期为 2026-11-24（香港时间），代码依据为 `b2bd367`。清单沿用[交接包 V1–V12][decision-list] 的编号，合并各卷重复条目，并补入其余实质核实项。

“已核实”只适用于该行写明的公开事实或本地测试。“部分核实”仍需补项目证据。“待确认”需相应负责人签署。核实人为本次资料与本地核对者，验收角色为下一次签署的责任岗位。关闭条目时记录实际核实人、日期和已脱敏的证据位置。首期适用的开放项是上线关口，D32 随首期单地址范围延后。项目负责人于 2026-11-24 确认校订 **V11a** 对应的卷 4 §6.1，本地单卷 HTML 已写回，合订本和 PDF 待统一升版时同步。交接包原文见 [卷 0 §10.3][vol0]、[卷 4 §16.2][vol4] 和 [阶段 F §3][phase-f]。

2026-11-29 通过 Shopify Dev Dashboard 确认 Orfate Dev 已创建，类型为开发商店，套餐为 Basic，完整域名为 `orfate-dev-bpug5ck1.myshopify.com`。同名开发应用已创建，初始版本 `orfate-dev-1` 已生效。用户在开发店前台确认 `/apps/orfate/v1/ping` 经临时 HTTPS 隧道返回 `{"status":"ok"}`，访客、顾客登录及退出后三态分别返回 `empty → present → empty`。AWS 的目标国家为美国，此前测试区域为 `us-east-1`，测试网络栈已删除。以下核对以公开资料、本地仓库和已注明的开发店证据为依据。[项目进度记录](../README.md#待处理事项) · [AWS 联调步骤](../infra/aws/README.md)

## Shopify 和订单

| 编号与事项 | 状态与结论 | 项目验收条件与负责角色 | 核实人及日期 | 出处 |
|---|---|---|---|---|
| V1a · Functions 与套餐 | **已核实（公开能力）**。自定义应用中的 Functions 要求 Shopify Plus。通过 Shopify App Store 分发且带 Functions 的公开应用可在各套餐使用，具体 Function 仍可能有 Plus 限制。 | 涉及 Functions 的功能启用前，由 Shopify 负责人记录目标店套餐、分发方式和具体 Function 的限制。 | Codex · 2026-11-24 | [Shopify Functions](https://shopify.dev/docs/apps/build/functions) |
| V1b · 亲友门槛、自动加赠品、一口价 | **部分核实**。Cart/Checkout Validation 可用于结账约束。Shopify 原生 Buy X Get Y 由顾客先把合格商品及赠品加入购物袋，自动折扣本身负责定价。自动加赠涉及独立的增行流程，价格规则和套餐限制需分别验证。 | 商业规则负责人明确“为亲友购买”的计数、选定赠品资格及一口价口径。Shopify 技术负责人为进入首期的规则验证绕过店铺购物袋、变更人数、撤销和库存边界。 | Codex · 2026-11-24 | [结账校验](https://shopify.dev/docs/api/functions/latest/cart-and-checkout-validation) · [买赠规则](https://help.shopify.com/en/manual/discounts/discount-types/buy-x-get-y) · [购物袋增行](https://shopify.dev/docs/api/storefront/latest/mutations/cartLinesAdd) · [Discount Function](https://shopify.dev/docs/api/functions/latest/discount) |
| V2a · Shopify 套餐和报表 | **已核实（公开能力）**。Basic 当前支持全部报表和自定义报表探索。套餐差异仍涉及员工账号及第三方承运商实时报价等。 | 店铺负责人核对实际套餐、报表权限，并跑一份销售与退款报表用于验收。 | Codex · 2026-11-24 | [Basic 功能](https://help.shopify.com/en/manual/intro-to-shopify/pricing-plans/plans-features/basic-shopify-plan) · [套餐比较](https://help.shopify.com/en/manual/intro-to-shopify/pricing-plans/plans-features/choosing-a-plan) |
| V2b · 逐单支付手续费 | **部分核实**。Shopify Payments 交易有 `OrderTransaction.fees`，余额交易提供费用及来源字段。其他网关及平台费用应以对应账单、网关和对账方式验证。 | 财务与 Shopify 技术负责人分别拿一笔支付和退款核对金额、币种、费用归集及可用权限。 | Codex · 2026-11-24 | [订单交易费用](https://shopify.dev/docs/api/admin-graphql/2026-10/objects/OrderTransaction) · [余额交易](https://shopify.dev/docs/api/admin-graphql/2026-10/objects/ShopifyPaymentsBalanceTransaction) |
| V3a · 草稿、预留和付款链接 | **开发店测试付款及本地对账已通过**。`orfate-dev-7` 声明 `write_app_proxy`、`write_draft_orders` 和 `read_orders`。安装页显示订单和在线商店均已授予查看及编辑权限。Shopify 测试支付网关显示已激活，`Orfate Test Piece` 在 `Shop location` 的可用库存和现货均为 1，后台商品 JSON 确认默认变体 ID 为 `49869308625086`。隔离本地已验证带签名的购物袋请求和 `orders/paid` 入库排队，拒绝无签名请求及无关主题，账号首页和登录顾客的结账地址读取通过，访客读取地址返回 401。草稿付款链接、取消关单和已付款校验等 5 项本地集成测试通过（模拟 Shopify）。隔离结账服务用开发店变体生成了 48.00 USD 商品小计和一笔待发送草稿。独立 Celery Worker 消费了签名付款事件，无匹配订单时将事件标记为待核对。开发店隧道已切换到结账服务，已通过 Shopify 应用权限预检并启动草稿 Worker。公开 HTTPS 实测未签名的 `orders/paid` 返回 401，无关主题返回 404，未签名购物袋返回 403。 | 用户报告 `orders/paid` 订阅脚本完成。首次真实草稿联调停在 `review`（`shopify_draft_rejected`），本地未记录 Shopify 草稿 ID 或付款链接。Shopify 只读计算报告 `example.test` 邮箱域名无效，按订单标记查询未找到远端草稿。已取消本地失败测试单并确认库存预留释放。改用 `example.com` 后，Shopify 报价预检通过，真实开发店草稿及 56.00 USD 付款链接已生成。Shopify 确认测试支付 56.00 USD，`orders/paid` 返回 200 并标记为 `processed`。本地订单更新为 `paid`，远端订单 ID 与回传一致，付款链接清除，本地可用库存由 1 降为 0。之后验证首期普通订单的 12 小时预留、到期前后链接、草稿作废、库存释放和付款临界点。定制启用前另测 14 天。运费及折扣同时核对 D9。 | Codex · 2026-12-01 | [草稿输入](https://shopify.dev/docs/api/admin-graphql/2026-10/input-objects/DraftOrderInput) · [草稿发票](https://help.shopify.com/en/manual/fulfillment/managing-orders/create-orders/send-draft) · [测试网关](https://help.shopify.com/en/manual/checkout-settings/test-orders/payments-test-mode) |
| V3b · 退货、换货和退款 | **部分核实**。本地 E6 已验证模拟退款和零元同款换货。开发店已验证测试支付的原交易退款、退款余额不一致拦截，以及未发货已付款订单的原路退款、关单与重跑幂等。[实测记录](F3-acceptance.md#本地交易演练) | 售后与 Shopify 技术负责人按 D25 继续验证退换货补退差价、退货入库去重及失败重试。 | Codex · 2026-12-03 | [换货流程](https://shopify.dev/docs/apps/build/orders-fulfillment/returns-apps/manage-exchanges) · [退款接口](https://shopify.dev/docs/api/admin-graphql/2026-10/mutations/refundCreate) · [本地 E6](../README.md#e6-售后与退款) |
| V4 · 承运商已送达 | **部分核实**。Shopify 有 `DELIVERED` 物流事件。项目从 `fulfillments/update` 的 `shipment_status` 读取状态，E5 用合成事件验证。 | 物流负责人确认首发承运商，技术负责人使用实际运单验证事件主题、状态字段、乱序及重放。无回传时的天数由物流负责人确认。 | Codex · 2026-11-24 | [Shopify 物流状态](https://shopify.dev/docs/api/admin-graphql/2026-10/enums/FulfillmentEventStatus) · [Webhook 主题](https://shopify.dev/docs/api/webhooks/2026-10) · [本地解析](../app/shopify/topics.py#L60) |
| V7 · Shopify Inbox 与自建窗口 | **部分核实**。Inbox 支持更改官方组件的外观、开始聊天的按钮和登录设置。已查文档未证明可把任意自建窗口交由 Inbox 接管，或由服务器按手册字段创建会话。 | 客服与技术负责人确认选型，验证登录、转人工接口、事件回传及脱敏上下文。 | Codex · 2026-11-24 | [Inbox 外观与入口](https://help.shopify.com/en/manual/inbox/chat-settings-and-appearance/settings) · [卷 4 §11.3][support] |
| V12 · 多地址结账（D32） | **第二期，待核实**。Shopify 支持按商品组拆分配送选项。草稿计算接受寄送地址。Giftship 的商品页列出一单发往多地址，计税与草稿订单兼容性需实测。首期采用单地址。 | 第二期由财务及 Shopify 技术负责人用两个州的地址核对各地址税额、支付次数、拆单、运费、退款及库存，书面选择方案。 | Codex · 2026-11-24 | [Shopify 拆分配送](https://help.shopify.com/en/manual/checkout-settings/split-shipping) · [草稿计算](https://shopify.dev/docs/api/admin-graphql/2026-10/mutations/draftOrderCalculate) · [Giftship 功能](https://apps.shopify.com/giftship) · [卷 4 §8.3][shipping] |

## 客户身份、代理和应用接入

| 编号与事项 | 状态与结论 | 项目验收条件与负责角色 | 核实人及日期 | 出处 |
|---|---|---|---|---|
| V5a · 新版客户账户自助换邮箱 | **部分核实，待账户流程决定**。Shopify 支持普通新版客户账户在 Profile 修改邮箱并验证，使用外部身份提供方的账户有例外。官方说明换邮箱后保留原邮件营销偏好。Orfate D11 的新旧邮箱验证、通知撤回、冷静期和归单要求需要确认如何与原生入口并用。 | 账户负责人决定保留哪些入口及 D11 如何生效。技术负责人用开发账号验证变更前后客户标识、订单归属、营销偏好和撤回。 | Codex · 2026-11-24 | [Shopify 客户账户](https://help.shopify.com/en/manual/customers/customer-accounts) · [卷 4 §4.7][identity] |
| V5b · 新版客户账户手机号登录 | **部分核实**。官方文档的默认登录为邮箱一次性验证码。Shop/Shop Pay 与身份提供方是另外的登录路径，实际开发店手机号登录能力待验。 | 账户负责人明确是否要求直接用手机号登录，技术负责人记录开发店实际登录方式及找回流程。 | Codex · 2026-11-24 | [Shopify 客户账户](https://help.shopify.com/en/manual/customers/customer-accounts) · [Shop 登录选项](https://help.shopify.com/en/manual/online-sales-channels/shop/sign-in-features) |
| V10a · App Proxy 签名 | **本地签名测试、开发店及 AWS 测试环境探活通过**。采用官方登录与未登录两组示例比对签名，覆盖重复查询值、签名篡改、身份参数重复及时间窗。2026-12-04 将 `Orfate Dev` 升版至 `orfate-dev-9`（App Proxy 指向 `https://api-test.zhonghaohao.win/proxy`），经真实开发店 App Proxy 访问 `/apps/orfate/v1/ping` 返回 HTTP 200 与 `{"status":"ok"}`，公网直连未签名 `/proxy/v1/ping` 返回 403。 | 技术负责人将签名测试保留在回归中，顾客身份另按 V10b 验收。 | Antigravity · 2026-12-04 | [官方签名示例](https://shopify.dev/docs/apps/build/online-store/app-proxies/authenticate-app-proxies#calculate-a-digital-signature) · [本地测试](../tests/test_shopify_ingress.py#L30) |
| V10b · 新版客户账户经店铺代理的身份 | **开发店切至 AWS 测试服务后三态通过**。2026-12-04 将 `Orfate Dev`（`orfate-dev-9`）App Proxy 切至 AWS 测试入口 `https://api-test.zhonghaohao.win/proxy`，经变更集 `enable-identity-probe-v10b` 临时开启 `ShopifyIdentityProbe=true` 后，同一浏览器访问 `/apps/orfate/v1/identity-probe` 实测访客 `empty` → 顾客登录 `present` → 退出后 `empty`（均为 HTTP 200，仅记录参数状态）；随后经 `disable-identity-probe-v10b` 恢复 `ShopifyIdentityProbe=false`，确认探测路径恢复 HTTP 404、`ping` 保持 HTTP 200。 | 可按计划在测试环境启用店铺账号与业务功能开关；客户账户 UI 扩展使用会话令牌，另按对应阶段验收。 | Antigravity · 2026-12-04 | [店铺代理身份](https://shopify.dev/docs/apps/build/online-store/app-proxies/authenticate-app-proxies) · [账户扩展能力](https://shopify.dev/docs/apps/build/customer-accounts/capabilities#app-proxy) · [项目核验步骤](../infra/aws/README.md#d2-开发店身份核验v10) |
| V10c · 代理大小、时限、流式和标头 | **AWS 测试入口已完整验证 E6 上传、视频播放/拖动、付款轮询降级恢复及受控延迟/超时上限**。2 MiB 照片及 12 MiB 视频均提交成功；16 MiB 混合附件首试中断后同键重试返回 200（24.51 秒）。12 MiB 视频首开失败，重载后播完并可拖动（HTTP 206 及匹配 `Content-Range`）。付款轮询 6 次耗尽后离线中断不重复下单，恢复网络手动点击即找回付款链接。2026-12-04 经临时测试探针配对实测：开发店 App Proxy 在 `0–55` 秒受控延迟均返回 HTTP 200，在 `65` 秒返回 HTTP 504（`Request timed out`，而直连公网 ALB 对照 `65` 秒仍返回 200），实证代理超时上限位于 55–65 秒（约 60 秒，与公网 ALB 对 ECS 目标默认 60 秒空闲超时一致）；临时探针已全量拆除并确认恢复 404。详情见[实测记录](#上传与响应延迟)。 | 同步代理请求保持显著低于 60 秒；慢操作保留异步轮询、手动查询与幂等重试（大附件及视频间歇性首试中断以重试兜底）。 | Antigravity · 2026-12-04 | [请求转发](https://shopify.dev/docs/apps/build/online-store/app-proxies/authenticate-app-proxies) · [代理标头限制](https://shopify.dev/docs/apps/build/online-store/app-proxies#disallowed-headers) · [卷 4 §10.2][text-stream] |
| V11a · 自定义应用创建、分发、授权 | **手册已校订，店铺待核实**。新应用通过 Dev Dashboard 创建。2026-11-20 起，自定义应用新装到组织外店铺时需 IP 允许名单。客户端凭证模式要求应用与店铺同一组织。 | 项目负责人于 2026-11-24 确认校订卷 4 §6.1。Shopify 技术负责人仍需核对开发店与正式店组织归属、实际分发与认证方式、`write_app_proxy`、业务 scopes 和受保护客户数据字段的授权。 | Codex · 2026-11-24 | [卷 4 §6.1][shopify-app] · [旧式应用变更](https://shopify.dev/changelog/posts/legacy-custom-apps-can-t-be-created-after-january-1-2026) · [分发与 IP 规则](https://shopify.dev/docs/apps/launch/distribution/select-distribution-method) · [同组织认证](https://shopify.dev/docs/apps/build/authentication-authorization/client-credentials-grant) · [受保护数据](https://shopify.dev/docs/apps/launch/protected-customer-data) |
| V11b · Webhook 主题与合规事件 | **后端已接入并单测验证；开发/正式店分发登记待签署**。官方版本目录覆盖付款、发货等业务主题。2026-12-06（`00950a1`）已为 `customers/data_request`、`customers/redact`、`shop/redact` 三条合规 Webhook 补齐 HMAC 签名核验、无 PII GID 提取、`webhook_events` 幂等落库、`alerts` 去重运营告警，并在 `customers/redact` 自动撤销营销邮件同意且保留法定留存订单（单测 3/3 通过，已随 Release Run `47623060826` 部署至测试环境）。 | 技术和隐私负责人根据实际分发方式确认订阅清单，并验证真实请求履行与法定留存边界。 | Antigravity · 2026-12-06 | [版本主题目录](https://shopify.dev/docs/api/webhooks/2026-10) · [合规 Webhook](https://shopify.dev/docs/apps/build/compliance/privacy-law-compliance) · [项目主题](../app/shopify/topics.py) · [合规测试](../tests/test_shopify_compliance_webhooks.py) |

### 上传与响应延迟

2026-11-29 在开发店经 Shopify App Proxy 和本机临时 HTTPS 隧道复测。上传使用 E6 的 JSON 与 Base64 请求格式，后端按字节长度与 SHA-256 校验合成正文。

| 合成附件大小 | JSON 请求体 | 浏览器结果 |
| --- | ---: | --- |
| 1 KiB | 1,536 字节 | HTTP 200，校验通过 |
| 256 KiB | 349,696 字节 | HTTP 200，校验通过，耗时 5.063 秒 |
| 1 MiB | 1,398,272 字节 | HTTP 200，校验通过，耗时 31.086 秒 |
| 2 MiB 照片 | 2,796,372 字节 | 收到 2,214,660 字节后触发探测程序的 40 秒读取时限，浏览器第 49.705 秒收到 HTTP 408 |

2 MiB 样本中断后，页面结束上传测试。12 MiB 视频和 16 MiB 合计附件待测。Shopify 请求体上限待确定。服务端分别延迟 5、15、32 秒的三个 GET 请求均返回 HTTP 200，浏览器耗时分别为 6.092、15.918、32.667 秒。端到端超时上限和业务轮询降级待验。[本机复测记录](../intake/workspace/shopify-v10-live/limits-results.jsonl)

2026-11-29 使用本地签名请求直接调用 E6 售后接口，2 MiB JPEG、12 MiB 合成 MP4 和合计 16 MiB 的混合附件均可申请、存储及回读。合计超过 16 MiB 时返回 `aftersale_evidence_invalid`。测试使用临时 PostgreSQL 与 Redis，合成 MP4 用于校验文件结构和字节完整性。Shopify 代理传输及视频播放、拖动仍待开发店验证。[E6 上传边界测试](../tests/test_aftersales.py#L455)

同日改用 ngrok 固定 HTTPS 地址，经 Shopify 开发店前台复测合成请求。下列耗时来自开发店浏览器，实际接收字节数来自本地探针。Edge 为本次测试使用自定义 User-Agent，以免 ngrok 免费版访问提示遮挡探针页面。[ngrok 访问提示](https://ngrok.com/docs/pricing-limits/free-plan-limits#removing-the-interstitial-page) · [本机接收记录](../intake/workspace/shopify-v10-live/limits-ngrok-17944.jsonl)

| 样本 | 请求体字节数 | 实收字节数 | 浏览器结果 |
|---|---:|---:|---|
| 1 KiB 小请求 | 1,536 | 1,536 | HTTP 200，1.306 秒，校验匹配 |
| 256 KiB 照片 | 349,696 | 349,696 | HTTP 200，29.187 秒，校验匹配 |
| 1 MiB 照片 | 1,398,272 | 293,800 | HTTP 500，29.155 秒，连接在探针 60 秒读限时前断开 |

延迟 5、15、32 秒的 GET 样本均返回 HTTP 200，浏览器耗时分别为 6.319、15.739、32.807 秒。本轮在 1 MiB 样本中断后停止。页面结果回报未写入探针日志，浏览器状态以截图为准。使用截图中的同一组数据在本地重放回报请求，返回 HTTP 200。

同日使用同一 ngrok 入口、签名探针及合成正文执行直连对照。对照请求在本机生成测试签名，沿直连路径发送。1 KiB、256 KiB 和 1 MiB 请求均完整到达，耗时分别为 3.641、10.750、49.328 秒。2 MiB 照片对应的 2,796,372 字节 JSON 只收到 1,834,475 字节，探针触发 120 秒的读取时限，客户端在 121.219 秒收到 HTTP 408。12 MiB 视频和 16 MiB 合计附件未运行。[直连结果](../intake/workspace/shopify-v10-live/direct-ngrok-41760.jsonl)

在这两次实测中，同一个 1 MiB 样本经 Shopify 代理断开，经 ngrok 直连成功。直连本身也受这次测试链路的传输速度影响，未能在探针时限内完成 2 MiB 样本。Shopify 的可用上传上限待核实。下一轮用上传稳定的测试入口完成 2、12、16 MiB 配对测量，并以实际视频验证播放和拖动。

2026-12-04 启动 AWS 稳定入口复测。经测试域名及 TLS 访问后台首页返回 200、未登录会话返回 401、录入健康检查返回 200，公网直连未签名的代理请求返回 403。开发店无预览会话时跳转至商店密码页；从 Shopify 后台打开未发布的 `Orfate v2.7.5` 预览后，Chrome 经 App Proxy 的 `/apps/orfate/v1/ping` 返回 `{"status":"ok"}`，顾客会话接口返回 `login_required`。本地使用一次性 PostgreSQL 和 Redis，售后集成测试 9 项通过，包含 2 MiB 照片、12 MiB 视频及合计 16 MiB 样本。定向 Playwright 5 项通过，覆盖售后失败重试和结账付款轮询恢复。这轮未向 AWS 测试环境写入售后数据。开发店的实际上传、视频播放与拖动、代理延迟和超时仍待测。

同日，测试顾客在 Chrome 完成 Shopify 登录。Shopify 托管订单页可打开，开发店经 App Proxy 的 `/apps/orfate/v1/me` 成功识别顾客会话。AWS 测试环境的 `/apps/orfate/v1/orders` 返回空列表，该账号暂无可用于实际售后上传的订单。

随后在 AWS 测试 RDS 为该测试顾客准备了一笔合成已送达订单和三件测试商品。造数脚本先在一次性 PostgreSQL 上执行两次，确认重复运行后仍只有同一笔订单、三件商品。通过开发店 App Proxy 回读订单，三件均可申请售后。合成样本已在本地生成并校验，包括两张各 2 MiB 的 JPEG 和一段可解码并可定位到第 14 秒的 12 MiB MP4。开发店 `Orfate v2.7.5` 草稿订单页未渲染售后入口，`/pages/aftersales` 返回 404，Shopify 后台页面列表也没有售后页。实际经代理的上传、播放及超时测量待配置开发店页面后进行。临时私网 CloudShell 已移除。

开发店随后新增默认模板的 `Aftersales` 页面。默认模板和专用模板复用同一售后表单，售后开关仅在未发布的 `Orfate v2.7.5` 草稿主题开启。Chrome 从合成订单详情确认三条 `Request service` 入口，并打开首件商品的售后表单。Theme Check 为 0 错误、0 警告，售后和订单定向 Playwright 4 项通过。Chrome 的 ChatGPT 扩展尚未启用文件网址访问，自动文件选择未成功，本轮未提交售后申请，实际上传、播放和超时仍待测。

同日使用 Chrome 原生文件选择器，经开发店 App Proxy 向 AWS 测试环境提交三组 E6 合成附件。2 MiB JPEG 和 12 MiB MP4 均提交成功，详情分别显示照片和视频。16 MiB 混合附件首次提示连接中断，订单接口当时确认该商品未生成售后记录。保留原表单、文件和幂等键重试，Chrome 网络面板记录 HTTP 200、24.51 秒，详情显示两张照片和一段视频。重新读取订单，三件商品各关联一条不同的售后记录。

12 MiB 视频首次打开时 Chrome 提示无法播放。同一文件在本地 Chrome 可播放、定位至约 16 秒。远端附件重载后播放到 `0:20 / 0:20`，从片尾拖回约 7 秒成功。Chrome 记录多笔 HTTP 206，其中一笔 `Range: bytes=1998848-` 对应 `Content-Range: bytes 1998848-12582911/12582912`。此次观测记录上传和媒体读取的实际行为。

同日继续在开发店 `Orfate v2.7.5` 草稿主题与 AWS 测试环境完成**付款轮询中断、手动检查与恢复**验收。先核对 `/apps/orfate/v1/ping` 返回 200 及已登录测试顾客会话 `/apps/orfate/v1/me` 返回 200；复用临时私网 CloudShell `orfate-test-v10c-poll` 为 `customer_id=1` 写入一笔完全隔离的合成待付款报价/订单（`order_id=3`、`OF-AA10C0021EECFD4CB3448DA2D93B60BD`、`quote_id=66aa35b4-4777-4662-96f9-df2df92db16c`，零库存预留、`not_before=+24h` 避免 Worker 派单）。Chrome 在 `/pages/checkout?preview_theme_id=160807059646` 自动轮询 `GET /apps/orfate/v1/checkout/payment?quote_id=...` 6 次（`preparing`）后停止并呈现 `Check payment status` 按钮；DevTools 切换离线后点击 `Check payment status`，控制台记录 `GET /apps/orfate/v1/checkout/payment?quote_id=... net::ERR_INTERNET_DISCONNECTED`，按钮保持可用且未重复发起 `POST /checkout`；将 AWS 测试库该合成订单切为 `ready` 并写入加密测试发票链接后（经真实代理 API 复核返回 HTTP 200、`payment_state: "ready"`、`payment_host: "orfate-dev-bpug5ck1.myshopify.com"`），取消离线再次点击 `Check payment status`，页面恢复显示 `Your payment link is ready. Continue to Shopify payment`。验毕已删除合成报价、软删除合成订单（确认活跃订单仅保留 `id=1` 与 `id=2`）并移除临时私网 CloudShell `orfate-test-v10c-poll`。

同日经用户批准采用零应用代码改动方案，在 AWS 测试环境临时部署仅校验 Shopify App Proxy HMAC 签名的 Python 3.12 Lambda 探针（`orfate-tmp-v10c-latency`，独立挂载至公网 ALB 优先级 5 监听规则 `/proxy/v1/latency-probe`，实查公网 ALB `idle_timeout` 为 60 秒），完成**受控延迟与代理超时上限**配对实测：

| 受控延迟 | 直连公网 ALB 对照（已签名） | 经开发店 Shopify App Proxy 实测 |
|---:|---|---|
| 0 秒 | HTTP 200（2.242 秒；未签名直连为 HTTP 403） | HTTP 200（4.27 秒） |
| 5 秒 | HTTP 200（5.057 秒） | HTTP 200（5.69 秒） |
| 15 秒 | — | HTTP 200（15.91 秒） |
| 30 秒 | HTTP 200（30.028 秒） | HTTP 200（约 31–32 秒） |
| 45 秒 | — | HTTP 200（约 46–52 秒） |
| 55 秒 | HTTP 200（55.065 秒） | HTTP 200（约 56–62 秒） |
| 65 秒 | HTTP 200（65.037 秒） | HTTP 504（约 60–65 秒，`text/plain`，`Request timed out`） |

配对结果实证：Shopify App Proxy 端到端响应超时上限位于 **55–65 秒区间（约 60 秒）**，与 AWS 公网 ALB 对 ECS HTTP 目标默认 60 秒空闲超时一致；有效安全范围要求同步代理接口控制在远低于 60 秒内完成，慢操作沿用异步轮询与幂等重试。测毕已立即全量删除临时 ALB 监听规则、Lambda 目标组、Lambda 函数、日志组及 IAM 角色（`fn_gone` / `role_gone` / `tg_gone` / `rule_deleted` 均为 `true`），实测直连 `api-test` 与开发店 App Proxy 访问 `/latency-probe?delay=0` 均恢复 HTTP 404，`/apps/orfate/v1/ping` 保持 HTTP 200。V10a/V10b/V10c 全部验收闭环。

## 法务、网络和灾备

2026-12-03 AWS 测试部署预检。已在目标 AWS 账户的 `us-east-1` 确认无活动 CloudFormation 栈。历史 `orfate-test-network` 为 `DELETE_COMPLETE`，原 `VpcCidr` 为 `10.70.0.0/22`，与同区域唯一的默认 VPC `172.31.0.0/16` 不重叠。ACM 证书列表为空，底座模板需要公网和内网 ALB 证书。部署前须确认可管理 DNS 的测试域名、内网证书与 D20 专用网段。未新建 AWS 资源。四套 CloudFormation 模板通过 `us-east-1` 的 `cfn-lint`，发布专项 4 项通过。

2026-12-03 在 `us-east-1` 签发 ACM 公有不可导出证书 `4c599d61-7114-4e87-b48b-b5862356deac`，覆盖 `api-test.zhonghaohao.win`、`admin-test.zhonghaohao.win`、`intake-test.zhonghaohao.win`。Cloudflare 的三条验证 CNAME 均已公开解析，目标与 ACM 一致，三个域名的验证状态均为成功。下一次部署先核对 D20 专用网段，再配置测试网络和内外 ALB。公网接口的流量记录待 ALB 就绪后设置，管理与录入的流量解析通过专用网络配置。

2026-12-03 AWS `us-east-1` 新建 `orfate-test-network`，CloudFormation 状态为 `CREATE_COMPLETE`。网段 `10.70.0.0/22`，VPC `vpc-00f00df7d970b0f99`。输出已核对，包含两个公有子网、两个私有子网、数据库操作员安全组和 NAT 公网地址。测试网络包含单个 NAT 网关和一个公网 IPv4，已开始计用量。后续按已选 Tailscale 方案接入测试子网路由，确认内网流量来源，再部署底座。

2026-12-03 Tailscale Windows 测试设备已上线，本机客户端报告 `Running` 和在线。测试专用路由器模板已准备，计划部署到测试 VPC 的私有子网。五套 CloudFormation 模板在四个美国区域的静态检查、路由器启动脚本语法检查及发布专项 4 项通过。EC2 实例和实例角色尚未创建，tailnet 访问策略、子网路由批准和实际内网 HTTPS 核验待完成。

2026-12-04，AWS `us-east-1` 的 `orfate-test-tailscale` 栈达到 `CREATE_COMPLETE`。路由器 EC2 `i-06640ac3254930828` 在测试 VPC 的私有子网 A 运行，3/3 状态检查通过，无公网 IPv4，Systems Manager 列表显示 `Online`。CloudFormation 输出 `RouterPrivateIp=10.70.2.51`，按默认源地址转换方案，底座内网入口计划使用 `10.70.2.51/32`。路由器加入 tailnet、访问策略与两条私有路由的批准、内网 HTTPS 核验待完成。

2026-12-04，`orfate-test-router` 已加入 tailnet，Windows 的 Tailscale ping 经 DERP 得到响应。默认全通 Grant 已改为仅批准的测试账号可访问两条测试私有子网的 TCP 443。策略测试确认两个代表性 HTTPS 目标允许，SSH、PostgreSQL 和公有子网样例拒绝。策略保存成功后批准 `10.70.2.0/24` 和 `10.70.3.0/24`，Windows 在 Tailscale 接口收到两条路由。本轮验证到策略和客户端路由下发，内网 ALB 的实际 HTTPS 待底座部署后验证。

2026-12-04 AWS 测试底座预检。确认 `us-east-1` 的目标账号尚无客户管理 KMS 密钥或 Secrets Manager 项。现有 ACM 证书可覆盖外部 API 和内部两个主机名，`PrivateAdminCidr` 计划填路由器私有 IPv4 `10.70.2.51/32`。RDS 向导的 PostgreSQL 16.16 与单可用区 `db.t4g.micro` 可用，计划用 20 GiB gp3；Redis OSS 7.1 计划用单节点 `cache.t4g.micro`。按标准公开价格估算，底座较现有网络与路由器新增约 USD 68 每 730 小时，按两个 ALB、两个公网 IPv4、数据库、缓存、存储密钥和两份密钥项估算。抵扣金、流量与请求用量、快照增长和未来 ECS 应用费用另计。等待确认后创建底座所需密钥与 Redis AUTH，再部署；本轮无新增 AWS 资源。

2026-12-04，密钥准备栈 `orfate-test-foundation-prerequisites` 已达 `CREATE_COMPLETE`，KMS 存储密钥和 AWS 生成的 Redis AUTH 密钥已就绪。首个底座栈 `orfate-test-foundation` 的 SNS 发布策略因同一声明引用两个主题被拒，栈已回滚。已拆成每个主题一个策略，保留 CloudWatch 同账号告警条件。修复版通过四个美国区域的模板检查和 5 项 AWS 发布专项测试。

第二次尝试 `orfate-test-foundation-v2` 的两个 SNS 策略通过资源配置检查，RDS 拒绝了免费计划下的 14 天自动备份保留期。后续测试栈使用 1 天保留，保留其他环境的模板默认值。已改为仅在资源初建失败回滚时清理新建的媒体桶和镜像库，正常删除栈或资源替换时保留已有资源。

前两次测试底座栈均已到达 `ROLLBACK_COMPLETE`。第二次尝试创建的 Redis 已随回滚删除。旧模板每次均保留 1 个 S3 媒体桶和 1 个 ECR 镜像库，已核对两桶的当前对象和两个仓库的活跃镜像列表均为空。所保留资源待统一安排退役。

2026-12-04，使用 `266231b` 的模板创建 `orfate-test-foundation-v3`，栈、RDS PostgreSQL、ElastiCache Redis 及内外 ALB 均达到 `CREATE_COMPLETE`。RDS 控制台确认自动备份已启用，保留 1 天。已核对栈输出中的数据库、缓存、媒体桶、ECR、ECS 集群及内外 ALB。从 Windows 将三个测试域名直接连接到对应 ALB，证书验证均通过，公网 API 和通过 Tailscale 的后台、录入入口均返回预期的固定 HTTP 404。测试绕过业务 DNS 解析；未变更 Cloudflare 流量记录，未启动 ECS 应用或切换 Shopify。

2026-12-04，以 `a8c967d` 在本机构建 Linux amd64 应用和备份镜像。应用镜像的 Alembic 当前版本为 `0029`，备份镜像的 `pg_dump` 为 16.16。在无主机端口映射的临时 PostgreSQL 16 容器中，以独立的库所有者运行两份角色初始化脚本，以 `role_migrate` 执行迁移和备份授权。核实 8 个登录角色均无提权属性，备份角色能读 `settings`，备份报告角色不能删除该表的数据。临时数据库和容器网络已清理。测试 RDS 初始化及推送 ECR 待实施。

2026-12-04，测试 RDS 已初始化。临时 CloudShell 使用测试 VPC 私有子网和既有数据库操作员安全组，通过 TLS 1.3 和 `sslmode=verify-full` 连入空库 `orfate`。核对来自 `a8c967d` 应用镜像的迁移包哈希后，在单个事务中初始化角色、以 `role_migrate` 执行迁移并设置备份权限。独立复核 Alembic 为 `0029`、版本表归属 `role_migrate`，8 个登录角色均无提权属性，备份读取与报告写入权限符合预期，库所有者的临时 `SET ROLE` 权限已撤销。预演验证已有库会拦截重复初始化。AWS 管理的主密码仅在临时子进程使用，未写入台账。已删除加密暂存对象的确切版本和本轮 CloudShell 私网环境。应用角色登录凭据、ECR 镜像与 ECS 服务待配置。

2026-12-04，已将 `a8c967d` 构建的 Linux amd64 应用和备份镜像上传至 `orfate-test-foundation-v3` 输出的 KMS 加密、标签不可变的测试 ECR。应用标签 `manual-a8c967d0c830949e06acc110d236c7350cd36df4`，摘要 `sha256:0b1f324c611d54d1230305785c9ced03fe9ccbffeac8982e8a5f99c33b1ab106`。备份标签 `backup-manual-a8c967d0c830949e06acc110d236c7350cd36df4`，摘要 `sha256:9452c24dca1f5dbcefa13e508dd658c43025b43b20b6e9b3d1db010f4ffdee70`。已比对远端 amd64 镜像配置摘要与本地构建结果。手动上传使用独立标签，GitHub CI 的标签未占用。已清除 CloudShell 上传包和临时 ECR 登录配置。ECS 任务凭据和服务待配置。

2026-12-04，ECS 凭据预检确认测试命名空间只有 Redis AUTH，KMS 中现有测试别名为存储密钥，ECS 应用服务栈尚未部署。服务模板需要顾客前台、后台、录入、Worker、Beat 和迁移六份独立凭据，以及用于应用数据的 KMS 主密钥。首次部署计划保持服务期望任务数为 0，启用前再核对开发店凭据和服务配置。服务模板通过 us-east-1 的 cfn-lint，AWS 发布专项 5 项通过。本次预检未创建任何云资源或修改凭据。

2026-12-04，测试应用密钥栈 `orfate-test-application-key` 达到 `CREATE_COMPLETE`，应用主密钥别名为 `alias/orfate-test-application`，轮换已启用，与存储密钥独立。已核对四种应用数据密钥的加密上下文和 256 位密钥解包。使用既有测试存储 KMS 密钥加密 `orfate/test/ecs/` 下的 admin、storefront、intake、worker、beat、migration 六份 Secrets Manager 项。五个应用与迁移数据库角色分别通过了 RDS TLS 登录验证，确认连接库迁移版本为 `0029`。Celery `rediss` URL 已用应用镜像核对会校验 Redis 证书及主机名。凭据仅在 AWS 内生成和保存，临时私网 CloudShell 已移除。Storefront 和 Worker 的开发店 Shopify 凭据待补，未启动 ECS 容器或更改 Shopify 配置。

2026-12-04，使用 `60e6a3f` 的 ECS 模板在 `us-east-1` 为 `orfate-test-services` 准备创建变更集 `create-staging-zero-tasks-60e6a3f`。模板通过 cfn-lint、SHA-256 比对及 CloudFormation 验证。变更集状态 `CREATE_COMPLETE / AVAILABLE`，共 32 项新增，包括 9 个 IAM 角色、6 个任务定义、5 个 ECS 服务、6 个日志组及内外 ALB 的 3 个目标组和 3 条监听规则。五个服务均采用私有子网并关闭公网 IP，`ActivateServices=false` 对应期望任务数为 0；公网监听规则仅匹配店铺代理和 Shopify webhook 路径，后台及录入规则挂在私网 ALB。已核对测试镜像摘要与六份测试密钥的元数据。变更集待审批执行，ECS 服务与路由尚未创建。

2026-12-04，经批准执行 `create-staging-zero-tasks-60e6a3f`，`orfate-test-services` 及其 32 个资源均达到 `CREATE_COMPLETE`。六个 Fargate 任务定义均引用已验证的应用镜像摘要，执行角色的 Secrets Manager 读取权限分别限定为对应测试密钥，实际注入字段引用相同密钥。五个服务位于两条测试私有子网且不分配公网 IP，期望、运行及等待任务数均为 0。已核对三条监听规则与各自空目标组。Windows 以测试域名直连外部 ALB，`/proxy/v1/ping` 返回预期的 503，公网根路径仍为 404；经 Tailscale 直连内部 ALB，后台和录入入口均返回预期的 503。所有探测均通过 TLS 验证。本轮未修改 DNS、Shopify 或启动应用容器，Storefront 和 Worker 的开发店凭据待补。

2026-12-04，用户通过 AWS CloudShell 隐藏输入导入现有 Orfate Dev 应用凭据。客户端凭据兑换和只读 GraphQL 检查核对了开发商店 `orfate-dev-bpug5ck1.myshopify.com`、应用身份及代理与订单权限。已分开写入并回读核对测试 Storefront 的签名字段和 Worker 的客户端凭据，凭据值不进入台账。CloudFormation 启动变更集 `activate-staging-5-tasks` 为 `CREATE_COMPLETE / AVAILABLE`，只修改 5 个 ECS 服务的 `DesiredCount`，各从 0 到 1，无资源替换。每个 Linux/x86 Fargate 任务为 0.5 vCPU、1 GiB，全部常开时按 us-east-1 公布按需价估算新增计算费用约 USD 0.123/小时或 USD 90.10/730 小时，日志、流量和抵扣另计。变更集待批准执行，当前测试服务仍为零任务。

2026-12-04，经批准首次启动五个 ECS 任务。三个 ALB 目标一度健康，后台首页为 200、录入健康检查为 200，公网未签名代理请求为 403。后台会话接口的 500 已定位到 Psycopg 连接串前缀，后台测试凭据已修正为 `postgresql://`，待重启复测。Worker 同配置诊断确认 Redis TLS 与 Celery ping 正常，0.5 vCPU 下应用导入约 7.45 秒，超过 4 秒的容器健康检查总超时；仓库模板已调整为 20 秒，尚未在 AWS 应用。已取消不稳定的更新，整栈为 `UPDATE_ROLLBACK_COMPLETE`，五个服务的期望、运行、等待任务均为 0。详情和重试步骤见 [AWS 测试交接](AWS-staging-handoff.md)。

2026-12-04，使用 `92ad965` 的修复版 `infra/aws/services.json`（紧凑 JSON SHA-256 `5e2621b2bbcb46edc8788c03ac42f0b816b989d5cba1e7eccdec0b0fcda6751c`）在 `us-east-1` 为 `orfate-test-services` 创建并审阅变更集 `activate-staging-5-tasks-92ad965`（`ActivateServices=true`，其余参数与镜像摘要 `sha256:0b1f324c611d54d1230305785c9ced03fe9ccbffeac8982e8a5f99c33b1ab106` 均沿用前值）。变更集仅包含 5 个 ECS 服务的 `DesiredCount` 由 0 调为 1、`WorkerTask` 新修订（容器健康检查超时由 4 秒调整为 20 秒）及 `WorkerService` 任务定义更新，无服务或网络重建。沿用用户已批准的测试启动范围执行后，整栈于 `2026-12-04T07:06:17Z` 达到 `UPDATE_COMPLETE`。五个 ECS 服务（`storefront`、`admin`、`intake`、`worker`、`beat`，其中 `worker` 为修订 `:2`）均确认期望 1、运行 1、等待 0，全部任务及 `orfate` 容器状态均为 `RUNNING / HEALTHY`；三个 ALB 目标组（Storefront、Admin、Intake）均确认 1 个端口 8000 目标为 `healthy`。从 Windows 经 Tailscale 使用 `curl --connect-to` 并开启完整 TLS 校验复测：私网 `admin-test.zhonghaohao.win/` 返回 HTTP 200（含构建前端资产引用的 HTML），未登录的 `/admin/v1/auth/session` 返回 HTTP 401（`login_required`，证实 AWS Secrets Manager `ORFATE_ADMIN_DATABASE_URL` 前缀修正已生效），私网 `intake-test.zhonghaohao.win/healthz` 返回 HTTP 200（`{"status":"ok"}`）；公网直连 `api-test.zhonghaohao.win/` 返回 HTTP 404，未签名 `/proxy/v1/ping` 返回 HTTP 403（`app_proxy_signature_invalid`）。本轮未改动 Shopify App Proxy、Cloudflare/DNS 记录或生产环境；当前 5 个 0.5 vCPU / 1 GiB 测试任务持续运行（计算费用估算约 USD 0.123/小时）。详情见 [F3 AWS 启动核验](F3-acceptance.md#aws-测试环境启动核验) 与 [AWS 测试交接](AWS-staging-handoff.md)。

2026-12-04，经用户确认范围后完成测试域名解析（私网与公网分离）及首个测试超管初始化与浏览器 MFA 实测。AWS `us-east-1` 在测试 VPC `vpc-00f00df7d970b0f99` 关联两个独立 Route 53 私有托管区——`admin-test.zhonghaohao.win`（`Z0807961YVVHPG8LVZ1I`）与 `intake-test.zhonghaohao.win`（`Z090451429S09WK77AF1U`），均以 ALIAS A 记录指向内网 ALB 并达到 `INSYNC`（避免遮蔽公网子域）。`orfate-test-router` 追加通告 VPC 解析器 `10.70.0.2/32`；Tailscale 已批准 `10.70.0.2/32`、为已批准测试账号新增仅限 `10.70.0.2` UDP/TCP 53 的最小权限 Grant，并配置上述两个域名的 Split DNS 指向 `10.70.0.2`。Cloudflare 仅为公网 `api-test.zhonghaohao.win` 新增 DNS only（灰云）CNAME 指向公网 ALB。Windows 本机不使用 `--connect-to`、启用完整 TLS 校验直连复测通过：`admin-test.zhonghaohao.win` 与 `intake-test.zhonghaohao.win` 均解析至内网 ALB（`10.70.3.184` / `10.70.2.30`），后台 `/` 返回 200、未登录 `/admin/v1/auth/session` 返回 401、录入 `/healthz` 返回 200；`api-test.zhonghaohao.win` 解析至公网 ALB（`3.222.10.172` / `35.174.132.15`），`/` 返回 404、未签名 `/proxy/v1/ping` 返回 403；经 `1.1.1.1` 查询确认公网 DNS 不存在 `admin-test` 与 `intake-test` 的 A/AAAA 记录。随后经临时私网 CloudShell（`orfate-test-bootstrap`，`PrivateSubnetA` + `DbOperatorSecurityGroupId`，TLS `verify-full`）确认 `staff` 表为空后，由用户在终端隐藏输入设置初始密码，创建首个测试超管 `owner-test`（`id=1`、`super_admin`、`webauthn`、`active`），核验元数据后已清除临时文件并删除 `orfate-test-bootstrap` 环境。用户已通过真实 Chrome 经 Tailscale 打开 `https://admin-test.zhonghaohao.win/` 完成 `owner-test` 登录及 WebAuthn Passkey 绑定。本轮未修改 Shopify App Proxy 或生产环境。

2026-12-04，在 Shopify Dev Dashboard 发布 `Orfate Dev` 新版本 `orfate-dev-9`（ID `1279199608833`），仅将 App Proxy 目标从旧 ngrok 切换为 AWS 测试公网入口 `https://api-test.zhonghaohao.win/proxy`（前缀 `apps`、子路径 `orfate`、既有权限与 Webhook API `2026-10` 均保持不变）。经开发店 `orfate-dev-bpug5ck1.myshopify.com` 实测 V10a `/apps/orfate/v1/ping` 返回 HTTP 200 与 `{"status":"ok"}`，此时 `/apps/orfate/v1/identity-probe` 返回预期 HTTP 404。随后经 CloudFormation 变更集 `enable-identity-probe-v10b`（仅更新 `StorefrontTask` 与 `StorefrontService`，`UPDATE_COMPLETE`）临时设 `ShopifyIdentityProbe=true`，同一浏览器完成 V10b 三态实测：访客 `empty` → 顾客登录 `present` → 退出（`/account/logout`）后 `empty`（均为 HTTP 200）。验证完成后立即经变更集 `disable-identity-probe-v10b` 恢复 `ShopifyIdentityProbe=false`（`UPDATE_COMPLETE`），确认 `/apps/orfate/v1/identity-probe` 恢复 HTTP 404 且 `/apps/orfate/v1/ping` 保持 HTTP 200。

2026-12-04，在 `infra/aws/services.json` 新增默认关闭（`false`）的可选参数 `StorefrontAccountsEnabled` 与 `StorefrontCommerceEnabled`（`ORFATE_LOCAL_READING_KEY` 通过 `StorefrontCommerce` 条件保护，未开启时不注入），通过四个美国区 `cfn-lint`、`ruff` 与 7 项 AWS 发布专项测试。在 AWS Secrets Manager 内部分别为 `orfate/test/ecs/{storefront,worker,admin}` 写入同一 32 字节测试专用 `ORFATE_LOCAL_READING_KEY`（值不离开 AWS），经变更集 `enable-staging-storefront-commerce`（紧凑模板 SHA-256 `1a85e0a9da6807492b23883f6f81948bf33461b8fc5771137ee8d8638389a816`）在测试环境启用两项开关，整栈达到 `UPDATE_COMPLETE`，5 个 ECS 服务（`admin:2`、`beat:1`、`intake:1`、`storefront:4`、`worker:3`）均 1 运行、0 等待。开发店前台 `Orfate v2.7.5` 直连 AWS 测试环境实测通过：访客 `GET /apps/orfate/v1/me` 返回 401（`login_required`），`GET /apps/orfate/v1/places?q=New+York&country=US` 返回 200，虚构测算 `POST /apps/orfate/v1/readings` 返回 200（测算 ID `14ed1761-3389-4b69-b721-b4ebf584c6de`，结果 Water），刷新后凭访客码 `GET /apps/orfate/v1/readings/14ed1761-3389-4b69-b721-b4ebf584c6de` 返回 200 从 AWS 测试 RDS 完整恢复，全程无 5xx 或主题脚本错误。公网未签名 `POST https://api-test.zhonghaohao.win/webhooks/shopify` 返回预期 401；已在开发店通过 Admin API `2026-10` 登记 4 条指向 `https://api-test.zhonghaohao.win/webhooks/shopify` 的 Webhook 订阅：`ORDERS_PAID`（`1918173577406`）、`FULFILLMENTS_UPDATE`（`1918173610174`）、`PRODUCTS_UPDATE`（`1918173642942`）、`INVENTORY_LEVELS_UPDATE`（`1918173675710`）。

2026-12-04，在 Dev Dashboard 发布 `orfate-dev-10`（ID `1279259213825`）补齐 `read_customers`、`read_discounts`、`read_publications`、`write_publications` 并在开发店完成权限授权更新；删除旧 ngrok `ORDERS_PAID` Webhook 订阅（`1916294267070`）并补齐 `CUSTOMERS_UPDATE`（`1918177607870`）与 `DISCOUNTS_UPDATE`（`1918177640638`），开发店现仅保留 6 条指向 `https://api-test.zhonghaohao.win/webhooks/shopify` 的订阅。通过客户端凭证令牌实测 `publications`、`products`、`customers`、`discountNodes` 组合 GraphQL 查询零 `ACCESS_DENIED`，取得 Online Store `ShopifyPublicationId` 为 `gid://shopify/Publication/219110736062`，并经变更集 `set-staging-publication-id` 写入 `orfate-test-services`（仅更新 Admin / Worker，整栈 `UPDATE_COMPLETE`）。

2026-12-04，在 AWS `us-east-1` 完成测试运维栈 `orfate-test-operations` 部署与真实 Shopify Webhook 实投核验。`infra/aws/operations.json` 通过四个美国区 `cfn-lint`（紧凑模板 SHA-256 `a47dfae52f1d3471d80325c9c84de7844fec7b125871d12843d219a15d3afc78`）；创建由测试存储 KMS 密钥加密的占位密钥项 `orfate/test/ecs/backup` 并核对 ECR 备份镜像摘要 `sha256:9452c24dca1f5dbcefa13e508dd658c43025b43b20b6e9b3d1db010f4ffdee70`。经变更集 `create-staging-operations-disabled` 创建 11 个资源（`BackupScheduleState=DISABLED`、`StorefrontProbeUrl=""`），整栈达到 `CREATE_COMPLETE`（输出 `BackupTask:1`，`DailyBackupSchedule` 状态 `DISABLED`；三条 CloudWatch 告警 `PublicErrorRate`、`BackupFailureAlarm`、`BackupMissingAlarm` 已就绪，其中 `BackupMissingAlarm` 随禁用态保持 `ActionsEnabled=false`）。随后在开发店后台对测试商品 `Orfate Test Piece`（`9178044825790`）添加并立即移除临时标签 `orfate-webhook-check`（确认商品恢复原状），实测两次真实 Shopify `products/update` Webhook 投递：`StorefrontLogs` 于 `09:03:11.448Z` 与 `09:03:36.132Z` 均记录 `POST -> 200 OK`，`WorkerLogs` 同步于 `09:03:11Z` 与 `09:03:36Z` 立即消费处理；`08:48Z` 以来 `StorefrontLogs` 与 `WorkerLogs` 均确认 0 `ERROR`。

2026-12-04，在 AWS 测试账号创建 GitHub OIDC 身份提供商（`token.actions.githubusercontent.com`，受众 `sts.amazonaws.com`）与最小权限发布角色 `orfate-test-release`（信任策略严格限定 `repo:CN521/Orfate:environment:test`，内联策略 `OrfateTestReleasePolicy` 仅授权测试 ECR 推图、只读 `orfate-test-foundation-v3`、部署 `orfate-test-services` 与 `orfate-test-operations`、运行测试迁移任务及 `PassRole` 给对应测试栈角色，不授予 Secrets Manager、KMS、S3 对象或 RDS 修改删除权限）。同时在私有仓库 `CN521/Orfate` 创建 GitHub `test` Environment 并写入、回读核验全部 6 项发布变量（`ORFATE_AWS_ACCOUNT_ID`、`ORFATE_AWS_REGION`、`ORFATE_AWS_RELEASE_ROLE_ARN`、`ORFATE_AWS_FOUNDATION_STACK`、`ORFATE_AWS_SERVICE_STACK`、`ORFATE_AWS_OPERATIONS_STACK`）。

2026-12-04，在开发店 `orfate-dev-bpug5ck1.myshopify.com`（`Orfate v2.7.5` 草稿主题）与 AWS `us-east-1` 测试环境完成首笔端到端真实交易闭环验收。先在开发店为 `Orfate Test Piece`（`9178044825790`）补 1 件可售库存（保留 2 件预留），并通过临时私网 CloudShell（`orfate-test-seed`，用毕已清理删除）将 AWS Worker 自动镜像创建的 `products.id=1` 设为已上架及 `product_code=ORFATE-DEV-TEST-PIECE`、`variants.id=1` 设为可售 1 件。访客在前台加购并填写虚构美国收件地址，`POST /apps/orfate/v1/checkout/quote` 返回 200（商品 USD 48.00 + 运费 USD 8.00 = 合计 USD 56.00），`POST /apps/orfate/v1/checkout` 返回 202 生成订单 `OF-69364DCF72E34E1A8D4B3E4F76B987BE`；AWS Worker 自动调通 Shopify 生成真实草稿发票链接。用户在 Shopify 测试支付网关完成 USD 56.00 模拟支付后，Shopify 自动投递真实 `orders/paid` Webhook 至 `https://api-test.zhonghaohao.win/webhooks/shopify` 并由 AWS Worker 消费：前台结账页显示 `Payment received.` 且隐藏付款链接，访客查单（`POST /apps/orfate/v1/orders/lookup`）返回 200 并显示 `Paid` 与 `USD 56.00`。AWS 测试 RDS 核验确认：订单已转为 `paid`（`shopify_order_id=gid://shopify/Order/8633988841662`、`paid_at=2026-12-04T10:12:59Z`、`has_payment_url=false`）、`variants.id=1` 可售库存由 1 扣减为 0，`webhook_events` 累计已处理 4 类共 9 条真实 Webhook（`orders/paid` 1 条、`customers/update` 2 条、`inventory_levels/update` 2 条、`products/update` 4 条，全部 `processed`）。SNS 邮箱订阅、异地备份目标配置、V10c 上传/延迟复测及生产环境部署留待后续确认。

2026-12-04，Codex 在 `45c320f` 复核 AWS 交接。7 个测试栈处于完成状态，五个 ECS 服务均为 1 运行、0 等待且任务健康，三组 ALB 目标均健康。Windows 经正式配置的测试 DNS 全量 TLS 验证。后台首页 200、未登录会话 401、录入健康检查 200，未签名的公网代理 403。AWS 在线服务、运维模板与仓库按键排序后的紧凑 JSON 摘要一致。两项业务开关在模板中默认关闭，在测试栈为开启，身份探针关闭，备份调度禁用。Ruff、四区 cfn-lint、7 项发布测试通过。

GitHub `test` 环境已核实六项发布变量，但 `deployment_branch_policy=null`、保护规则为空，`main` 尚未建立。AWS 信任策略准确限定本仓库的 `environment:test` 和 `sts.amazonaws.com` 受众。IAM 模拟允许以现有测试迁移任务定义执行 `ecs:RunTask`，仍待真实流水线验证。实际发布角色可对测试服务和运维栈的角色写入内联策略并传递角色，12 个目标栈角色均无权限边界，`ecs:RunTask` 未附 `ecs:cluster` 条件。首次试跑前先建立并保护 `main`、限制 `test` 环境来源分支，并收敛 IAM；此次未执行流水线或修改配置。[GitHub 部署环境规则](https://docs.github.com/en/actions/reference/workflows-and-actions/deployments-and-environments) · [ECS 权限参考](https://docs.aws.amazon.com/service-authorization/latest/reference/list_ecs.html)

已确认紧急和重要 SNS 主题当前各 0 个订阅，使用的 KMS 密钥策略尚未向 CloudWatch 授予告警发布所需的密钥权限。应同时配置限定测试主题的密钥授权和经确认的邮箱订阅，再对实际投递做验收。缩容决策待确认，测试后台、录入、App Proxy 和 Webhook 当前保持在线。[CloudWatch 加密 SNS 通知](https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/Notify_Users_Alarm_Changes.html)

2026-12-04，关闭上述复核指出的三项发布与告警前置风险：
1. **CloudWatch → 加密 SNS 的 KMS 授权**：在 `infra/aws/foundation-prerequisites.json` 为 `StorageKey` 补充 `AllowCloudWatchAlarmEncryption`（仅授予 `cloudwatch.amazonaws.com` 的 `kms:Decrypt` 与 `kms:GenerateDataKey*`，并限定 `aws:SourceAccount` 与 `aws:SourceArn` 为本账号本区告警）。经变更集 `allow-cloudwatch-kms-sns` 原地更新 `orfate-test-foundation-prerequisites`（`UPDATE_COMPLETE`，`2026-12-04T14:29:32Z`），回读 `StorageKey` 密钥策略确认生效，且 `RedisAuthSecret` 版本号保持不变；仅待确认告警接收邮箱并完成 SNS 订阅实测。
2. **`orfate-test-release` OIDC 角色最小权限收敛**：更新内联策略 `OrfateTestReleasePolicy`，彻底移除 `iam:PutRolePolicy`（改为仅只读检查目标栈角色），将 `ecs:RunTask` 严格限定为 `task-definition/orfate-test-services-migration:*` 且附加 `ArnEquals: {"ecs:cluster": ".../orfate-test-foundation-v3-Cluster-7N6JTFLG3SJp"}` 条件，并将 `iam:PassRole` 按 `ecs-tasks.amazonaws.com` 与 `scheduler.amazonaws.com` 拆分。经 `aws iam simulate-principal-policy` 实测 4 项正反模拟：`iam:PutRolePolicy` 返回 `implicitDeny`，带测试集群条件的迁移任务 `ecs:RunTask` 返回 `allowed`，缺少集群条件或针对非迁移任务（如 `admin`）均返回 `implicitDeny`。GitHub `main` 分支保护与 `test` 环境来源限制待建立 `main` 时配置。
3. **`services.json` 51,200 字节体积上限**：在 `infra/aws/release.py` 增加 `compact_template()`，发布部署前自动以紧凑 JSON 传给 `aws cloudformation deploy` 并校验不超过 51,200 字节（`services.json` 自动由 51,136 字节压至 28,969 字节，保留 22 KB+ 余量且不牺牲仓库源码可读性）。六套 CloudFormation 模板四区 `cfn-lint`、`ruff` 检查与 9 项 `tests/test_aws_release.py` 全部通过。

2026-12-04，完成首次端到端 GitHub Actions CI 与 AWS `test` 环境 OIDC 自动发布验收（仅限测试环境，未触及生产）：
1. **GitHub 仓库与 `test` 环境锁定**：创建远端 `main` 分支并切为默认分支（原 `feat/*` 分支保留），将 GitHub `test` 环境 `deployment_branch_policy` 锁定为仅允许 `main` 分支部署（`custom_branch_policies=true`，策略 ID `69513975`）。实测私有免费仓库调用 `branches/main/protection` 返回 HTTP 403（提示需升级 GitHub Pro/Team 或公开仓库后方可启用 `main` 分支保护与 `production` 人工审批人规则），已纳入正式上线前清单。
2. **首次 CI 实跑发现并修复两项问题**：① 全库 114 提交 `gitleaks` 历史扫描检出 2 处历史提交 `e878c3a` 中的误报（浏览器 `localStorage` 键名 `"orfate.guest-bag.v1"`，0 真实凭据泄露），添加精确指纹级 `.gitleaksignore`（`03fdbfa`）后 `gitleaks` 通过；② `ci.yml` 五进程冒烟中 `curl --retry-connrefused` 遇 Linux `docker-proxy` 启动期瞬态 TCP RST（exit 56）未重试，补充 `--retry-all-errors`（`ee5ad5f`）。
3. **首次 OIDC `test` 发布实跑发现并修复三项真实问题**：① CloudTrail 证实 GitHub OIDC 实际签发不可变 owner/repo 数字 ID 的 `sub` 声明 `repo:CN521@50309542/Orfate@1478791413:environment:test`（已通过 GitHub API 核验 `owner_id=50309542`、`repo_id=1478791413`），已将 `orfate-test-release` 信任策略精确锁定为该声明；② `aws cloudformation deploy` 未传 `--tags` 时会清空栈级标签（`Project=Orfate`、`Environment=test`）并向全部可打标资源传播，已在 `infra/aws/release.py` 新增 `stack_tags()` 自动透传原栈标签并补单测（`1311f7f`，10/10 通过）；③ `OrfateTestReleasePolicy` 仅补齐 CloudFormation 参数校验所需只读 `ec2:Describe{Vpcs,Subnets,SecurityGroups}`、仅限 `orfate-test-*` 的 `ecs:{TagResource,ListTagsForResource}`，以及仅限 `orfate-test-operations-BackupSchedulerRole-*` 的 `iam:PutRolePolicy`（`BackupTask` 修订变更时刷新内联引用；`iam simulate-principal-policy` 实测对发布角色自身及 `orfate-test-services-*` 仍保持 `implicitDeny`）。
4. **端到端绿灯证据（提交 `1311f7f1e91b6120cd64ea88766f40a663dc29d0`）**：
   - `Orfate CI` Run `47364610718`（`checks` `145150895979` + `image` `145153065672`）全绿，上传产物 `orfate-images-1311f7f1e91b6120cd64ea88766f40a663dc29d0`（179,228,589 字节）。
   - `Orfate AWS release` Run `47365726702`：`verified-ci`（`145154870819`，5s）与 `test`（`145154953080`，7m49s）全部成功：OIDC 换取测试角色成功，推送应用镜像 `sha256:fcb866e8de5dd6410882bf87b58952e9641a99fd8b75ff107a67eba0bd428273` 与备份镜像 `sha256:c1db328a72d32a1fc31bcc5a465099fb93e0213c2ed47a55b659f2579b5e57c3`，日志确认 `Database migration completed`、`Successfully created/updated stack - orfate-test-services`、`Five ECS services stable; all three HTTP target groups healthy` 及 `Successfully created/updated stack - orfate-test-operations`。
   - `production` 作业（`145160135559`）在第 1 步 `Verify this run received production approval` 即安全阻断（1s），后续 checkout、下载镜像、AWS OIDC 及 `release.py prod` 全部跳过，零生产接触。
   - 发布后 Windows 直连全 TLS 复测全通过：`admin-test` `/` 200、`/admin/v1/auth/session` 401、`intake-test` `/healthz` 200、`api-test` `/` 404、未签名 `/proxy/v1/ping` 403。

| 编号与事项 | 状态与结论 | 项目验收条件与负责角色 | 核实人及日期 | 出处 |
|---|---|---|---|---|
| V6 · 换手机号继承营销短信授权 | **待法务确认**。美国联邦规则对适用的营销触达有书面同意条件，涉及授权覆盖的电话号码。已有号码同意能否用于新号码，需正式评估卷 4 §4.7 的做法。 | 美国电信/隐私法务签署适用场景，账户负责人据此确认新号码授权、凭证留存、退订与重新授权策略。 | Codex · 2026-11-24 | [47 CFR §64.1200](https://www.ecfr.gov/current/title-47/chapter-I/subchapter-B/part-64/subpart-L/section-64.1200) · [卷 4 §4.7][identity] |
| V8a · 跨境访问、三地备份（D22） | **待法务及运维确认**。美国 DOJ Data Security Program 对涉及特定国家或人员访问特定数据的交易规定限制，适用性与数据分类、规模、接收方和访问方式有关。项目已选美国主部署，异地桶与第三份所在国家待确认。 | 法务与运维签署三地位置信息及实际访问清单，覆盖供应商、分包、远程访问、快照与密钥恢复，形成 D22 的书面决定。 | Codex · 2026-11-24 | [美国司法部数据安全规则](https://www.justice.gov/nsd/data-security) · [卷 4 §14.1][backup] |
| V8b · 美国税务记录年限 | **待财务及法务确认**。IRS 按记录和适用情形区分期限，例如常规三年、特定情形六年或七年。手册的约七年是待核实的配置值。 | 财务及税务顾问分别确定联邦、州和订单类型的期限及起算点，签署匿名化后需保留的字段、例外和销毁计划。 | Codex · 2026-11-24 | [IRS 记录保管期限](https://www.irs.gov/businesses/small-businesses-self-employed/how-long-should-i-keep-records) · [卷 4 §12.7][retention] |
| V9a · 托管组网锁、套餐及价格（D20） | **部分核实**。Tailscale 公开文档说明 Tailnet Lock 依赖可信节点签名，并列于 Personal 与 Enterprise。商用适用套餐、报价及对本账户的权限待采购核对。 | 网络安全与采购负责人核对实际套餐、ACL、设备批准、撤销和应急访问，以演练和书面报价为证。 | Codex · 2026-11-24 | [Tailnet Lock](https://tailscale.com/docs/features/tailnet-lock) · [定价](https://tailscale.com/pricing) · [卷 4 §2.2][vendors] |
| V9b · 云密钥导入和保管（D23） | **部分核实**。AWS KMS 支持用 `EXTERNAL` 来源导入密钥材料。KMS 对导入材料的轮换和失效有专门限制，离线分持及双人恢复属于项目流程验收。 | 安全负责人用隔离环境与合成密钥材料演练导入、恢复、轮换策略、材料过期及一人不能独立恢复。保留过程记录。 | Codex · 2026-11-24 | [创建无材料的密钥](https://docs.aws.amazon.com/kms/latest/developerguide/importing-keys-create-cmk.html) · [导入与有效期](https://docs.aws.amazon.com/kms/latest/developerguide/importing-keys-import-key-material.html) · [卷 4 §2.2][vendors] |

2026-12-05 经用户确认恢复测试联调。CloudFormation 变更集 `resume-staging-5-tasks-20261205052706` 将 `orfate-test-services` 的 `ActivateServices` 切回 `true`。预览仅包含五个 ECS 服务的 `DesiredCount` 从 0 到 1，均原地更新；执行后栈为 `UPDATE_COMPLETE`，镜像、其余参数和标签与执行前一致。五个任务及容器健康，三个 ALB 目标组各有一个健康目标。未运行发布工作流或迁移。[F3 恢复验收](F3-acceptance.md#aws-测试环境启动核验)

## 各卷其余核实项

| 编号与事项 | 状态与结论 | 项目验收条件与负责角色 | 核实人及日期 | 出处 |
|---|---|---|---|---|
| 补充 01 · Shopify API 支持期 | **已核实（公开规则）**。当前代码固定 Admin API `2026-10`，官方稳定版本至少支持 12 个月。按公布规则推算至少覆盖至 2027 年 10 月。 | 技术负责人把版本复查纳入发布流程，开发店核对 `X-Shopify-API-Version` 并在升级前跑回归。 | Codex · 2026-11-24 | [官方版本策略](https://shopify.dev/docs/api/usage/versioning) · [项目版本](../app/shopify/client.py#L9) |
| 补充 02 · 库存比较后设置 | **已核实（开发店 `2026-10` 实测通过）**。`2026-04` 起旧 `compareQuantity` 由 `changeFromQuantity` 替代，当前 `inventorySetQuantities` 请求带预期库存和 `@idempotent`。2026-12-06 在开发店 `orfate-dev-bpug5ck1.myshopify.com`（`Shop location` / `ORF-BR-WA-001-08`，原库存 `5`）实测：传入过期 `changeFromQuantity=104` 被 Shopify 拒绝（`CHANGE_FROM_QUANTITY_STALE`）；传入精确 `changeFromQuantity=5` 设为 `6` 成功；携带同一 `@idempotent` 键重放不重复叠加（返回 `CHANGE_FROM_QUANTITY_STALE`，库存保持 `6`，由 Worker `on_count_stale` 刷新镜像）；演练后已恢复为 `5`。 | 正式店上线前随库存同步回归复查。 | Antigravity · 2026-12-06 | [官方变更](https://shopify.dev/changelog/posts/making-changefromquantity-field-required) · [库存接口](https://shopify.dev/docs/api/admin-graphql/2026-10/mutations/inventorySetQuantities) · [本地测试](../tests/test_shopify_sync.py#L59) |
| 补充 03 · 店铺字体授权（卷 1 §2.1） | **已核实（本地包）**。两份锁定的 Fontsource `5.3.0` 包均提供 SIL OFL 1.1，已检查本地打包结果，同时包含自托管 WOFF2 和与依赖包逐字节一致的许可文本。 | 发版人员校对最终上传包中的字体及相应许可文件，并在升级版本时重核。 | Codex · 2026-11-24 | [Cormorant Garamond 许可](https://github.com/google/fonts/blob/main/ofl/cormorantgaramond/OFL.txt) · [DM Sans 许可](https://github.com/google/fonts/blob/main/ofl/dmsans/OFL.txt) · [打包步骤](../frontend/storefront/tools/package.mjs) |
| 补充 04 · Instagram 与 TikTok 内置浏览器登录（卷 3 §7） | **待实测**。公开的 Shopify 客户账户说明证实邮箱验证码流程，内置浏览器的真实回跳与持久登录行为需设备验证。 | 店铺 QA 在 iOS、Android 各测两款应用的发码、输入、回到店铺、退出及外部浏览器回退，记录应用版本和结果。 | Codex · 2026-11-24 | [Shopify 客户账户](https://help.shopify.com/en/manual/customers/customer-accounts) · [卷 3 §7][storefront-checks] |
| 补充 05 · 各州隐私链接、Cookie 与像素（卷 3 §7、D10） | **待法务确认**。加州主管机关说明适用场景下的退出链接与 GPC。Shopify 有退出页面及客户隐私设置。各州适用性及项目实际像素用途仍需判定。 | 隐私法务逐州确认适用范围、链接与文案。店铺 QA 对同意前后、退出、GPC 和实际像素状态留验收记录。 | Codex · 2026-11-24 | [加州隐私保护局 FAQ](https://www.cppa.ca.gov/faq.html) · [Shopify 隐私设置](https://help.shopify.com/en/manual/privacy-and-security/privacy/customer-privacy-settings/privacy-settings) |
| 补充 06 · 美国各州数据泄露通知（卷 6 §10） | **待法务确认**。FTC 指南要求评估联邦和州规则及实际事件情况。时限、适用对象和监管通知渠道需按业务覆盖范围登记。 | 法务与值班负责人共同签署通知矩阵，在事故演练中验证判断节点、时限和通知责任。 | Codex · 2026-11-24 | [FTC 数据泄露响应指南](https://www.ftc.gov/business-guidance/resources/data-breach-response-guide-business) · [卷 6 §10][incident] |
| 补充 07 · Klaviyo 退订入口 | **部分核实，待入口方案**。Klaviyo 将系统 webhook 管理能力列给 Advanced KDP 客户和 Klaviyo 应用合作伙伴。本地已有 `/webhooks/klaviyo`，当前 AWS 公网模板和 F1 白名单只接受 Shopify 的 webhook 路径及店铺代理路径。两处仍需按既定公网边界决定接入方式。 | 通知、云安全与项目负责人核定账户功能、退订方案和入口边界，再以真实发送与退订回写闭环验收。 | Codex · 2026-11-24 | [Klaviyo 系统 webhook](https://developers.klaviyo.com/en/docs/working_with_system_webhooks) · [本地回调](../app/storefront/email_preferences.py#L74) · [公网路由](../infra/aws/services.json#L322) · [F1 审核条件](../tools/preflight/README.md) |
| 补充 08 · 云、监控、地点、客服和事务通知的功能、价格、数据条款 | **待选型或合同确认**。AWS 已作为主云方向。异地对象锁、监控与告警、地图和时区、客服、打包台以及事务邮件短信的实际产品方案、区域、报价及条款还需由责任方留档。 | 运维、采购与隐私负责人按卷 4 §2.2 核对 D20、D21、D23、D24、D30 和 D31 的选定产品。记录功能演示、费用单位与上限、数据范围与保存地点、分包商和删除/退出条款。D22 的国家核对另见 V8a。 | Codex · 2026-11-24 | [卷 4 选型表][vendors] · [AWS VPC 定价](https://aws.amazon.com/vpc/pricing/) · [AWS 服务条款](https://aws.amazon.com/service-terms/) · [时区 API 能力](https://developers.google.com/maps/documentation/timezone/requests-timezone) |

[vol0]: <../../Orfate系统建设技术交接包V1.0.2/A.Orfate 系统技术手册/Orfate_系统技术手册_卷0_总纲_v1.0.7.html#s10-3>
[vol4]: <../../Orfate系统建设技术交接包V1.0.2/A.Orfate 系统技术手册/Orfate_系统技术手册_卷4_Orfate服务器_v1.0.5.html#s16-2>
[phase-f]: <../../Orfate系统建设技术交接包V1.0.2/C.Orfate 系统AI实施指令/Orfate_系统实施指令_阶段F_v1.0.3.md#3-任务>
[support]: <../../Orfate系统建设技术交接包V1.0.2/A.Orfate 系统技术手册/Orfate_系统技术手册_卷4_Orfate服务器_v1.0.5.html#s11-3>
[shipping]: <../../Orfate系统建设技术交接包V1.0.2/A.Orfate 系统技术手册/Orfate_系统技术手册_卷4_Orfate服务器_v1.0.5.html#s8-3>
[identity]: <../../Orfate系统建设技术交接包V1.0.2/A.Orfate 系统技术手册/Orfate_系统技术手册_卷4_Orfate服务器_v1.0.5.html#s4-7>
[text-stream]: <../../Orfate系统建设技术交接包V1.0.2/A.Orfate 系统技术手册/Orfate_系统技术手册_卷4_Orfate服务器_v1.0.5.html#s10-2>
[shopify-app]: <../../Orfate系统建设技术交接包V1.0.2/A.Orfate 系统技术手册/Orfate_系统技术手册_卷4_Orfate服务器_v1.0.5.html#s6-1>
[backup]: <../../Orfate系统建设技术交接包V1.0.2/A.Orfate 系统技术手册/Orfate_系统技术手册_卷4_Orfate服务器_v1.0.5.html#s14-1>
[retention]: <../../Orfate系统建设技术交接包V1.0.2/A.Orfate 系统技术手册/Orfate_系统技术手册_卷4_Orfate服务器_v1.0.5.html#s12-7>
[vendors]: <../../Orfate系统建设技术交接包V1.0.2/A.Orfate 系统技术手册/Orfate_系统技术手册_卷4_Orfate服务器_v1.0.5.html#s2-2>
[storefront-checks]: <../../Orfate系统建设技术交接包V1.0.2/A.Orfate 系统技术手册/Orfate_系统技术手册_卷3_OrfateShop_v1.0.3.html#s7>
[incident]: <../../Orfate系统建设技术交接包V1.0.2/A.Orfate 系统技术手册/Orfate_系统技术手册_卷6_实施与运维_v1.0.3.html#s10>

[decision-list]: <../../Orfate系统建设技术交接包V1.0.2/H.决策工作文件/Orfate_待决项清单_v1.0.1.html#g6>
