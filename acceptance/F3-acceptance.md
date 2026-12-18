# F3 本地验收台账

依据 [卷 6 §5 验收总表][vol6]、[卷 6 §1.1 首期范围][scope]和[阶段 F §3][phase-f]。核验人和日期见各行。结论仅适用于列明的运行环境和样本。待实测项保留给对应岗位签署，一项首期必验条件未通过即不可上线。外部先决条件见 [F2 待核实事项](F2-verification.md)。

## 卷 1 · 设计规范 §12.4

| 核验项 | 谁 / 日期 | 结果与证据 |
| --- | --- | --- |
| 12 配色 × 3 宽度 | Codex / 2026-11-24 | **截图集已生成**。28 个主题模板另加 1 个测算结果样例，共 264 张，覆盖 1440、834、390 px。 按 §5.3，商品、列表和我的主页各生成 36 张，公开页仅用浅深原色。抽查了深色测算入口和移动商品页。完整视觉基准比对待设计验收。[截图索引][visual-index] · [设计参考][visual-baseline] |
| 自动无障碍 | Codex / 2026-11-24 | **本地通过**。在 390 px 对 29 个页面样例的适用配色运行 88 次 axe 扫描，复测无违规。首轮深色测算页的「打开或认领已保存的测算」按钮对比度不足，已修正并保留 44 px 触控高度。[首轮报告][visual-before] · [复测报告][visual-report] |
| 设计变量 | Codex / 2026-11-24 | **本地通过**。深色原色反色按钮的悬停背景已校为 `#E4DED4`。36 组合、1,527 次比较均一致。[首轮报告][design-before] · [复测报告][design-log] |
| 减少动态效果 | Codex / 2026-11-24 | **本地通过**。在减少动态效果模式下，88 个页面与配色实例测得过渡数为 0。主视觉推进浏览器时钟 7 秒后仍停在原图。[视觉报告][visual-report] |
| 作品图像素 | Codex / 2026-11-24 | **本地样图复测通过**。同一张预览作品图，按各宽度和配色比较深浅模式下中心 40 × 40 像素，最后一轮 18 组完全一致。[视觉报告][visual-report] |
| 键盘、200% 放大、真实手机 | Codex / 2026-11-29 | **部分覆盖**。浏览器测试覆盖菜单、搜索、Esc、焦点返回。390 和 320 px 触控模拟已走通访客测算至付款预览。待逐流程辅助技术、浏览器 200% 放大、真实设备和内置浏览器验收。[移动端结账](#本地移动端结账) · [店铺浏览器日志][browser-log] |

## 卷 2 · 算法引擎

| 手册条目 | 谁 / 日期 | 结果与证据 |
| --- | --- | --- |
| §2.7 需求引擎与适配 | Codex / 2026-11-24 | **本地通过已测项**。参考用例 311 条无差异。适配测试覆盖私有字段裁剪、无效输入、超时 worker 替换与优化模式拒绝，另有当期滚动测试。[原版验证][reference-log] · [适配测试](../tests/algorithms/test_adapters.py) · [当期滚动测试](../tests/test_element_email.py) |
| §3.6 颜色计算与抽检 | Codex / 2026-11-24 | **本地通过已测项**。C1–C6、Q1–Q4 通过，同机适配与录入预览有测试。实拍色卡取样和生产测色设备待复核。[原版验证][reference-log] · [录入测试](../tests/test_intake.py) |
| §4.7 产品构成 | Codex / 2026-11-24 | **部分覆盖**。默认容差模式 27 项通过。工作台测试覆盖同机一致性和批量撤销。固定 AVX-512 环境的严格模式另待执行和留证。[原版验证][reference-log] · [工作台测试](../tests/test_composition_workbench.py) |
| §6.4 匹配与列表排序 | Antigravity / 2026-12-07 | **部分覆盖（本地边界全过，待正式目录线上复核）**。在一次性隔离 PostgreSQL 16.16（Alembic `0032`）+ Redis 上通过店铺实际 `/proxy/v1/listing` 入口（`7b2dd20`）完整实测同符合度有货优先、售罄不跨组、零符合先于排除且排除保引擎顺序、无结论隐藏双区、筛选保序、3 次重复逐字节一致、零禁用数值泄漏、异常 `merch_rules` 回落与告警、坏构成退出匹配与告警；正式目录线上复核待后续执行。[本地首期推荐规则验收](#本地首期推荐规则验收2026-12-07) · [排序测试](../tests/test_catalog_order.py) · [推荐规则集成测试](../tests/test_first_release_recommendation_rules.py) · [列表接口测试](../tests/test_reading_workflow.py) |
| §7.6 定制与实时面板 | Codex / 2026-11-24 | **二期**。参考计算 Q5–Q8 本地通过。正式定制流程和受阻状态留待二期验收。[原版验证][reference-log] |

## 卷 3 · 店铺 §9

| 核验项 | 谁 / 日期 | 结果与证据 |
| --- | --- | --- |
| 开发店主题上传 | Codex / 2026-11-30 | **草稿已上传并核对**。`6403373` 构建的 `Orfate v2.7.5` 在 Orfate Dev 的主题 ID 为 `160807059646`，状态为 `unpublished`，已完成处理。回读的 97 个文件齐全，其中 65 个逐字节一致，其余 JSON 的差异仅涉及格式、注释及空 `settings` 对象。上传前后的已发布主题均为 Horizon（`160759316670`）。[主题预览](https://orfate-dev-bpug5ck1.myshopify.com/?preview_theme_id=160807059646) |
| 开发店草稿首页与测算入口 | Codex / 2026-11-30 | **Edge 桌面基础渲染通过**。首页的标题、轮播和品牌引言可见。新增 [Reading 页面](https://admin.shopify.com/store/orfate-dev-bpug5ck1/pages/189497016510) 后，`/pages/reading` 已从 404 恢复。点击「Discover my elements」，可进入两步测算表单。将测试商品 [Orfate Test Piece](https://admin.shopify.com/store/orfate-dev-bpug5ck1/products/9178044825790) 加到开发店在线商店渠道，展示价为 48 美元，库存为 0，缺货继续销售关闭。首页已显示商品名和 Sold out。三份测算模板文件已从草稿回读核对。 |
| 开发店访客测算接口 | Codex / 2026-11-30 | **单一虚构样本通过**。Edge 使用临时测试 User-Agent，通过 Shopify App Proxy 和 ngrok 连接本机隔离测试库。New York 查询和测算提交均返回 200，页面显示 Metal 结果。刷新后缺少访客码的回读返回 404，输入对应访客码后返回 200，恢复同一测算编号与结果。页面 URL 查询部分只有测算编号。联调期间同一输入以两个不同请求键提交，隔离库记录两笔测算。默认 User-Agent 下访问待验。[ngrok 免费计划行为](https://ngrok.com/docs/pricing-limits/free-plan-limits#removing-the-interstitial-page) |
| 访客测算重试 | Codex / 2026-12-01 | **本地与开发店通过**。本地模拟首次响应中断，浏览器重试复用请求键和请求体，带测试签名的后端复用原结果。开发店从 Edge 网络面板原样重发一条草稿测算 POST，通过 Shopify App Proxy 到达本机后端，两次均返回 HTTP 200，响应中的测算编号一致。两条初始 POST 使用不同请求键。重发前后，隔离库的测算、访客测算和请求回执分别保持四条。[浏览器回归](../frontend/storefront/tests/reading.spec.ts) · [数据库集成测试](../tests/test_reading_workflow.py) |
| 登录后保存与回读测算 | Codex / 2026-12-01 | **开发店测试顾客通过**。通过临时账号服务和 Shopify App Proxy，完成登录回跳、资料建档、账号测算保存和刷新回读。页面显示 `Saved to your account.`，回读测算编号一致，隔离库只有一个已建档顾客、一份档案和一笔账号测算，访客测算为零。初次建档使用 `/pages/reading?view=account-details`。访客及其他顾客的越权回读在本地签名测试中均返回 404。[浏览器回归](../frontend/storefront/tests/reading.spec.ts) |
| 开发店顾客资料固定入口 | Codex / 2026-12-01 | **草稿预览通过**。开发店创建 `Account details` 页面，使用默认页面模板。`Orfate v2.7.5` 草稿在 `account-details` 页面句柄上渲染与专用模板共用的资料表单。Edge 直接访问 `/pages/account-details`，账号接口返回 200，称呼与自定义 ID 与此前建档一致。Theme Check 0 错误、0 警告，账号与测算浏览器回归 5 项通过。[开发店页面](https://admin.shopify.com/store/orfate-dev-bpug5ck1/pages/189529260222) · [默认页面回退](../frontend/storefront/theme/sections/page-content.liquid) |
| 草稿测算重复提交 | Codex / 2026-12-01 | **修复后开发店复测通过**。修复前草稿同时加载带版本号与不带版本号的 `orfate.js`，一次点击发出两笔请求。首次账号保存返回 200，第二笔被已有档案校验拦截并返回 409。拆分共享代码后更新 `Orfate v2.7.5` 草稿的 JavaScript。Edge 复测仅加载一次主脚本，刷新同一结果只发出一次回读，再次提交同一虚构输入只发出一个预期的 409。选择查看已有档案返回同一测算编号，库中仍只有一笔测算。本地全套浏览器复测 26 通过、3 跳过。[构建设置](../frontend/storefront/vite.config.ts) · [浏览器回归](../frontend/storefront/tests/reading.spec.ts) |
| 数据边界 | Codex / 2026-11-24 | **部分覆盖**。已测测算、目录、查验等敏感接口的投影与字段过滤。开发店逐页网络响应、分享权限及构建产物边界待核实，好友分享属二期。[后端日志][backend-log] · [适配测试](../tests/algorithms/test_adapters.py) |
| 测算 | Codex / 2026-11-24 | **部分覆盖**。本地测过区县、按小时提交、访客恢复与认领、重复测算和重算额度。其余时间精度的逐页操作、真实地点解析、文案及登录回跳待验。[测算接口](../tests/test_reading_workflow.py) · [浏览器测试](../frontend/storefront/tests/reading.spec.ts) |
| 结果页 | Codex / 2026-11-24 | **部分覆盖**。截图覆盖稳健有结论、无当期和样例正文，现有测试覆盖 AI 写入、失败后的正文替换和访问控制。准确、稳健无结论等状态需逐项验视觉，共享档案留二期。[截图索引][visual-index] · [测算接口](../tests/test_reading_workflow.py) |
| 列表页 | Codex / 2026-11-24 | **部分覆盖**。本地覆盖匹配、当期和本命、分区规则、排序筛选、视图与翻页中的已测场景。四种模式与所有空态、异常和三种宽度的交互仍待逐项核对。[列表浏览器测试](../frontend/storefront/tests/catalog.spec.ts) · [截图索引][visual-index] |
| 产品页 | Codex / 2026-11-24 | **部分覆盖**。本地验证商品推荐语境、售罄规格、到货提示、为谁选购的已测路径。实际目录、无属性商品及到货发送待联调。[列表浏览器测试](../frontend/storefront/tests/catalog.spec.ts) · [截图索引][visual-index] |
| 结账与订单 | Codex / 2026-12-01 | **本地串联和开发店测试付款通过**。合成订单已跑通测算推荐、单地址购买、模拟付款、发货、签收和退货退款。CI 跳过的三项结账用例已在独立 PostgreSQL、Redis 和本地 API 上复测通过，覆盖 390 px 和 320 px 的单地址结账，以及断网后恢复原草稿、模拟 Shopify 草稿 Worker、付款补拉和访客查单。开发店通过签名结账 API 创建 Shopify 草稿并完成 56.00 USD 测试支付，回传后本地订单及库存同步。2026-12-02 已在 Orfate v2.7.5 草稿主题开启购物袋和结账，设置测试商品 `orfate.product_code`，两侧各补 1 件测试库存，并新增默认模板的 Checkout 页面。Edge 已从商品页加购、填写联系和配送信息、确认 56.00 USD 报价并打开 Shopify 测试付款页。该主题订单已完成 56.00 USD 测试支付。签名 `orders/paid` 返回 200，Worker 标记为 `processed`，本地订单为 `paid`，远端订单 ID 与回传一致，付款链接已清除，可售库存由 1 降为 0，仅产生一条扣减流水。免费 ngrok 的浏览器 GET 提示页会阻断读取购物袋。已为草稿主题开启 ngrok API 联调开关并回读配置和构建文件。直接 HTTPS 探测验证加请求头后，响应由 ngrok HTML 提示页变为后端签名拒绝。4 项 Playwright 结账测试通过，包含开关启用及默认关闭的请求头行为。使用新开的 Edge 标签页和默认 User-Agent 验证实际 Shopify App Proxy，购物袋和结账页均正常读取空购物袋，后端购物袋 GET 返回 200，无需更改浏览器设置。开发店预览主题页脚已接通访客查单。Edge 从页脚进入，错误邮箱返回 404，正确邮箱返回 200，显示 56.00 USD 和 Paid，摘要未显示地址，邮箱未进入 URL。6 项结账与订单 Playwright 用例通过。已准备 Orders 默认模板和账号只读订单路由。隔离联调使用同一笔开发店已付款订单，订单所属顾客的列表与详情均为 200，另一顾客详情为 404，访客为 401，缺签名为 403，取消请求为 404。2 项订单 Playwright 用例及 Theme Check 通过。现有公开服务加载的是旧路由。已对隔离测试库创建本机 DPAPI 加密归档，并在另一个 PostgreSQL 容器完成恢复验证，核对 2 笔已付款订单、1 笔顾客关联订单和 2 条已处理的付款回传。原服务仍在运行。归档保留表记录，旧启动方式的数据密钥随进程保存，完整恢复加密字段仍需先安排持久化联调环境，再切换开发店入口。真实设备和正式手续费仍待验证。增值服务、礼物通知、贺卡和多地址属二期。[结账浏览器测试](../frontend/storefront/tests/preview-checkout.spec.ts) · [本地交易演练](#本地交易演练) · [付款补拉与访客查单](#本地付款补拉与访客查单) |
| 我的主页 | Codex / 2026-12-01 | **本地通过，开发店模板可预览**。默认页面模板能在 `/pages/my-home` 渲染主页并保留配色设置。隔离库中，签名顾客的档案列表返回同一个已保存的测算编号，偏好接口返回 200，访客请求档案返回 401。浏览器验证档案卡片链接到该结果。草稿模板已更新，当前开发店临时服务的档案和偏好接口仍返回 404。待切换账号服务后创建固定入口并核对真实顾客档案。亲友档案、地址、偏好写入、认领和持有在本地已有测试。[账户浏览器测试](../frontend/storefront/tests/my-home.spec.ts) · [持有测试](../tests/test_holdings.py) |
| 查验 | Codex / 2026-11-24 | **部分覆盖**。测试覆盖两码查验、错误和锁定、认领及已有持有人。本地二维码输入有浏览器回归，实体卡与开发店访客真实 IP 联调待补。[查验测试](../tests/test_piece_verification.py) · [浏览器测试](../frontend/storefront/tests/verification.spec.ts) |
| 横向操作 | Codex / 2026-11-29 | **部分覆盖**。本地验证菜单焦点、减少动态效果和结账断网恢复。内置浏览器、其余错误码文案和其他流程的断网验收待补。[异步结账恢复](#本地异步结账断网恢复) · [视觉报告][visual-report] |

## 卷 4 · 服务器

| 手册条目 | 谁 / 日期 | 结果与证据 |
| --- | --- | --- |
| §4.8 入口、隐私和幂等 | Codex / 2026-11-24 | **部分覆盖**。本地覆盖缺签或非法签名、只使用签名客户身份、限频、幂等、随机错误追踪和签名范围。开发店代理真实标头、请求大小、响应和全量输出字段扫描待补。[入口测试](../tests/test_shopify_ingress.py) · [业务后端日志][backend-log] · [F2 V10 系列](F2-verification.md) |
| §6.10 Shopify 适配 | Antigravity / 2026-12-03 | **部分覆盖**。商品和库存同步、重复事件、乱序、越界及熔断已有本地测试。开发店（`orfate-dev-bpug5ck1.myshopify.com`）已实测：Shopify 草稿创建、真实付款回传、**漏收付款回调后的 `recover_paid_orders` 补拉与二次重跑幂等**（真实订单 `OF-3EDF349B789948CBADCD130B365684D4` / `Order/8625541513406`，补拉 1 笔、扣减 1 条流水、留存缺项为 0），以及**真实草稿 `DraftOrder/1203266453694` 12 小时到期触发、远端 `draftOrderDelete`、两次查单确认无成交后取消并释放本地预留**。开发店另已验证发货回写、测试支付原路退款和未发货已付款订单取消。付款与删除并发仍待开发店验收。[对账实现](../app/shopify/order_reconciliation.py) · [专项日志][payment-reconciliation-log] |
| §8.9 交易与履约 | Codex / 2026-11-24 | **部分覆盖**。本地覆盖单地址、12 小时到期释放库存、取消、签收与售后流转。开发店单地址草稿、测试运费、发货回写、测试支付原路退款及未发货已付款取消已验证。正式税率与运费规则、承运商端联调仍待验收。多地址、贺卡、礼物通知和增值服务属二期。[结账](../tests/test_checkout.py) · [订单](../tests/test_orders.py) · [发货](../tests/test_shipping.py) · [售后](../tests/test_aftersales.py) |
| §9.6 作品号、卡和持有 | Codex / 2026-11-24 | **部分覆盖**。本地覆盖编号与校验、泛化失败提示、限频、持有唯一、补发、解除与维修。实体卡、报告锁定和生产照片抽验待联调和操作复核。[编号](../tests/test_pieces.py) · [查验](../tests/test_piece_verification.py) · [持有](../tests/test_holdings.py) |
| §12.8 安全与隐私 | Codex / 2026-11-24 | **部分覆盖**。本地验证最小权限、脱敏日志、数据密钥轮换兼容和拒绝越权。外部入口核对、真实备份密文抽验、删除与法定留存的生产复核待补。[数据库权限](../tests/test_database_migration.py) · [安全与日志](../tests/test_core_mechanisms.py) |
| 各节验收与发布证据 | Antigravity / 2026-12-04 | **部分覆盖**。本地工作流和管理测试见各模块，下文覆盖恢复、留存与 AWS `us-east-1` 测试环境全栈上线、完整交易闭环及 V10a/V10b/V10c 全项实测（7 套云栈就绪、私网/公网 DNS、超管 Passkey 登录、GitHub `test` OIDC、开发店 13 项权限、首笔直连 AWS 真实测试交易 `OF-69364DCF72E34E1A8D4B3E4F76B987BE`、`Orfate v2.7.5` E6 2/12/16 MiB 上传与视频播放拖动、付款轮询中断手动恢复及受控延迟 0–55s 通过 / 65s 504 定位约 60s 代理超时上限）。SNS 通知订阅、异地备份实跑、正式环境部署及灾备演练证据仍开放。[AWS 测试环境启动核验](#aws-测试环境启动核验) · [本地只读预检](../tools/preflight/README.md) · [外部事实与签署项](F2-verification.md) |

## 卷 5 · 管理工具

| 手册条目 | 谁 / 日期 | 结果与证据 |
| --- | --- | --- |
| §3 权限、审批与治理 | Antigravity / 2026-12-04 | **部分覆盖**。本地通过双人审批、权限组过滤、TOTP、WebAuthn 模拟与冻结路径。AWS `us-east-1` 测试环境已初始化首个 `super_admin` 账号 `owner-test`，并在真实 Chrome 浏览器经 Tailscale 访问 `https://admin-test.zhonghaohao.win/` 完成密码登录与 WebAuthn 通行密钥（Passkey）首次绑定与进入后台。受控硬件根证书证明、正式网络吊销与应急执行器仍待实测。[AWS 测试环境启动核验](#aws-测试环境启动核验) · [管理测试](../tests/test_admin_workspace.py) · [管理端构建][admin-log] |
| §4.1 采购与供应商 | Codex / 2026-11-24 | **部分覆盖**。已有部分到货、成本字段组和抽检用例，真实供应商单据及成品 Shopify 同步待验。[管理测试](../tests/test_admin_workspace.py) |
| §4.2 配件库 | Codex / 2026-11-24 | **部分覆盖**。本地已有批量录入和参考计算用例。改版后的过期引用、停用配件与替换候选须由录入人员走查。[录入测试](../tests/test_intake.py) · [适配测试](../tests/algorithms/test_adapters.py) |
| §4.3 产品构成工作台 | Codex / 2026-11-24 | **本地通过已测项**。同机逐位对照、预检及批量撤销。本地的成本、样本库和实际生产配件仍需业务签署。[工作台测试](../tests/test_composition_workbench.py) |
| §4.4 商品 | Codex / 2026-11-24 | **部分覆盖**。本地覆盖无构成上架限制、改价审批及越界处理。真实商品发布与毛利边界需复核。[商品测试](../tests/test_catalog.py) · [适配测试](../tests/test_shopify_sync.py) |
| §4.5 库存与生产 | Codex / 2026-11-24 | **部分覆盖**。本地覆盖生产、号段、盘点和调拨，真实三处库存和流水对账待验。[库存测试](../tests/test_inventory.py) |
| §4.6 定制工作台、§4.7 定制工单 | Codex / 2026-11-24 | **二期**。交付限制、预留用料、3 天确认与暂停接单留待二期。[首期范围][scope] |
| §4.8 订单与发货 | Codex / 2026-11-24 | **部分覆盖**。本地覆盖错件拦截、扫码绑定、状态、权限和模拟运单。硬件、真实发货与物流待验，多地址子单属二期。[发货测试](../tests/test_shipping.py) |
| §4.9 作品编号与持有 | Codex / 2026-11-24 | **部分覆盖**。本地有生命周期、唯一持有与换卡用例，实体打印和卡片扫码待验。[编号测试](../tests/test_pieces.py) · [持有测试](../tests/test_holdings.py) |
| §4.10 售后 | Codex / 2026-11-24 | **部分覆盖**。本地涵盖首期退换、维修、运输问题与库存处置路径，验证维修保留卡和私有附件。Shopify 回写待联调，定制售后属二期。[售后测试](../tests/test_aftersales.py) |
| §4.11 客户与档案 | Codex / 2026-11-24 | **部分覆盖**。本地覆盖权限、敏感搜索、重算和回收箱。删除后全链路、批量切换、真实字段权限与审计签署待补。[管理测试](../tests/test_admin_workspace.py) · [档案测试](../tests/test_reading_workflow.py) |
| §4.12 推荐规则 | Antigravity / 2026-12-07 | **本地验证通过，目标环境配置回读待验证**。一次性隔离库（Alembic `0032`）核实 `merch_rules` 默认 0 行且 `DIMENSIONS={"sales","new","featured","pinned"}` 严格禁用利润率维度；合成目录走真实 `/proxy/v1/listing` 验证权重变化保持分区成员不变、利润率/未知维度/负权重触发告警并按“有货→新品→编码”回落、坏构成退出匹配并告警；待在 staging／生产实际库执行只读配置回读与线上排序一致性复核。[本地首期推荐规则验收](#本地首期推荐规则验收2026-12-07) · [推荐规则集成测试](../tests/test_first_release_recommendation_rules.py) · [规则测试](../tests/test_core_mechanisms.py) · [排序测试](../tests/test_catalog_order.py) |
| §4.13 促销和自动化 | Codex / 2026-11-24 | **二期**。元素变化提醒的首期部分见 §4.14。[首期范围][scope] |
| §4.14 营销触达 | Codex / 2026-11-24 | **部分覆盖**。元素变化提醒的合并、频控、退订与当期轮转已在本地验证。Klaviyo 和实际邮件偏好待联调，其余触达属于二期。[提醒测试](../tests/test_element_email.py) |
| §4.15 会员与积分 | Codex / 2026-11-24 | **二期**。首期历史订单资料核对见卷 6 §1.3。[首期范围][scope] |
| §4.16 客服 | Codex / 2026-11-24 | **待核实**。首期人工客服入口与跨系统权限等待客服选型联调。AI 客服属二期。[F2 选型记录](F2-verification.md) |
| §4.17 经营数据 | Codex / 2026-11-24 | **部分覆盖**。本地订单与销售记录可用于校对。正式 Shopify 对账待联调，经营看板属二期。[订单测试](../tests/test_orders.py) · [首期范围][scope] |
| §4.18 系统 | Codex / 2026-11-24 | **部分覆盖**。本地覆盖受控参数、审计权限、双人审批、紧急停止。仍需逐项核对线上参数、权限与恢复。[治理测试](../tests/test_admin_workspace.py) · [核心测试](../tests/test_core_mechanisms.py) |
| §5.3 本地录入工具 | Codex / 2026-11-24 | **部分覆盖**。本地验证断网草稿、批次原子提交、权限与计算对照。真实 RAW 留在本地及录入机上的整批复核需留证。[录入测试](../tests/test_intake.py) · [工作台测试](../tests/test_composition_workbench.py) |

## 卷 6 · 上线核对

| 手册条目 | 谁 / 日期 | 结果与证据 |
| --- | --- | --- |
| §4.6 安全 | Codex / 2026-11-24 | **部分覆盖**。本地验证签名、访问边界、字段过滤、最小数据库权限和日志脱敏。运维待对照正式环境入口和网络策略，客户端及镜像依赖扫描需补候选版本证据。[入口测试](../tests/test_shopify_ingress.py) · [数据库权限](../tests/test_database_migration.py) · [预检说明](../tools/preflight/README.md) |
| §4.7 恢复 | Antigravity / 2026-12-06 | **本地演练与测试环境异地加密备份/离线恢复均通过；生产环境与 RDS PITR 待验**。2026-11-24 已完成本地全套恢复与服务重启演练；2026-12-06 已在 AWS `us-east-1` 测试环境跑通真实 ECS `BackupTask` → Backblaze B2 `COMPLIANCE` 对象锁（7 个对象）→ `BackupScheduleState=ENABLED` → 本机 `pull_backup.py` 拉取校验 + 离线 `age` 解密（`0.222s`）+ 空库 `pg_restore`（`2.254s`），核对 `alembic_version=0029`、5 款五行手串及 5 条媒体清单记录。RDS 时间点恢复（PITR）与生产跨账号/正式密钥恢复待生产前签署。[演练记录](Recovery-drill.md) · [AWS 演练步骤](../infra/aws/README.md) |
| §1.3 订单留存 | Codex / 2026-11-24 | **部分覆盖**。本地已验证签名支付后的信息留存和缺项审计。待生产环境对候选提交运行只读核对，保存无缺项报告与订单计数。[订单测试](../tests/test_orders.py) · [留存查询](../tools/audit_order_retention.py) |
| §3 数据初始化 | Codex / 2026-11-28 | **本地合成目录通过，真实商品待验**。从旧的三件样品增补木、金、水，原记录保留，重复造数无变化。F1 以只读账号确认五行各有一件主导款。浏览器通过本地签名代理验证六个商品详情及配色。实际首期目录仍需经管理工具录入，再核对覆盖、编号与首条样本。[本地报告](../intake/workspace/catalog/report.json) · [预检说明](../tools/preflight/README.md) |

## 本地交易演练

Codex 于 2026-11-28 使用临时 PostgreSQL、Redis 和合成数据验证同一订单。测试调用店铺签名接口、管理端和录入端业务接口。付款与承运事件使用签名模拟，测试在进程内执行对应 Worker 任务。

- 先测算并从推荐区选择样品，经购物袋和单地址结账下单。验证两次付款投递只扣一次库存。
- 经本地录入工具上传实拍样例，拣货、绑卡、发货，再投递运输中和签收事件。重复签收后只有一条有效持有记录。作品可查验，短时照片链接可读。
- 完成退货审核、收件、检验、入库及模拟退款。核对退款金额、库存回补，确认旧卡和旧照片链接失效，持有已解除。这笔订单的留存审计没有缺项。

漏收付款回调后的订单补拉与草稿到期关闭已于 2026-12-03 在隔离临时 PostgreSQL 库直连开发店 `orfate-dev-bpug5ck1.myshopify.com` 实测通过：`recover_paid_orders` 补拉真实已付款订单 `OF-3EDF349B789948CBADCD130B365684D4`（`Order/8625541513406` / `DraftOrder/1202477433022`）1 笔，二次重跑补拉 0 笔，扣减 1 条库存流水且留存审计无缺项；另创建真实草稿 `DraftOrder/1203266453694`（订单 `OF-06EA933FF61743DE87202EB9668DF89D`），触发到期后保持本地预留直到完成远端 `draftOrderDelete` 及两次无成交查单，随后本地转 `cancelled`（`payment_expired`）并释放预留。付款与删除并发仍待开发店验收。[串联测试](../tests/test_aftersales.py) · [订单补拉日志][payment-reconciliation-log] · [异步结账测试](../tests/test_checkout_shopify.py) · [后端回归][async-checkout-regression] · [浏览器回归][async-checkout-browser]

退款 Worker 已通过原交易校验、超时重试、Shopify 退款后本地提交中断与金额冲突的模拟测试。已付款取消与售后审批通过本地接口测试，覆盖手续费、取消超时、退货库存、旧卡和持有变化。2026-12-03 在 `orfate-dev-8` 补齐权限后直连开发店 `orfate-dev-bpug5ck1.myshopify.com` 实测真实原路退款：订单 `OF-3EDF349B789948CBADCD130B365684D4`（`Order/8625541513406`，实收 `USD 56.00`）先后经 `refundCreate` 完成 `USD 48.00`（`Refund/1037575717054`）与 `USD 8.00`（`Refund/1037577322686`，`state=succeeded`，`last_error=None`）两笔原路退款至原 `bogus` 支付交易；同时实测本地与远端已退余额不一致时触发 `shopify_refund_balance_mismatch` 拦截转入 `review`，且未决 `review` 阻止同单重复入队。[退款测试](../tests/test_shopify_refunds.py) · [流程专项日志][refund-workflows-targeted] · [完整回归][refund-workflows-regression] · [浏览器回归][refund-workflows-browser]

2026-12-03，未发货已付款订单的 `orderCancel` 在开发店通过。虚构测试单 `OF-75D4F2FF54DE4C6B8FF455C195413FF4`（`DraftOrder/1203300073662`、`Order/8630407823550`）使用 Shopify Test payment gateway 模拟支付 USD 56.00。首次运行在核验条件处停止，随后在新的隔离 PostgreSQL 中重建本地测试记录并关联原有 Shopify 草稿，继续使用同一笔订单。核对测试交易、订单标记、测试商品及未发货状态后补拉付款，本地可售库存从 1 降至 0。相同及不同请求键重复提交取消只产生一条退款任务，确认关单前库存保持为 0。Shopify 确认单笔 USD 56.00 原路退款（`Refund/1037585481918`）及关单（`cancelledAt=2026-12-03T14:23:16Z`）。本地订单转为 `cancelled`，付款链接为空，待取消状态清除，可售库存恢复为 1。重跑退款 Worker 无待处理任务，库存维持为 1。本次库存恢复验证以隔离库为准。联调前在开发店 Shop location 为 Orfate Test Piece 补了 1 件可用库存，保留已有 2 件预留。专项回归 16 项通过。

Shopify 发货与库存对账已使用模拟响应验证，覆盖仓位变化、运单冲突、创建超时后查回已创建发货、照片与作品状态和暂缓比较的库存。2026-12-03 在 `orfate-dev-8` 补齐发货与库存权限后直连开发店 `orfate-dev-bpug5ck1.myshopify.com` 实测通过：自动识别真实仓位 `Location/90572259518`（`Shop location`）与 `InventoryItem/51992535007422`，对真实已付款订单 `OF-3EDF349B789948CBADCD130B365684D4`（`Order/8625541513406`）完成拣货、绑卡及 `fulfillmentCreate` 写入 UPS 运单 `ORFATE-DEV-178CEFD0`，回执确认 `Fulfillment/7155023806654`，作品状态转为 `sold`，仓位库存对账差异数为 `0`。真实承运商送达 Webhook 仍待验收。[发货测试](../tests/test_shipping.py) · [库存测试](../tests/test_shopify_sync.py) · [完整回归][fulfillment-regression] · [浏览器回归][fulfillment-browser]

### 同一笔 Shopify 模拟订单的部分退货

两件同规格作品共收款 193.20 美元。模拟 Shopify 预留库存后暂缓对账，漏收付款由订单补拉恢复，重复付款通知只扣一次本地库存。发货请求在 Shopify 模拟端成功后超时，本地查回同一笔发货记录。重复签收后，两件作品各有一条有效持有记录。

退回其中一件，原路退款 92.60 美元。退款确认后，本地库存从 3 回到 4，退回件的旧卡和照片链接失效，另一件的卡片和持有记录有效。模拟 Shopify 库存仍为 3 时，重复通知只登记一条差异。模拟商家将 Shopify 库存更正为 4 后，该差异关闭。审计流程没有生成库存写入任务，订单留存核对无缺项。[串联测试](../tests/test_shopify_transaction.py) · [专项日志][shopify-transaction-targeted] · [后端回归][shopify-transaction-regression] · [浏览器回归][shopify-transaction-browser]

## 本地移动端结账

2026-11-29 在 Chrome 的 390 和 320 px 触控视口中，使用本地签名代理、店铺 API、临时 PostgreSQL、Redis 和合成目录。路径从访客填写精确出生时间开始，经过结果与作品推荐、加袋、地址与收件人确认，到提交和付款预览。已核对各阶段页面宽度、关键步骤焦点、订单号和金额。

修复本地预览的付款状态转发，并将报价编号纳入签名。通过同一访客购物袋令牌可查回该订单和金额，缺少令牌时 API 拒绝查询。开发店已通过签名 API 和 Edge 桌面预览主题结账及测试支付。默认 Edge 已验证购物袋和结账入口，真实手机和实际 200% 浏览器缩放待验。[移动端用例](../frontend/storefront/tests/preview-checkout.spec.ts) · [连接本地 API 的运行日志][mobile-checkout-live] · [浏览器回归][mobile-checkout-regression]

## 本地异步结账断网恢复

2026-11-29 在 390 px 触控模拟中，用本地签名代理、店铺 API 和临时数据库执行。API 接受提交并保存订单后，模拟浏览器收不到回执，随后刷新并中断第一次付款查询。恢复连接后点「Check payment status」，查回同一订单、金额和准备中的状态。数据库核对只有一笔订单、一条对应报价、一条待处理草稿任务和一件库存预留。此演练暂停 Worker，以便稳定复现准备中的状态。[本地 API 演练][checkout-reconnect-live] · [数据库计数][checkout-reconnect-database]

浏览器回归模拟付款链接随后就绪，验证重试失败后焦点回到重试按钮，成功后焦点移到有效付款链接。另验证报价没有对应订单时恢复结账表单。[浏览器回归][checkout-reconnect-browser]

## 本地草稿 Worker 与付款链接

2026-11-29 在同一笔 96.00 美元的本地订单上，继续执行草稿 Worker。模拟 Shopify 创建成功但回执超时。重试间隔结束后，Worker 按订单标签查回同一草稿，复核金额和预留截止时间，再保存模拟付款链接。创建和查找各执行一次。

浏览器通过原报价查询到同一订单的付款链接，订单保持待付款。数据库核对只有一笔订单、一条关联报价、一条已恢复的草稿任务和一件库存预留。Shopify 响应由测试传输模拟，开发店的实际草稿、链接及收款仍待验收。[本地浏览器演练][draft-worker-preview-browser] · [数据库计数][draft-worker-preview-database] · [后端专项][draft-worker-preview-backend] · [浏览器回归][draft-worker-preview-regression]

## 本地付款补拉与访客查单

2026-11-29 将草稿恢复后的同一笔 96.00 美元订单继续演练到付款确认。首次访客查单显示「Awaiting payment」。模拟 Shopify 付款后丢失回调，实际每小时对账代码通过已付订单列表及关联草稿核对付款，并在下一轮重复扫描时处理零笔。数据库确认付款回调为零、扣库存流水一条，样品可用库存从 5 降至 4。[本地浏览器演练][paid-order-preview-browser] · [数据库计数][paid-order-preview-database]

320 px 查单页显示同一订单「Paid」及金额。错误邮箱无法查询，正确邮箱通过 POST 提交，页面地址无邮箱。回到结账页显示「Payment received」，旧付款链接移除。针对窄屏订单号增加自动换行，核对查单结果无横向溢出。[后端专项][paid-order-preview-backend] · [浏览器回归][paid-order-preview-regression]

## 本地订单重启验证

2026-12-02 在独立 PostgreSQL 容器中，通过已签名的本地结账接口创建一笔虚构订单。数据库容器停止后重新启动，第二个 Python 进程使用 Windows 当前用户的 DPAPI 解封应用密钥，成功解密同一订单的邮箱和配送地址。重启前后，订单所属顾客的列表与详情均返回 200，其他顾客访问详情返回 404，访客列表返回 401，缺签名返回 403。原开发店联调服务仍处于 ready，开发店入口切换与 Edge 验收待完成。

本地启动器已接入独立 Docker 卷和 DPAPI 密钥。用 `-Accounts -Checkout -Persistent -LocalCheck` 连续启动两次，在回环 HTTP 验证缺签名查单为 403、访客查单为 401、未开放的写请求为 404、已签名购物袋读取为 200。使用隔离订单复测重启解密和访问权限。新联调库从独立数据开始，原测试订单保留在备份中。

开发店隧道已切换到持久化服务。旧服务状态为 `stopped`，新服务状态为 `ready`。回环和 ngrok 的未签名订单请求均返回 403，未签名付款回传返回 401。订单模板已同步到未发布的 Orfate v2.7.5，2 项本地 Playwright 订单测试通过。

Edge 在开发店创建默认模板的 Orders 页面，并用已登录测试顾客验证草稿主题。列表先显示空状态。补充一件测试库存后，加购、配送报价和草稿订单创建成功，订单列表和详情显示 Awaiting payment 及 USD 56.00，详情可接续 Shopify 付款。使用 Test Payment Gateway 模拟成功付款后，列表和详情均显示 Paid，付款入口清除。签名付款回传返回 200，匹配该订单的回传已由 Worker 处理。持久化库中的订单与顾客关联，可售库存为零。

开发店已创建默认模板的 My Home 页面（`/pages/my-home`）。Edge 访问草稿主题时，资料未完成的测试顾客被引导到 Account details。保存虚构称呼和自定义 ID 后返回主页，点击 Orders 进入列表并打开已有的 USD 56.00 已付款测试订单。资料保存、主页档案与偏好读取、订单列表和详情均返回 200。详情显示 Orfate Test Piece 和 Paid。本地 Playwright 首次填写资料及返回主页用例通过。

在同一持久化联调环境，用已登录的开发店测试顾客提交一次虚构测算。Edge 显示 Metal 结果和 Saved to your account。返回 My Home 后显示一份五行档案，经 View reading 重新打开同一结果。城市查询、测算提交、档案列表和测算回读均返回 200。

从已保存的 Metal 结果点击 See pieces in this reading，Edge 可进入开发店商品列表并打开 Orfate Test Piece，详情显示 USD 48.00 和 Sold out。持久化联调入口的 `/proxy/v1/listing` 返回 404，页面使用 Shopify 普通商品列表。个性化推荐仍待接通推荐接口并准备带五行属性的测试商品。现有目录 Playwright 回归通过，覆盖分区与移动端筛选。

本地联调启动器新增 `-Catalog`，按需开放推荐列表、档案选择、商品卡片和商品详情语境。隔离环境用 Orfate Test Piece 的虚构金属成分验证，本命与当期均进入推荐区，商品卡片和详情读取成功。缺签名返回 403，其他顾客读取该档案的推荐返回 404。结账和付款回传的本地复测通过。

开发店持久化服务已重启加载 `-Catalog`，原有一份测算和一笔已付款测试订单保留。Edge 从 My Home 回读 Metal 测算结果，再点击 See pieces in this reading。推荐商品列表与详情均显示 In your reading · Current and Lifetime，详情显示 Metal、USD 48.00 和 Sold out。档案选择、推荐列表、商品卡片和商品详情语境均返回 200。草稿主题继续用于开发店验收。

Edge 在同一开发店草稿的推荐列表中，从 Current 切换到 Lifetime，再切回 Current。两种周期均显示测试商品。应用 In stock 后，售罄商品从列表消失并显示筛选空状态。清除筛选后商品恢复，仍标记 Sold out。测试期间未变更库存。

使用独立 PostgreSQL、Redis 和签名预览账号，Playwright 从 My Home 打开已保存的 Metal 测算，选择天然石手串样品 Mist Stone Bracelet。回归用例在打开商品前覆盖浏览器的购物模式，验证点击推荐卡仍带入本人档案、详情显示 Shopping for me，且加购请求使用同一档案。报价返回 200，核对页显示商品 USD 108.00、运费 USD 8.00、合计 USD 116.00。确认配送后创建一笔本地待付款订单。用原幂等键重发提交后返回同一订单号，顾客订单列表只有一笔记录。通过 View your orders 打开详情核对 Awaiting payment，再由本地模拟器投递签名付款事件。Worker 处理后，详情显示 Paid 并隐藏付款入口，数据库只有一笔已付款订单和一条已处理的付款回传，样品可售库存由 5 降至 4。复现需要启用本地订单与 Worker，并将 `ORFATE_PREVIEW_PAYMENT_PYTHON` 指向项目 Python。 [已登录的推荐结账回归](../frontend/storefront/tests/preview-recommended-checkout.spec.ts)

推荐卡片带入收件人的修复已同步到开发店未发布的 Orfate v2.7.5，仅上传主题入口脚本和目录模块。Edge 重新加载草稿主题后，从本人推荐列表打开 Orfate Test Piece，详情自动显示 Shopping for me 和 Current and Lifetime 推荐标签，无需手动更改收件人。测试商品仍为售罄。

2026-12-03 将生成的天然石手串样图上传到 Orfate Dev 的 Orfate Test Piece，并将 Shopify 图片地址同步到持久化测试目录。Edge 在未发布的 Orfate v2.7.5 中实际核对本人推荐卡片和商品详情主图，两处均显示同一张手串图。详情仍显示 USD 48.00、Sold out 和当期／本命推荐标记。

本地 Edge 以 390 px 和 320 px 触控视口验证天然石手串详情：主图加载成功，页面无横向溢出。可点开图库、放大并滚动，再恢复适应视口。触控关闭和键盘 Esc 均返回详情，焦点回到原图片按钮。

本地目录补齐 Stone Study（棕灰色）和 Ember Study（红棕色）的天然石手串样图，连同 Mist Stone Bracelet 共三款。Edge 连接隔离 PostgreSQL 的签名预览，核对 Natural Stone 筛选只显示三款且图片正常加载，价格升序为 USD 88.00、96.00、108.00，切换降序后顺序反转。另用虚构 Metal 测算验证当期、本命均推荐 Mist Stone Bracelet，Ember Study 留在其他商品区。样图使用生成素材。

2026-12-03 将棕灰和红棕两款生成样图上传到 Orfate Dev，分别保存为 Stone Study · Dev Sample 和 Ember Study · Dev Sample，并将 Shopify 商品、规格及图片同步到本地持久化测试目录。Edge 在未发布的 Orfate v2.7.5 中选择 All five-element pieces，目视核对三款手串图片。价格升序为 USD 48.00、88.00、96.00。两款新样品的详情均显示对应主图、价格和售罄状态。

### 顾客前台中英文切换

2026-12-03 本地主题验证 English 和简体中文切换。关闭 JavaScript 时也能切换并保留搜索词，目录到商品详情和刷新后保留语言。Chrome 验证中文目录卡片、材质筛选、详情图片和订单查询错误提示。签名本地预览已走通首页、我的账户、订单列表、刷新、切回英文，使用已有的已送达测试订单。320、390、768、1024 和 1280 px 下语言按钮与品牌标识无重叠。

2026-12-03 将最新中英文主题同步至开发店草稿 `Orfate v2.7.5`（`160807059646`），在 Shopify 后台将已发布的简体中文分配给 `orfate-dev-bpug5ck1.myshopify.com` 并在 United States 市场生效。开发店前台实测页头语言按钮可在英文与简体中文间切换（Shopify 简体中文路径为 `/zh`，`<html lang="zh-CN">`），首页、`/zh/collections/all`、`/zh/products/ember-study-dev-sample`、`/zh/pages/reading` 主题界面文案均以简体中文渲染，商品详情刷新后保持 `/zh/` 与中文状态，390 px 移动端页头品牌标识与语言切换按钮无重叠，切回英文后页面恢复英文且无主题脚本错误。Shopify 托管登录、支付页及商品／品牌内容译文仍待配置与复核，测算解读正文由服务端内容配置提供。 [双语浏览器回归](../frontend/storefront/tests/language.spec.ts)

2026-12-03 在 Edge 从中文测算页打开 Shopify 托管账户入口，已登录会话显示中文订单页，无痕窗口显示中文登录及电子邮件字段。开发店新建 `#D4` 语言验证草稿，使用 USD 1.00 自定义测试商品，无客户资料或库存关联。结账链接带 `locale=en` 时显示英文付款字段，带 `locale=zh-CN` 时显示中文字段。仅查看付款表单，未发送发票或提交支付，草稿保留。

结账进度页及订单详情将当前前台语言加到已校验的 Shopify 付款链接。定向 Playwright 7 项通过，4 项依赖独立结账环境的用例跳过。构建和 Theme Check 通过。草稿主题上传并回读核对四个 JavaScript 文件。红棕手串详情已显示中文售罄提示，商品名称仍使用英文，商品及品牌正文译文待补。 [付款链接回归](../frontend/storefront/tests/checkout.spec.ts) · [订单详情回归](../frontend/storefront/tests/orders.spec.ts)

## AWS 测试环境启动核验

Antigravity 于 2026-12-04 在 AWS `us-east-1` 使用 `92ad965` 的修复模板 `infra/aws/services.json`（紧凑 JSON SHA-256 `5e2621b2bbcb46edc8788c03ac42f0b816b989d5cba1e7eccdec0b0fcda6751c`，沿用应用镜像摘要 `sha256:0b1f324c611d54d1230305785c9ced03fe9ccbffeac8982e8a5f99c33b1ab106` 与既有参数）完成测试服务栈启动与端到端探测：

- **CloudFormation 变更与状态**：对 `orfate-test-services` 创建并审阅变更集 `activate-staging-5-tasks-92ad965`（`ActivateServices=true`，仅修改 5 个 ECS 服务期望数为 1 及 `WorkerTask` 修订 `:2` 的 20 秒健康检查超时），执行后于 `2026-12-04T07:06:17Z` 达到 `UPDATE_COMPLETE`。
- **ECS 服务与容器健康**：`AdminService`（`:1`）、`BeatService`（`:1`）、`IntakeService`（`:1`）、`StorefrontService`（`:1`）及 `WorkerService`（`:2`）均为 `ACTIVE`，`desired=1 / running=1 / pending=0`，全部 5 个运行任务及 `orfate` 容器健康状态均为 `HEALTHY`。
- **ALB 目标组健康**：公网 Storefront（`10.70.3.210:8000`）、私网 Admin（`10.70.3.4:8000`）和私网 Intake（`10.70.3.153:8000`）三个目标组各确认 1 个 `healthy` 目标。
- **HTTPS 端到端探测（Windows 本机 `curl --connect-to`，启用完整 TLS 校验）**：
  - 经 Tailscale 访问 `https://admin-test.zhonghaohao.win/` 返回 HTTP 200（HTML 含构建产物 JS/CSS 引用）。
  - 经 Tailscale 访问未登录 `https://admin-test.zhonghaohao.win/admin/v1/auth/session` 返回 HTTP 401（`login_required`），验证后台数据库连接串修正生效。
  - 经 Tailscale 访问 `https://intake-test.zhonghaohao.win/healthz` 返回 HTTP 200（`{"status":"ok"}`）。
  - 直连公网 ALB 访问 `https://api-test.zhonghaohao.win/` 返回 HTTP 404，未签名访问 `/proxy/v1/ping` 返回 HTTP 403（`app_proxy_signature_invalid`）。
- **域名解析与真实浏览器 MFA 实测（2026-12-04 后续）**：
  - AWS Route 53 新建两个独立私有托管区（`admin-test.zhonghaohao.win` `Z0807961YVVHPG8LVZ1I`、`intake-test.zhonghaohao.win` `Z090451429S09WK77AF1U`）关联测试 VPC 并以 ALIAS A 指向内网 ALB；`orfate-test-router` 追加通告 `10.70.0.2/32`；Tailscale 批准路由、新增仅限 `10.70.0.2` UDP/TCP 53 的最小权限 Grant 并配置 Split DNS；Cloudflare 仅为公网 `api-test.zhonghaohao.win` 配置 DNS only（灰云）CNAME 指向公网 ALB。
  - Windows 不使用 `--connect-to` 直接解析访问全部通过（`admin-test` `/` 200 与 `/admin/v1/auth/session` 401、`intake-test` `/healthz` 200 均落至内网 ALB `10.70.3.184`；`api-test` `/` 404 与未签名 `/proxy/v1/ping` 403 落至公网 ALB `3.222.10.172`），`1.1.1.1` 公网 DNS 确认无 `admin-test` / `intake-test` 记录。
  - 经临时私网 CloudShell（`orfate-test-bootstrap`，用毕已清理删除）以隐藏输入初始化测试超管 `owner-test`（`id=1`、`super_admin`、`webauthn`、`active`）；用户在真实 Chrome 经 Tailscale 打开 `https://admin-test.zhonghaohao.win/` 完成登录与 WebAuthn Passkey 绑定。
- **开发店 Shopify App Proxy 切换与 V10a/V10b 实测（2026-12-04 后续）**：
  - Dev Dashboard 发布 `orfate-dev-9`（ID `1279199608833`），将 `Orfate Dev` 的 App Proxy 目标切换至 `https://api-test.zhonghaohao.win/proxy`（保留原有权限与 `2026-10` Webhook 版本）。
  - 经开发店 `orfate-dev-bpug5ck1.myshopify.com` 实测 V10a `/apps/orfate/v1/ping` 返回 HTTP 200 `{"status":"ok"}`，探测关闭态 `/apps/orfate/v1/identity-probe` 返回 HTTP 404。
  - 经变更集 `enable-identity-probe-v10b` 临时设 `ShopifyIdentityProbe=true`（仅滚动 `StorefrontService`，`UPDATE_COMPLETE`），同浏览器完成 V10b 三态实测：访客 `empty` → 顾客登录 `present` → 退出（`/account/logout`）后 `empty`（均 HTTP 200）。随后经变更集 `disable-identity-probe-v10b` 恢复 `ShopifyIdentityProbe=false`（`UPDATE_COMPLETE`），确认 `/apps/orfate/v1/identity-probe` 恢复 HTTP 404 且 `ping` 保持 HTTP 200。
- **测试环境业务开关上线、前台测算端到端与 Webhook 登记（2026-12-04 后续）**：
  - `infra/aws/services.json` 新增默认关闭的可选参数 `StorefrontAccountsEnabled` 与 `StorefrontCommerceEnabled`（通过 `StorefrontCommerce` 条件保护 `ORFATE_LOCAL_READING_KEY`），4 区 `cfn-lint`、Ruff 与 7 项 AWS 发布测试通过；AWS Secrets Manager 内部分别向 `storefront`、`worker`、`admin` 写入同源测试用 `ORFATE_LOCAL_READING_KEY`。
  - 变更集 `enable-staging-storefront-commerce` 达到 `UPDATE_COMPLETE`（`admin:2`、`beat:1`、`intake:1`、`storefront:4`、`worker:3` 均 1 运行、0 等待）。
  - 开发店 `Orfate v2.7.5` 直连 AWS 实测：`GET /apps/orfate/v1/me`（访客）返回 401、`GET /apps/orfate/v1/places?q=New+York&country=US` 返回 200，虚构测算 `POST /apps/orfate/v1/readings` 返回 200（ID `14ed1761-3389-4b69-b721-b4ebf584c6de`，结果 Water），刷新页面后输入访客码 `GET /apps/orfate/v1/readings/14ed1761-3389-4b69-b721-b4ebf584c6de` 返回 200 从 AWS 测试 RDS 恢复，全程 0 后端 5xx 及主题脚本报错。
  - 公网未签名 `POST https://api-test.zhonghaohao.win/webhooks/shopify` 返回预期 401；在 Dev Dashboard 发布 `orfate-dev-10`（ID `1279259213825`）补齐 `read_customers`、`read_discounts`、`read_publications`、`write_publications` 并在开发店完成授权，删除旧 ngrok 订阅（`1916294267070`），开发店现共登记 6 条指向 `https://api-test.zhonghaohao.win/webhooks/shopify` 的订阅：`ORDERS_PAID`（`1918173577406`）、`FULFILLMENTS_UPDATE`（`1918173610174`）、`PRODUCTS_UPDATE`（`1918173642942`）、`INVENTORY_LEVELS_UPDATE`（`1918173675710`）、`CUSTOMERS_UPDATE`（`1918177607870`）、`DISCOUNTS_UPDATE`（`1918177640638`）。
  - 验证客户端凭证令牌查询 `publications`、`products`、`customers`、`discountNodes` 零 `ACCESS_DENIED`，取得 Online Store `ShopifyPublicationId`（`gid://shopify/Publication/219110736062`）并经变更集 `set-staging-publication-id` 写入 `orfate-test-services`（`UPDATE_COMPLETE`）。
- **测试运维栈部署与真实 Shopify Webhook 实投核验（2026-12-04 后续）**：
  - `infra/aws/operations.json` 通过 4 区 `cfn-lint`，创建 KMS 加密占位项 `orfate/test/ecs/backup` 并核对 ECR 备份镜像摘要 `sha256:9452c24d...`；变更集 `create-staging-operations-disabled`（`BackupScheduleState=DISABLED`、`StorefrontProbeUrl=""`）创建 11 个资源，`orfate-test-operations` 达到 `CREATE_COMPLETE`（`BackupTask:1`、`DailyBackupSchedule` 为 `DISABLED`，3 条 CloudWatch 告警就绪）。
  - 在开发店后台对测试商品 `Orfate Test Piece` 执行无损临时标签增删并确认复原，触发两次真实 `products/update` Webhook：`StorefrontLogs` 于 `09:03:11.448Z` 与 `09:03:36.132Z` 返回 `POST -> 200 OK`，`WorkerLogs` 同秒级触发任务消费，`08:48Z` 起双日志组均 0 `ERROR`。
- **GitHub Actions `test` 环境 OIDC 发布配置（2026-12-04 后续）**：
  - AWS 测试账号已创建 GitHub OIDC 提供商（`token.actions.githubusercontent.com`）与最小权限角色 `orfate-test-release`（信任策略锁定 `repo:CN521/Orfate:environment:test`，内联策略 `OrfateTestReleasePolicy` 限定测试 ECR / 服务栈 / 运维栈与测试 ECS 集群）。
  - GitHub 仓库 `CN521/Orfate` 已创建 `test` 环境并写入、回读核验全部 6 项 `ORFATE_AWS_*` 变量；合入受保护的 `main` 后可执行 `Orfate AWS release` 测试阶段流水线试跑。
- **开发店直连 AWS 端到端真实交易闭环（2026-12-04 后续）**：
  - 开发店与 AWS 测试 RDS 均对齐 `Orfate Test Piece`（`ORFATE-DEV-TEST-PIECE`）可售 1 件后，访客在前台 `Orfate v2.7.5` 加购、填写虚构测试地址并确认报价（USD 48.00 + USD 8.00 = USD 56.00），提交生成 `OF-69364DCF72E34E1A8D4B3E4F76B987BE`（HTTP 202），AWS Worker 自动生成真实 Shopify 草稿付款链接。
  - 用户在 Shopify Bogus Gateway 完成 USD 56.00 模拟支付后，Shopify 实投 `orders/paid` Webhook 至 AWS：前台结账页显示 `Payment received.` 并隐藏付款链接，访客查单（`POST /apps/orfate/v1/orders/lookup`）返回 HTTP 200 显示 `Paid` 与 `USD 56.00`；AWS 测试 RDS 确认订单为 `paid`（`gid://shopify/Order/8633988841662`、`paid_at=2026-12-04T10:12:59Z`、`has_payment_url=false`）、可售库存由 1 降为 0，`webhook_events` 累计 4 类 9 条全部 `processed`；临时 `orfate-test-seed` 环境已删除。
- **开发店售后附件、付款轮询恢复与受控延迟/超时验收（2026-12-04 后续）**：未发布的 `Orfate v2.7.5` 草稿主题开启售后，默认与专用页面模板复用表单。合成订单的 2 MiB 照片、12 MiB 视频和 16 MiB 混合附件已通过 App Proxy 提交，三件商品各回读到一条售后记录。16 MiB 样本首次中断，同键重试返回 200、耗时 24.51 秒。远端视频首开失败，重载后播放及拖动成功。Theme Check 为 0 错误、0 警告，定向 Playwright 8 项、本地售后集成 9 项通过。同日在 AWS 测试环境完成 V10c 付款轮询降级与恢复实测：隔离合成订单经 6 次自动轮询后呈现 `Check payment status`，离线中断触发失败 GET 且不重复下单，AWS 置为 `ready` 并恢复网络后手动点击即恢复 `Your payment link is ready. Continue to Shopify payment`；合成测试记录与临时私网 CloudShell `orfate-test-v10c-poll` 已清理删除。随后经用户批准以临时 Lambda + 公网 ALB 监听规则完成受控延迟配对实测：开发店 App Proxy 在 `0/5/15/30/45/55` 秒均返回 200，在 `65` 秒返回 504（`Request timed out`，直连公网 ALB 对照 `65` 秒仍返回 200），实证代理超时上限约 60 秒；测毕已拆除全部临时 AWS 资源并核对 `/latency-probe` 恢复 404、`/ping` 保持 200。[V10c 详情](F2-verification.md#上传与响应延迟)
- **发布与告警前置安全收敛（2026-12-04 后续）**：完成 Codex 复核指出的三项前置加固：① `infra/aws/foundation-prerequisites.json` 为 `StorageKey` 新增限定账号与区域的 CloudWatch KMS 加密授权，经变更集 `allow-cloudwatch-kms-sns` 原地更新 `orfate-test-foundation-prerequisites` 达到 `UPDATE_COMPLETE` 并回读验证（`RedisAuthSecret` 版本未变）；② 收敛 `orfate-test-release` OIDC 角色内联策略（移除 `iam:PutRolePolicy`、`ecs:RunTask` 限定测试迁移任务 + `ecs:cluster` 条件、`iam:PassRole` 按服务拆分），4 项 `aws iam simulate-principal-policy` 正反模拟全部符合预期；③ `infra/aws/release.py` 增加 `compact_template()`，自动以紧凑 JSON 传参（`services.json` 28,969 字节 < 51,200 字节上限）。六套模板四区 `cfn-lint`、`ruff` 与 9 项 `tests/test_aws_release.py` 全部通过。
- **首次 GitHub Actions CI 与 AWS `test` 环境 OIDC 自动发布验收（2026-12-04 晚）**：创建远端 `main` 并切为默认分支，将 GitHub `test` 环境 `deployment_branch_policy` 锁定为仅允许 `main`（策略 ID `69513975`；私有免费仓库的 `main` 分支保护接口返回 HTTP 403，正式上线前需升级 GitHub 计划以启用分支保护与 `production` 人工审批）。依次修复历史误报 `.gitleaksignore`（`03fdbfa`，0 真实凭据泄露）、`ci.yml` 容器启动瞬态 reset 重试 `--retry-all-errors`（`ee5ad5f`）、`orfate-test-release` 信任策略精确锁定 GitHub 不可变 ID `sub`（`repo:CN521@50309542/Orfate@1478791413:environment:test`）、`release.py` 透传现有栈级 `--tags`（`1311f7f`，10/10 单测通过）及最小权限补齐（EC2 只读校验、`orfate-test-*` ECS 打标、仅限 `BackupSchedulerRole-*` 的 `iam:PutRolePolicy`）。提交 `1311f7f` 触发 `Orfate CI`（Run `47364610718`）双作业全绿，随后 `Orfate AWS release`（Run `47365726702`）的 `verified-ci` 与 `test`（7m49s）端到端成功：推送新应用镜像 `sha256:fcb866e8...` 与备份镜像 `sha256:c1db328a...`、执行数据库迁移、滚动更新 `orfate-test-services`（5 个 ECS 服务稳定、3 个 ALB 目标组健康）并更新 `orfate-test-operations`；`production` 作业在第 1 步审批检查安全阻断、零生产接触。发布后 Windows 直连全 TLS 复测通过（`admin-test` 200/401、`intake-test` 200、`api-test` 404/403）。
- **边界与后续**：未改动生产环境。V10a/V10b/V10c 与测试环境 CI/CD 自动发布全部闭环；SNS 邮箱订阅、异地备份目标与演练、升级 GitHub 计划启用 `main` 分支保护及 `production` 审批人、以及正式生产部署留待后续确认。详见 [F2 法务、网络和灾备](F2-verification.md#法务网络和灾备) 与 [续班交接](AWS-staging-handoff.md#2026-12-04-codex-续班交接)。

- **2026-12-05 测试服务恢复**。变更集 `resume-staging-5-tasks-20261205052706` 达到 `UPDATE_COMPLETE`。五个 ECS 服务各为 `desired=1 / running=1 / pending=0`，五个任务及容器均 `HEALTHY`，三个 ALB 目标组各有一个健康目标。外部 TLS 冒烟通过：测试后台首页 200，未登录会话 401，录入 `/healthz` 200，公网未签名代理 403；Chrome 经 Shopify 开发店 App Proxy 访问 `/apps/orfate/v1/ping` 得到 `{"status":"ok"}`。产品经理独立账号体验和真实素材录入仍待验收。

- **2026-12-05 产品经理只读流程预演**。用户在已授权 Tailscale 的本机，用独立普通员工账号完成首次登录和两步验证。回读权限为 `module.products:read`、`module.inventory:read`、`module.orders:read`。浏览器打开测试商品详情、合成库存及已签收订单详情。商品和库存详情未显示可执行的写入操作，订单详情未提供打包、绑卡或发货操作，账号管理接口返回 `forbidden`。预演未提交业务写入，初始化密码用的临时私网 CloudShell 已删除。产品经理本人体验和真实素材录入另待验收。

- **2026-12-05 后台阶段 1 UI 与易用性升级上线（`c46f3c4`）**。对齐 `Orfate_店铺预览_v4.7.html` 暖米石色与矿物五行色系重构后台主题、分组导航（移除 9 项空占位入口）与工作台首页；彻底替换配件库与采购页全部裸 JSON 编辑器为中文结构化表单，在色号库提供色卡测色 3 步引导与一键领取录入令牌入口，修复 `super_admin` 默认缺少 `field.supplier`/`field.cost`/`field.margin` 导致供应商与新建采购单不显示的缺陷。经 `Orfate CI`（Run `47496516711`，全量 Postgres/Redis pytest + 双镜像全绿）与 `Orfate AWS release`（Run `47497063369`，`test` 阶段 7m54s 全绿、`production` 审批阻断）发布上线，应用镜像摘要更新为 `sha256:0b041d338783e93f9aab8f6d80078669e31bf4f84776ca18d8c1386bb157822a`、备份镜像 `sha256:b5135dad934ea96ec783f29078bbc5eeb6e7da8d56fa37526b0c70fc0016d765`；发布后全 TLS 冒烟确认新版前端产物 `/assets/index-8_0e9qOd.js` 与 `/assets/index-Bh7wvlDh.css` 生效，后台会话 401、录入 `/healthz` 200、公网未签名代理 403。同日经用户批准通过临时私网 CloudShell（`orfate-test-sample`，用毕已删除）为测试库写入天然石样例（4 标签、3 配件、3 规格、1 预设、1 示例供应商），并将 `Orfate Test Piece`（`id=1`）由 `attributeless=true` 转为有属性样品（`composition_id=1`，金 53.70% / 水 35.50% / 土 10.80%）。

- **2026-12-05 后台阶段 2 建品/传图/一键推 Shopify 上线（`803879a`）**。新增商品图片校验归一化与 S3 存储模块（`app/catalog/media.py`）、Shopify Admin GraphQL 双向商品/多规格/Staged Uploads 图片同步（`app/shopify/product_sync.py`、`product_upsert` 出站队列及 Webhook 按 `orfate.product_code` 自动关联去重），并在后台商品页提供「新建商品并推到 Shopify」与「编辑商品 / 传图」抽屉；同步优化 Shopify 状态差异提示（「与后台不一致」+ 中文草稿/上架态）及产品构成工作台的配件编码区分、空物料提示与保存禁用原因说明。前置通过 CloudShell 变更集 `grant-catalog-upload-s3-iam-v2`（`UPDATE_COMPLETE`，保留栈标签）为 `AdminRuntimeRole`/`WorkerRuntimeRole` 增补 `catalog-uploads/*` S3 与 KMS 最小权限；随后经 `Orfate CI`（Run `47501417714`，含 `tests/test_product_creation_sync.py`、四区 `cfn-lint` 与双镜像全绿）与 `Orfate AWS release`（Run `47502333408`，`test` 阶段 7m35s 全绿、`production` 审批阻断）上线测试环境，应用镜像更新为 `sha256:53db556af9f749f2e89ec0ba39ae4f84e50384a2804ed9e94cf324ab54a10358`、备份镜像 `sha256:5a0ca4b415a3c80daf122ffda34a38a612881afe8822a3ccdaf415cba6fdfc81`。发布后全 TLS 冒烟确认新版前端产物 `/assets/index-0qL54bH5.js` 生效，`/admin/v1/auth/session` 与 `/admin/v1/products/categories` 均返回预期 401，`intake-test /healthz` 200，`api-test /proxy/v1/ping` 403。真实端到端后台建品传图推 Shopify 开发店待用户实测。

- **2026-12-05 店铺前端主题阶段 3 `v4.7` 全部页面视觉、菜单栏与控件级 1:1 对齐（`bab16bc` → `381e1ac` → `9257781` → `79653b4` → `06c8a4e` → `6d41048`）**。严格对照 `Orfate_店铺预览_v4.7.html`（完整保留 36 组 `design_baseline.json` 变量），补齐首期全部页面结构、导航与控件交互：Songmont 式纯文字顶部导航（含方案 B 二期轻提示入口，深炭色测算页自动切换深炭顶栏）、分组式左侧抽屉菜单、四列品牌页脚、全局底部 Toast、84svh 主视觉左右箭标、商品列表 4 格 `modebar` + 双行 inline 筛选/五行矿物胶囊/排序/视图切换/4:5 竖图卡片与无匹配空态引导、深炭色测算画布（Step 1 双按钮、Step 2 公历/农历 4 下拉 + `src/pages/lunar.ts` 1900–2100 农历转公历含闰月、3 下拉时间、可搜索城市组合框、3 按钮性别条、抗 CSP 下拉箭标与高对比弹窗修复）、结果页五列用喜神矿物卡、商品详情 2 列版式与实底加购、我的主页未登录居中引导与已登录左侧 Tab 工作台 + 矿物进度条、暗底 5 分类 Tab FAQ、双列查验作品页与默认页面模板回退。本地全量复测全绿：Theme Check 0 错误 0 警告、`design-audit.mjs` 36 组 1,527 项全过、单元测试 4/4、Playwright 31/31 全过；精准推送至开发店草稿 `#160807059646`（保留原开关，未动 `Horizon`）。

- **2026-12-06 开发店全站零 404、全五行测试商品上线与 AWS 告警闭环（`6a9e601`）**。在开发店补齐全部缺失可见页面（`about` 设为可见，新增 `how-it-works`、`our-world`、`faq`、`verify`、`wishlist`、`my-pieces` 与 `Journal` 博客首篇文章）；发布并授权 `Orfate Dev` 新版本 `orfate-dev-12`（ID `1281575190529`，2026-12-07 GraphQL 只读回读实授 21 项展开权限 / OAuth 12 项最小权限，新增 `read_files`、`write_files`、`write_products`、`write_inventory`）；上传 4 张天然石样图至测试私有 S3 `catalog-uploads/` 并经真实 ECS Worker 同步上架 4 款多规格五行手串（木 `ORF-DEMO-WOOD-01`、火 `ORF-DEMO-FIRE-01`、土 `ORF-DEMO-EARTH-01`、水 `ORF-DEMO-WATER-01`），与既有金/水测试品 `ORFATE-DEV-TEST-PIECE` 共同在开发店达到 5/5 `ACTIVE`；同步修复 `app/shopify/product_sync.py` 异步媒体转码镜像回退（`6a9e601`，CI Run `47603700835` 全绿，Release Run `47604247008` `test` 阶段 8m2s 全绿、`production` 审批阻断，发布后全 TLS 冒烟通过）；临时私网 CloudShell 均已删除清零。同日完成测试环境 `Urgent` / `Important` 两个 KMS 加密 SNS 主题的邮件订阅确认与可控测试告警实投（`MessageId` `8f4ab80f-ffb4-54d2-b157-db8122a99f1f` / `7ce2a5a7-4f98-5475-96b3-c6299285695b`），核对 3 条 CloudWatch 告警绑定一致（`PublicErrorRate` `OK`、`BackupFailureAlarm` `OK`、`BackupMissingAlarm` 预期 `ALARM`）。

- **2026-12-06 测试环境 Backblaze B2 异地加密备份上线与离线恢复演练闭环**。本机生成离线 `age` 密钥对（私钥仅留本机，不上传 AWS）；在测试 RDS 初始化最小权限 `role_backup` / `role_backup_report` 并写入 `orfate/test/ecs/backup`（临时私网 CloudShell `orfate-test-backup-init` 用毕删除清零）；配置 Backblaze B2 `us-east-005` `COMPLIANCE` 对象锁私有加密桶 `orfate-test-offsite-backup` 及单桶密钥。手动运行 ECS `BackupTask`（任务 `2cc75c7487b24042b30ff24090673287`）退出码 `0`、`backup_success`，CloudWatch 记入 `BackupSucceeded = 1.0`；Backblaze B2 实查 7 个 `COMPLIANCE` 锁定 + SHA-256 密文对象（DB `database/daily/2026-12-06/042132.dump.age` 29.26 MB 保留至 `2027-01-05`，5 个媒体对象与 `manifest.age` 保留至 `2028-12-05`）；变更集 `enable-staging-backup-schedule` 开启 `BackupScheduleState=ENABLED`（`UPDATE_COMPLETE`）。随后在本机通过 `infra/aws/pull_backup.py` 拉取并校验密文摘要与对象锁，以离线私钥在隔离 `postgres:16-alpine` 容器完成内存解密（`0.222s`）与 `pg_restore --no-owner --exit-on-error --single-transaction`（`2.254s`），核对 `alembic_version=0029`、`products=6`（含 5 款五行手串）、`readings=3`、`guest_readings=1`、`orders=3`、`media_files=4` 及解密媒体清单 5 条记录无误，临时容器与密文已清理。[完整演练记录](Recovery-drill.md#测试环境异地加密备份与离线恢复实测2026-12-06)

- **2026-12-06 AWS 测试环境 F4 实地回退与滚回演练通过**。核对 RDS 自动备份与连续 PITR 恢复窗口（`LatestRestorableTime = 2026-12-06 04:32:23Z`，2 份自动快照 `available`）后，经 CloudFormation 变更集（`f4-drill-rollback-services-803879a` / `f4-drill-rollback-ops-803879a`）将运行中的 5 个 ECS 服务与 `BackupTask` 从 `6a9e601` 真实回退至上一版 `803879a`（总耗时 **`197.13 秒`**，5/5 服务 `HEALTHY`、3/3 ALB 目标组 `healthy`、`BackupScheduleState=ENABLED` 保持不变），Windows 全 TLS 端到端探活全通过（`admin` 200/401、`intake` 200、`api` 404/403）；随后经变更集（`f4-drill-rollforward-services-6a9e601` / `f4-drill-rollforward-ops-6a9e601`）平滑滚回 `6a9e601`（总耗时 **`197.29 秒`**，5/5 服务与 3/3 ALB 目标组恢复健康，全 TLS 探活全通过）。[完整演练记录](F4-rollback.md#aws-测试环境实地回退演练记录2026-12-06)

- **2026-12-06 AWS 测试环境 F1 只读总检（`tools/preflight`）与误报修复**。从真实测试环境采集公网 ALB 监听规则/安全组、7 组 Secrets Manager 版本与 ECS 注入元数据、Backblaze B2 `COMPLIANCE` 对象锁元数据、7 项公网边界探活（`/`、`/admin/v1`、`/intake/v1`、`/healthz`、`/openapi.json` 均为 `404`；未签名 `/proxy/v1/me` `403`、`POST /webhooks/shopify` `401`）、CI Run `47610355664` `gitleaks` 0 发现与候选 `orfate.css`（36 组合 1,527 项）执行 `python -m tools.preflight --environment staging`。演练发现 `tools/preflight/evidence.py` 的敏感变量名正则将 `infra/aws/services.json` 中合法的非敏感 KMS 资源标识 `ORFATE_ADMIN_DATA_KEY_ARN` 误判为明文密钥，已增补精确白名单 `NON_SECRET_ENV_NAMES` 与单测回归（`tests/test_preflight.py` 通过）。修正后 6/8 非库项全部 **`pass`**（`security.public_routes`、`security.perimeter`、`security.secrets`、`security.repository_scan`、`backup.object_lock`、`design.variables`），其余 2 项真实反映测试环境与生产口径差异（`database_pitr_days=1` vs 生产 14 天、`restore_drill` 隔离服务启动与密文读取留待生产演练），9 项 `role_readonly` 报表库项留待生产只读副本核验。同日核实 `StorefrontProbeUrl` 因 Shopify 开发店强制密码门（未登录返回 `302 → /password`）且公网 ALB 按白名单拒绝 `/healthz`（`404`），测试环境按设计保持留空、生产无密码开放后启用。

- **2026-12-06 测试环境 DeepSeek AI 流式测算解读实测上线与全告警转绿（`7b79e99` → `e0cd63d`）**。实现 OpenAI 兼容流式适配器 `OpenAIProvider`（`app/reading_ai/provider.py`，强制 HTTPS 与错误脱敏）、Alembic 迁移 `0030`（扩展 `ai_copy_versions.provider` 约束支持 `openai`）、`workflow.py` / `ai_routes.py` 接入与 `infra/aws/services.json` 默认关闭的 `ReadingAiEnabled` / `ReadingAiBaseUrl` / `ORFATE_AI_API_KEY` 接线；经 `Orfate CI`（Run `47611815812` 全绿）及 `Orfate AWS release`（Run `47612373217`，`test` 阶段 8m1s 成功）部署至测试环境。在 Secrets Manager `orfate/test/ecs/worker` 配置 `ORFATE_AI_API_KEY` 后，经变更集 `enable-staging-reading-ai-deepseek` 开启 `ReadingAiEnabled=true` 与 `ReadingAiBaseUrl=https://api.deepseek.com/v1`（5 服务与 3 组 ALB 目标健康；同刻核对 `BackupFailureAlarm`、`BackupMissingAlarm`、`PublicErrorRate` 全部 3 条 CloudWatch 告警均为 `OK`），并激活 `ai_copy_versions`（`id=2`、`provider=openai`、`model=deepseek-chat`）。随后实测英文流式生成（`reading_id=a255634d-6f5b-43e4-bce9-84f7d63a5b0a`，21 段 / 1,189 字符至 `ready`、`23.12s`，`inputs_enc` 完结清空、`input_fields` 仅含 14 项无 PII 字段，50ms 受控超时触发 `TimeoutError`）；接着完成中英文双语 AI 解读改造（`e0cd63d`，CI Run `47615466692`、Release Run `47615915694`，草稿主题 `#160807059646` 同步更新），实测 `/zh` 简体中文流式生成（`reading_id=7b317b58-12f6-46c3-8589-35e242b88a3f`，15 段 / 367 字至 `ready`、`16.72s`），并支持已有测算切语言按需生成缓存。

- **2026-12-06 中文 Shopify Handle 卡片过滤与列表首屏闪烁修复（`1617e2f`）**。放宽 `app/storefront/catalog_data.py` 的 `SHOPIFY_HANDLE` 校验以支持含中文的 Shopify Unicode handle（同时继续严格阻断路径穿越、斜杠、查询/锚点分隔符与控制字符，同步覆盖 `bag_store.py` 购物袋链接），并在 `collection.liquid` / `collection.ts` 启用首屏 `data-catalog-loading`（配 `<noscript>` 无脚本回退）与右上角计数同步。经 `Orfate CI`（Run `47617928365`）、`Orfate Storefront CI`（Run `47617928363`）、Theme Check（81 文件 0 报错/0 警告）及 `Orfate AWS release`（Run `47618492043`）上线测试环境并精准推送草稿主题 `#160807059646`，线上实测 `GET /proxy/v1/listing?mode=all_attributed` 与 `POST /proxy/v1/products/cards` 完整返回全部 5 款五行手串（木/火/土/金/水，图、价、库存齐全且无闪烁）。

- **2026-12-06 后台 AI 管理页升级、F1 9 项数据库总检、旧孤儿商品归档与 Shopify 合规 Webhook 上线（`e04e70a` → `00950a1`）**。① 升级后台 [ReadingAI.tsx](../frontend/admin/src/ReadingAI.tsx) 与 [ai_routes.py](../app/admin/ai_routes.py)：支持在「系统 → AI 接口与提示词版本」选择 `OpenAI 兼容接口`、新增/切换 `deepseek-chat` 等模型版本（模型名放宽至 128 字符支持 `/` 与 `:`）、显示近期调用回落率、支持中英文失败解读分别重试。② 在测试 RDS 经只读事务（`REPEATABLE READ READ ONLY`）跑完 `F1` 全部 9 项数据库检查：7/9 全过（`configuration.database`、`configuration.approvals`、`catalog.composition`、`catalog.element_coverage` 木1/火1/土1/金1/水1、`catalog.piece_batches`、`security.database_roles` 5 角色 + 4 账本触发器、`backup.latest`），其余 2 项仅反映 12-04 V10c 合成售后测试数据（真实订单留存 0 缺项）。③ 归档开发店 2 件早期未入库孤儿测试品（`Stone Study · Dev Sample` `9184825016510` 与 `Ember Study · Dev Sample` `9184830685374`），开发店精确保持 5 款五行手串 `ACTIVE`。④ 实现 Shopify 隐私合规三项 Webhook（`customers/data_request`、`customers/redact`、`shop/redact`）：严格 HMAC 验签、无 PII GID 入库、幂等去重告警及 `customers/redact` 营销同意撤销（3/3 单测通过）。经 `Orfate CI`（Run `47622556579`）与 `Orfate AWS release`（Run `47623060826`，`test` 7m32s 成功、`production` 审批阻断）上线测试环境，发布后全 TLS 冒烟全通过。

- **2026-12-06 中文 `/zh` 真实浏览器全链路验收、F2 补充 02 与查验入口核查**。① 真实浏览器在开发店草稿 `#160807059646` 走通中文全链路（0 Orfate 控制台错误）：`/zh/collections/all` 精确显示 5 款五行手串（计数 `5`、5/5 图片加载 200、桌面 `1144px` 与 200% 缩放等效 `720px` 均零横向溢出）；`/zh/pages/reading` 打开已有档案（`8ce933e7-245d-4f14-bedc-b16eb4d4ad8b`）经 `GET .../text?lang=zh` 自动按需触发 DeepSeek 简体中文流式生成并完结；点「查看本次测算推荐的饰品」按火/土匹配推荐 3 款；点进中文 handle 详情页「赤光」红玛瑙手串（`$118.00`、`8mm`/`10mm`、`ORF-BR-FI-001-08`）加购（`POST /cart` 200）、核对购物袋抽屉链接与 `/zh/pages/checkout` 结账入口后清空恢复空袋。② 确认 `https://admin-test.zhonghaohao.win/` 线上已下发新版 `ReadingAI-7m5ZR_Dj.js`（含 `OpenAI` 选项与回落率）。③ 直连开发店实测通过 F2 补充 02（`inventorySetQuantities` 过期 `changeFromQuantity` 报 `CHANGE_FROM_QUANTITY_STALE` 拒覆盖、同 `@idempotent` 键重放不重复叠加并恢复原库存 `5`）。④ 实测 `POST /proxy/v1/verify` 返回 `503 service_paused`，定位为 `infra/aws/services.json` 的 `StorefrontTask` 尚未接线 `ORFATE_STOREFRONT_VERIFY_ENABLED` 与 `ORFATE_LOCAL_PIECE_LOOKUP_KEY`，随即启动补齐与上线实测。

- **2026-12-06 实体作品卡查验 `/proxy/v1/verify` 与私有实拍图 `/proxy/v1/verify/photo` 全链路闭环（`e6fb2de` → `79aa4d9`）**。① 在 [services.json](../infra/aws/services.json) 新增默认关闭参数 `StorefrontVerifyEnabled` 与条件 `StorefrontVerify`（`StorefrontTask` 注入 `ORFATE_STOREFRONT_VERIFY_ENABLED`，`StorefrontTask` 与 `AdminTask` 共注 32 字节共享密钥 `ORFATE_LOCAL_PIECE_LOOKUP_KEY`），同步新增最小权限只读角色 `StorefrontRuntimeRole`（仅允许 `s3:GetObject` 读取 `intake/piece-photos/*` 与 KMS `kms:Decrypt`）及 `ORFATE_INTAKE_MEDIA_BUCKET`（`tests/test_aws_release.py` 11/11 通过、4 区 `cfn-lint` 0 问题、压缩模板 `32,071` 字节），并为 OIDC 角色 `orfate-test-release` 增补 `StorefrontRuntimeRole-*` 的 `iam:PassRole` 授权；经 `Orfate CI`（Run `47624968396`、`47638864488`）、变更集 `enable-staging-piece-verify` / `grant-storefront-piece-photo-iam` 及 `Orfate AWS release`（Run `47625361072`、`47640111157`）验证上线（5/5 ECS、3/3 ALB 全健康）。② 正/反/实拍图/清理实测全通过：无效编号 `OF-999999` 与错码均返回同形 `404 verify_failed`（零存在性泄漏）；临时挂接 `ORF-DEMO-FIRE-01` 的合成作品经小写/空格/`0→o` 容错归一化返回 `200`；进一步上传 KMS 加密临时实拍图至 `intake/piece-photos/*` 后，`POST /proxy/v1/verify` 返回 80 字符加密 `piece_photo` `ticket`，`GET /proxy/v1/verify/photo?ticket=...` 返回 `200 image/jpeg`（`Cache-Control: private, no-store`、`Referrer-Policy: no-referrer`、`X-Content-Type-Options: nosniff`、SHA-256 逐字节一致），篡改 `ticket` 返回 `404`，测毕 S3 与数据库硬删归零（`remaining=0`）。③ 真实浏览器打开 `/zh/pages/verify?preview_theme_id=160807059646`（0 Orfate 控制台报错），非法校验码由前端 Luhn-mod-32 拦截，合法校验码请求 `/apps/orfate/v1/verify` 返回 `404` 并展示中文提示「验证失败，请检查刻印编号和卡片验证码。」。

- **2026-12-06 后台传图建品推 Shopify 实测、回滚残留退役与开发店中文译文导入**。① **阶段 2 后台建品传图推 Shopify 线上闭环**：经真实 `AdminTask`（`AdminRuntimeRole`）调用 `normalize_product_image` / `store_product_image` 写入私有 KMS 加密 S3（`catalog-uploads/10403d4822fe4f44bae946e1eaf54f69.jpg`）、创建临时商品 `ORF-ADMIN-E2E-01`（`pid=61`、`mid=7`、SKU `ORF-E2E-SMK-01`、USD 88.00）并入队派发 Celery；线上 ECS `WorkerService` 自动完成 Shopify Staged Uploads 与建品（`gid://shopify/Product/9196571787454`、`status=DRAFT`、Shopify CDN 媒体 `READY`）；测毕彻底删除 Shopify 临时品、S3 临时图与 RDS 临时记录（`DB_CLEANUP_REMAINING=0`），开发店保持精确 5 款活跃手串。② **AWS 历史回滚残留清理**：核验对象与镜像为 0 后安全退役 `orfate-test-foundation` 与 `orfate-test-foundation-v2` 两个 `ROLLBACK_COMPLETE` 栈及各自残留的空 S3 桶与空 ECR 仓库。③ **开发店简体中文译文导入**：经 Shopify 后台「设置 → 语言 → 导入」分两批导入 `zh-CN` 译文（`PRODUCT` 9 条覆盖 5 款活跃手串标题与描述 + `PAGE` 19 条覆盖 16 个可见内页标题与 `About`/`How it works`/`World of Orfate` 正文，0 格式错误），前台实测 `/zh/collections/all` 展示纯中文手串标题，`/zh/pages/about`（`关于 Orfate`）、`/zh/pages/how-it-works`（`如何运作`）与 `/zh/pages/our-world`（`Orfate 世界`）均呈现完整简体中文标题与正文。

- **2026-12-07 工单 04 收口：`0031` 发布上线、Shopify 21 项权限回读、`0031` B2 5/5 恢复演练与统一 17 项 F1 预检（`804e315`）**。① 将工单 03 成果 `804e315` 合并至 `main`，经 `Orfate CI`（Run `47673035720`，205/205 `pytest` + `gitleaks` 0 发现 + 双镜像全绿）及 `Orfate AWS release`（Run `47725190537`，`test` 阶段 8m3s 成功，升级至 `0031` 并拉起 5/5 ECS 与 3/3 ALB；`production` 审批阻断）上线测试环境；公网 7 项与 Tailscale 私网 6 项探活全过（`/admin/v1/customers`、`/admin/v1/sales/orders`、`/admin/v1/system/settings` 均正确受鉴权保护返回 `401`）。② 只读调用 Shopify Admin GraphQL（`2026-10`）回读 `Orfate Dev`（`gid://shopify/AppInstallation/738448179390`）：精确确认 `currentAppInstallation.accessScopes` 为 **21 项**（9 项 `write_*` + 9 项自动伴生 `read_*` + 3 项只读），OAuth 最小去重为 12 项，6 条业务 Webhook 全部指向 `https://api-test.zhonghaohao.win/webhooks/shopify`，彻底消弭 `17` vs `21` 历史口径差异。③ 手动触发 `BackupTask`（`3d127e3aa2464020a50384b4e589bca1`，`exitCode=0`）生成 `0031` `COMPLIANCE` 归档 `database/daily/2026-12-07/010445.dump.age`，在本机隔离 PostgreSQL 16 + Redis 完成 5/5 恢复演练（内存解密+建库 `0.42s`、核验 `0031` 与 `points_ledger` 四角色 `SELECT`、解密 `readings.result_enc` 成功、5 进程启动 `9.26s`、冒烟全过、总 RTO **`37.661s`**），详见 [恢复演练记录](Recovery-drill.md#测试环境-0031-异地备份与-55-隔离全链路恢复实测2026-12-07工单-04)。④ 针对同一候选提交 `804e315` 跑完统一 17 项 F1 只读预检：**14 pass / 3 fail / 0 unverified**（8 项非库中 7/8 `pass`，含 `security.secrets`、`backup.object_lock`、`backup.recovery_drill`、`design.variables` 36 组 1,527 项，仅 `configuration.runtime` 真实反映测试库 `database_pitr_days=1` vs 生产 14 天；9 项 `role_readonly` 数据库检查 7/9 `pass`，含 `security.database_roles` 0 问题验证 `0031`，其余 2 项精确定位到 12-04 合成测试记录：`catalog.piece_numbering` 3 条 `V10C-QA-20261204-1..3` 及 `retention.orders` 1 条 `OF-CA9035AB59734C168362736995DB2DC3`，其余 2 笔真实测试单留存 0 缺项）。验毕后将 staging 5 个 ECS 缩回 `0/0`（`ActivateServices=false`）。

- **2026-12-07 工单 05（T1.1/T1.2 同事接入）、工单 06/07 收口、D30 全球地点库与 staging 全链路 8/8 实测（`4c2f038` → `4d2c10d` → `2dba109`）**。① **工单 06（`4c2f038`）与后台性能加速（`4d2c10d`）**：落地真实 HTTPS `KlaviyoHttpTransport` + 15 分钟 `sync_klaviyo_suppressions` 定时回写 `consents` + 迁移 `0032` + 默认关闭的 `KlaviyoOutreachEnabled` AWS 接线 + 店铺原生 Shopify Inbox 组件（`Orfate CI` Run `47740318830`、`Orfate Storefront CI` Run `47740318828`、`Orfate AWS release` Run `47743765440` 全绿）；为管理端 `/assets` 启用独立 `GZipMiddleware` 与 1 年 `immutable` 缓存（`/admin/v1/*` 维持不压缩与 `no-store` 零 BREACH 风险），主包传输从 `902,918` 字节降至 `285,135` 字节（`-68.4%`）。② **T1.1 & T1.2 同事接入验收通过**：同事 `yunpeng` 加入 `cn521.github` Tailnet（最小权限 ACL 仅放行私网 `TCP 443` + VPC DNS `53`，Policy Tests 拒绝 `22`/`5432`），本机直连验证 `https://intake-test.zhonghaohao.win/healthz` 与 `https://admin-test.zhonghaohao.win/` 通过；通过独立员工账号 `yunpeng` 完成离线 Argon2 密码初始化、首登两步验证与最小权限隔离验证（T1.3 真实色卡 RAW 实拍延后排期）。③ **工单 07（`v4.7` 视觉与无障碍验收）**：修复 `visual-acceptance.mjs` 的 5 个 `v4.7` 页面路由映射后，完成 `4d2c10d` 全量验收（设计变量 36 组 `1,527/1,527` 全过、29 模板 `264` 张截图 0 溢出、34 路由 `720 CSS px / DPR 2` 200% 等效视口 0 溢出、88 次 axe 扫描 0 违规、107/107 动效及深色 40×40 中心像素全等、26 个前端产物 0 禁用字段；原生浏览器 200% 缩放、设计签字及 iOS/Android 真机 Instagram/TikTok 内置浏览器验证仍待单独留证），报告归档于 [WO07-VISUAL-ACCESSIBILITY-REPORT.md](WO07-VISUAL-ACCESSIBILITY-REPORT.md)。④ **D30 全球地点与运维提醒（`2dba109`）及 staging 8/8 线上实测全绿**：在 staging 实测中发现并修复 `settings_routes.py` 误查原始 `change_history` 表导致的 `role_admin` 权限报错（改为读取 `admin_change_audit` 视图）；将 `/proxy/v1/places` 升级为内置 194 个全球城市/区县与全校验 IANA 时区库（`app/storefront/places_data.py`，含中英文别名与前缀排序、零外部位置外泄）；新增每日 `check_operational_reminders` 定时告警任务。经 `Orfate CI`（Run `47760304242`）、`Orfate Storefront CI`（Run `47760304374`）及 `Orfate AWS release`（Run `47761117723`，`test` 7m52s 通过，`production` 审批拦截）部署至 staging `AdminTask:21` 后，通过一次性隔离 Fargate 实测任务（`6b050b90846c43fdbe37c380ad0fdede`，`exitCode=0`）一次性全部通过 8/8 项：工单 03 销售汇总（0 利润/毛利字段）、客户字段组脱敏（0 敏感键泄漏）、系统受控参数切换/回滚与审计、`delete_customer_account` 删户清 PII 留单、裁决 07 3 位超管锁定审批（拒自批→冷静期→第三超管加急）、双超管冻结/解冻第三超管、紧急停机（写入阻断 `service_paused`、读取 200、超管批准解除恢复）及 D30 194 地点库与运维提醒调度；测毕清零合成数据并核对 `emergency_stop=False`（`6cc7f9ff6f1b44318ff5b7ac650e588c`，`exitCode=0`）。

- **2026-12-07 工单 06 E-2：开发店未发布草稿 `#160807059646` 原生 Shopify Inbox 实测通过**。执行 `npm run build && npm run check && npm test`（Theme Check 0 报错/0 警告、Node 单测 4/4 通过）后，使用 `shopify theme push --theme 160807059646 --nodelete --only config/settings_schema.json --only sections/footer.liquid --only sections/product.liquid --only "assets/*.js"` 精准推送工单 06 客服改动至开发店 `orfate-dev-bpug5ck1.myshopify.com` 未发布草稿 `Orfate v2.7.5`（`#160807059646`），只读核验已发布主题 `Horizon`（`#160759316670`，`live`）零改动。在草稿编辑器启用官方 Shopify Inbox App Embed（`shopify://apps/inbox/blocks/chat/841fc607-4181-4ad1-842d-e24d7f8bad6b`，只读拉取 `config/settings_data.json` 核实 `disabled=false` 与 `orfate_shopify_inbox_enabled=true`）后，于预览页（`?preview_theme_id=160807059646`）验证页脚/商品页客服入口可唤起原生 Shopify Inbox 浮窗、发送消息并进入 Shopify Inbox 人工收件箱回复；`frontend/storefront/src/support.ts` 确认仅执行原生按钮触发与 FAQ 回落，零出生/测算 PII 传递。实测同步记录开发店后台官方提示“Inbox 与市场驱动型发货不兼容”（Shopify Inbox 挂在销售渠道下），留供正式店发货与市场设置上线前复核。

- **2026-12-07 工单 06 E-3：AWS staging + 独立 Klaviyo 测试账号全链路实网实测通过并完成清理回退**。经用户单独批准并通过本地盲输脚本将独立 Klaviyo 测试账号最小权限 Private API Key（仅 `Events`/`Profiles`/`Subscriptions`）加密写入 `orfate/test/ecs/worker:ORFATE_KLAVIYO_API_KEY`（全程未入聊天、日志或 Git）后，在 AWS 测试账号 `045878926067`（`us-east-1`）通过变更集 `e3-enable-klaviyo-1796632487` 临时开启 `KlaviyoOutreachEnabled=true`（`UPDATE_COMPLETE`）。开启期间实测公网 ALB 严格仅 2 路径（`GET /webhooks/klaviyo` `404`、`GET /admin/v1` `404`、`GET /healthz` `404`、`GET /proxy/v1/me` `403`、`POST /webhooks/shopify` `401`）。随后在真实 `WorkerTask:24`（`56ce3723ce5d40e6a8ca5ca9e5bb0afd`，`exitCode=0`）使用合成测试邮箱 `cus_e3_1796632482`（`example.com`）跑通全部 4 步：① `reminders.deliver` 经真实 `https://a.klaviyo.com/api` 完成 `profile-import`（规范 ID `01M97TH1...`）与 `events`（`Orfate Element Changes`，载荷仅含 `changes` 与 `https://orfate-dev-bpug5ck1.myshopify.com/...` 签名偏好链接，解密核验 `forbidden_hits=0` 零出生/评分 PII）；② 调用 `profile-suppression-bulk-create-jobs` 在 Klaviyo 侧执行退订抑制并回读确认生效；③ 执行真实 `reminders.sync_suppressions`（与 15 分钟 `klaviyo-suppression-poll` 任务同逻辑），成功拉取抑制并写入 `klaviyo_unsubscribe_receipts`、回写 `consents`（`granted=false, source=klaviyo_suppression_poll`）；④ 再次对该合成用户触发有效元素变化提醒，确认被取消跳过（`step_d_second_deliver=0`、`rem2_status=cancelled`、`total_sent_logs=1`）。测毕立即执行 `MigrationTask` 清理全部合成库记录（`50820e3aef4342db8cde91bd518a86f7`，`remaining=0`），经变更集 `e3-disable-klaviyo-1796632872` 将 `KlaviyoOutreachEnabled` 恢复为 `false`（`UPDATE_COMPLETE`），并从 Secrets Manager 移除临时 `ORFATE_KLAVIYO_API_KEY`。

## 本地首期推荐规则验收（2026-12-07）

按 [首期推荐规则验收工单](FIRST-RELEASE-RECOMMENDATION-WORK-ORDER.md)（依据卷 2 §6.4、卷 5 §4.12、卷 6 §5 及裁决 06 方案 A），于 2026-12-07 在本机一次性隔离 **PostgreSQL 16.16 (Homebrew)** + **Redis**（Alembic 迁移至 `0032`，固定时钟 `2026-12-07T12:00:00Z`）针对候选提交 **`7b2dd20`** 完成全三步本地验收，零缺陷，原始脱敏 JSON 证据位于本地 `intake/workspace/f3/first-release-recommendation-acceptance.json`：

1. **步骤 1｜默认配置核对（项目默认数据 vs 测试合成规则严格区分）**：
   - 在空库执行 `tools/bootstrap_db_roles.sql` 与 `alembic upgrade head`（版本 `0032`）后回读 `merch_rules`：**`0` 行**；另在独立库执行 `tools/seed_catalog_preview.py`（写入 6 款预览商品）后回读 `merch_rules`：仍为 **`0` 行**（项目当前无默认预置规则行；空表时 `app/storefront/catalog_data.py:rules()` 返回 `[]` 且不告警，`catalog_order.py:system_key()` 自动按“有货优先 → 新品 → 作品编码”排序）。
   - 权限与维度边界：`role_storefront` 仅对 `merch_rules` 持有 `SELECT` 权限；[`app/storefront/catalog_order.py`](../app/storefront/catalog_order.py) 允许维度白名单固定为 `DIMENSIONS = {"sales", "new", "featured", "pinned"}`，**首期利润率维度不可用于排序**。
2. **步骤 2｜合成目录走店铺真实 `/proxy/v1/listing` 入口（固定时钟，14 款合成商品）**：
   - **默认空规则（`merch_rules = []`）**：
     - 预期与实际 `recommended` 完全一致：`[P-FIT-HIGH-SOLD, P-TIE-B-NEW-PLAIN, P-TIE-C-MID-FEATURED, P-TIE-D-SAME-TIME-A, P-TIE-D-SAME-TIME-Z, P-TIE-A-OLD-SALES, P-TIE-E-SOLD-PINNED]`（高符合度售罄款 `P-FIT-HIGH-SOLD` 居首不跨组；同符合度内有货在先、售罄 `P-TIE-E-SOLD-PINNED` 居末；同上架时间刻意先插 `Z` 后插 `A`，返回仍严格 `A` 在 `Z` 前）。
     - `attributeless`：`[P-NEUTRAL-NEW, P-NEUTRAL-OLD]`；`unmatched`：`[P-ZERO-NEW-STOCK, P-ZERO-OLD-STOCK, P-ZERO-SOLD-NEW, P-EXCL-2-LOW-JI, P-EXCL-1-HIGH-JI]`（零符合在前、排除在后且维持引擎顺序）。
   - **合法合成权重 A（`sales = 10`）**：
     - `recommended` 组内变化为 `[P-FIT-HIGH-SOLD, P-TIE-A-OLD-SALES, P-TIE-B-NEW-PLAIN, P-TIE-C-MID-FEATURED, P-TIE-D-SAME-TIME-A, P-TIE-D-SAME-TIME-Z, P-TIE-E-SOLD-PINNED]`；`unmatched` 零符合区 `P-ZERO-OLD-STOCK`（8 单）升至 `P-ZERO-NEW-STOCK` 之前，排除区维持 `[P-EXCL-2-LOW-JI, P-EXCL-1-HIGH-JI]`；**三区分区成员集合 100% 不变**。
   - **合法合成权重 B（`featured = 10, new = 1`）**：
     - `recommended` 组内变化为 `[P-FIT-HIGH-SOLD, P-TIE-C-MID-FEATURED, P-TIE-B-NEW-PLAIN, P-TIE-D-SAME-TIME-A, P-TIE-D-SAME-TIME-Z, P-TIE-A-OLD-SALES, P-TIE-E-SOLD-PINNED]`；**三区分区成员集合 100% 不变**，排除区维持 `[P-EXCL-2-LOW-JI, P-EXCL-1-HIGH-JI]`。
   - **补充核验**：`no_recommendation = true` 档案返回 `recommended=[]`、`unmatched=[]`、`attributeless=[P-NEUTRAL-NEW, P-NEUTRAL-OLD]`；`in_stock=true` 与 `materials=Quartz` 筛选结果均为未筛选序列的严格保序子序列；相同输入连续请求 3 次响应逐字节全等；顾客响应零泄漏禁用字段（`fit`/`score`/`composition`/`natal_demand`/`margin`/`cost`/`weight` 均 0 出现）。
3. **步骤 3｜异常回落与告警验证**：
   - **无规则**：按“有货 → 新品 → 作品编码”排序，`alerts` 表 `storefront_catalog_*` 为 **0 条**。
   - **不可用规则（依次注入 `profit_margin=10`、`unknown_dim=5`、`sales=-5`）**：全部被 `usable_rules()` 拒绝，排序 100% 精确回落至“有货 → 新品 → 作品编码”（与空规则逐项一致），匹配层保持 `HTTP 200` 可用，且在 `public.alerts` 写入并去重 1 条 `open` / `important` 告警：`type='storefront_catalog_merch_rules'`，`content='Unrecognized catalog rules. Using stock and recency.'`。
   - **坏构成作品（新增 `P-BAD-COMP`，五行合计 `90 != 100`）**：`P-BAD-COMP` 彻底退出所有分区，其余 14 款商品分区与排序 100% 不受影响，且在 `public.alerts` 写入 `open` / `important` 告警：`type='storefront_catalog_composition'`，`content='Invalid composition for P-BAD-COMP'`。
4. **可复跑命令（11 / 11 通过，1.15s）**：
   - 在已配置 `ORFATE_TEST_POSTGRES_PORT` 与 `ORFATE_TEST_REDIS_PORT` 的一次性隔离 PostgreSQL 16 + Redis 环境下执行：
     `python -m pytest -v tests/test_catalog_order.py tests/test_reading_workflow.py tests/test_first_release_recommendation_rules.py`
5. **尚需在目标实际环境（staging／生产）核验的只读项目（保留待验证）**：
   - 目标库只读回读 `merch_rules` 当前实际生效行，确认首期是否保持空表回落或已配置合法首期初始权重且不含利润率维度：
     `SELECT id, dimension, weight, starts_at, ends_at, status, deleted_at FROM merch_rules ORDER BY id;`
   - 目标库只读核查是否存在未关闭的目录排序／构成告警：
     `SELECT id, type, severity, content, status, created_at FROM alerts WHERE type IN ('storefront_catalog_merch_rules','storefront_catalog_composition') AND status='open' ORDER BY id DESC LIMIT 20;`
   - 正式目录（含售罄、无属性商品）上架后，以只读方式在目标店铺 `/proxy/v1/listing` 核对线上分区与排序与上述数据库配置一致。

## 首期推荐规则 staging 核验（2026-12-07）

- **A 数据库配置与现有告警回读通过**。AWS 测试账号 `045878926067`、`us-east-1`、现有 `orfate-test-services-admin:21` 一次性任务 `5a96a842bff84bacb89259f093eda7e7` 已停止且退出码为 0。2026-12-07 20:09:50（UTC+8），`role_admin` 在 `BEGIN READ ONLY` 中确认 `transaction_read_only=on`，`merch_rules` 0 行，两类开放目录告警均为 0。staging 配置符合已在本地验证的空规则排序路径。实际店铺排序待 B 验证。
- **B 开发店草稿目录排序通过（现有测试样本）**。首次访问被密码页拦截，随后通过访客预览及店铺密码验证进入未发布草稿 `#160807059646`。经 Shopify App Proxy 访问 `/apps/orfate/v1/listing`，默认有属性、无属性、有货筛选及默认重复请求均为 HTTP 200。一次性 `AdminTask:21`（`c561e6c108e5486d8a0a5de56b2a2808`，退出码 0）以只读事务独立查询已发布、Shopify ACTIVE 测试目录的商品编码与库存状态，按“有货优先 → 新品 → 作品编码”排序。数据库预期与草稿返回逐项一致：`ORF-DEMO-EARTH-01 → ORF-DEMO-FIRE-01 → ORF-DEMO-WATER-01 → ORF-DEMO-WOOD-01 → ORFATE-DEV-TEST-PIECE`。有货筛选保留前四款且相对顺序不变；无属性分区为空；默认重复请求的编码序列一致。快照时规则 0 行、两类开放目录告警 0 条。当前开发店没有无属性商品，正式目录和账户个性化推荐仍按各自条件验收。
- **C 临时启动后恢复休眠**。变更集 `rec-rules-wake-20261207123746` 与 `rec-rules-sleep-20261207123746` 各仅原地修改 5 个 ECS 服务。运行期间五个服务均为 desired／running／pending `1/1/0`、三个 ALB 目标组健康。测试后恢复 `ActivateServices=false`，五个服务全部回到 `0/0/0`，栈参数与标签比对一致。未操作生产环境或改动开发店已发布的 Horizon 主题。

## 后台完整出生资料读取修复（2026-12-18）

- **WO09 独立复核通过**。基线 `308dcce`，Claude 修复提交 [`a34fd3d`](https://github.com/CN521/Orfate/commit/a34fd3d666307261ed66fd62c7a340da04623d14)，合并候选 `09a6d47`。店铺 `store_birth` 用 `profiles.id` 绑定 AES-GCM 密文，后台原先传入 `profile_no`，导致正确授权后仍抛出 `InvalidTag`。修复用 `births.profile_id`，无需迁移或重新加密。保留原权限、归属查询、事务、审计和返回结构。审阅 `app/` 中的解密调用及其写入标识，包括档案、访客测算、AI 解读、地址、结账、售后媒体、触达、作品卡、供应商及操作快照，未发现其他同类标识不匹配。店铺 `decrypt_birth` 保持原有内部 ID。
- **独立复跑环境**。macOS arm64、Python 3.12、一次性 PostgreSQL 16 空库 `orfate_a3_test`（Alembic 0032）与隔离 Redis，仅合成数据。修复前在 `308dcce` 加入原样新增测试单跑，`1 failed`，异常 `cryptography.exceptions.InvalidTag`。合并候选静态检查通过（243 文件格式通过）。首次全量测试因本机数据库时区为 UTC+8，结账、触达与作品三项日期断言失败。将数据库及测试进程统一设置 UTC（与 CI 一致），重新创建空库并清空隔离 Redis 后，全量 `220 passed, 4 warnings in 31.72s`，无失败或跳过。警告为依赖弃用及可选 SciPy/Matplotlib 未安装。
- **覆盖结果**（[集成回归](../tests/test_admin_customer_birth.py)）：真实店铺写入路径生成已有密文，后台有效授权及重验返回 200、解密值与合成写入一致；缺模块、字段、动作权限分别 403；无效重验票据及已消费票据均 403；错归属两方向与软删除档案均 404。成功读取写入 `access_log`、产生 `sensitive_birth_view` 告警，拒绝请求无成功访问审计；响应 `Cache-Control: no-store`；合成出生明文未出现在告警及测试日志的检查项中。
- **复跑命令**（端口指向新建隔离实例，数据库和进程时区均 UTC）：

  ```bash
  python -m ruff check app tests tools alembic infra
  python -m ruff format --check app tests tools alembic infra
  TZ=UTC ORFATE_TEST_POSTGRES_PORT=55491 ORFATE_TEST_REDIS_PORT=56391 python -m pytest -q
  ```

  修复前仅复制新增测试到基线并改最后一条命令为 `python -m pytest -q tests/test_admin_customer_birth.py`（相同隔离依赖）。每次独立运行须使用全新空库。原始失败日志留在本机隔离目录，避免在公开仓库上传测试出生值或票据。
- **GitHub CI**。P0 合并候选 `09a6d47` 的 [Orfate CI Run 50238479660](https://github.com/CN521/Orfate/actions/runs/50238479660) 已通过 checks 与 image 两项作业（含后端测试、参考算法、凭据扫描、双镜像构建及五进程入口验证）。
- **当前状态**。卷 5 §4.11 保持部分覆盖，仍需浏览器 UI 重验及告警展示、批量重算影子对比、目标环境验收。此次未操作 AWS、Shopify 或生产环境，未发起 AWS release。

## 本次运行与重现

本地后端在临时 PostgreSQL、Redis 环境运行，共 114 项通过。需求引擎 311 条无差异，产品构成参考 27 项通过。主题构建通过，Theme Check 为 0 错误和 0 警告。前端单元测试 4 项通过，Chrome 浏览器测试 22 项通过。管理端构建通过，报告有打包体积提示。[后端][backend-log] · [原版算法][reference-log] · [店铺构建][build-log] · [Theme Check][theme-check-log] · [单元测试][unit-log] · [浏览器测试][browser-log] · [管理端构建][admin-log]

以下命令从仓库根执行。

~~~powershell
npm.cmd --prefix frontend/storefront run build
npm.cmd --prefix frontend/storefront run acceptance:visual
~~~

每次运行在 `intake/workspace/f3/visual-<UTC时间>/` 写入独立目录，包含 `index.html`、`report.json` 和 PNG 截图。截图使用 Chrome、实际 Liquid 模板及合成样本。照片像素核对依赖现有本地预览样图 `frontend/storefront/preview/hero.webp`。交易截图覆盖初始或服务未接通的状态，交易用例由本地回归另行验证。外部请求已在截图浏览器中阻断，AWS 和开发店操作留待后续环境就绪。

[vol6]: <../../Orfate系统建设技术交接包V1.0.2/A.Orfate 系统技术手册/Orfate_系统技术手册_卷6_实施与运维_v1.0.3.html#s5>
[scope]: <../../Orfate系统建设技术交接包V1.0.2/A.Orfate 系统技术手册/Orfate_系统技术手册_卷6_实施与运维_v1.0.3.html#s1-1>
[phase-f]: <../../Orfate系统建设技术交接包V1.0.2/C.Orfate 系统AI实施指令/Orfate_系统实施指令_阶段F_v1.0.3.md#3-任务>
[design-log]: ../intake/workspace/f3/design-variables.json
[reference-log]: ../intake/workspace/f3/reference.log
[backend-log]: ../intake/workspace/f3/backend.log
[build-log]: ../intake/workspace/f3/storefront-build.log
[theme-check-log]: ../intake/workspace/f3/theme-check.log
[unit-log]: ../intake/workspace/f3/storefront-unit.log
[browser-log]: ../intake/workspace/f3/storefront-browser.log
[admin-log]: ../intake/workspace/f3/admin-build.log
[visual-index]: ../intake/workspace/f3/visual-2026-11-23T16-37-04.094Z/index.html
[visual-report]: ../intake/workspace/f3/visual-2026-11-23T16-37-04.094Z/report.json
[transaction-log]: ../intake/workspace/transaction/lifecycle.log
[payment-reconciliation-log]: ../intake/workspace/order-reconciliation/targeted.log
[async-checkout-regression]: ../intake/workspace/async-checkout/backend.log
[async-checkout-browser]: ../intake/workspace/async-checkout/browser-all.log
[refund-workflows-targeted]: ../intake/workspace/refund-workflows/targeted.log
[refund-workflows-regression]: ../intake/workspace/refund-workflows/backend.log
[refund-workflows-browser]: ../intake/workspace/refund-workflows/browser.log
[fulfillment-regression]: ../intake/workspace/fulfillment-sync/backend-final.log
[fulfillment-browser]: ../intake/workspace/fulfillment-sync/browser.log
[shopify-transaction-targeted]: ../intake/workspace/shopify-transaction/targeted.log
[shopify-transaction-regression]: ../intake/workspace/shopify-transaction/backend.log
[shopify-transaction-browser]: ../intake/workspace/shopify-transaction/browser.log
[mobile-checkout-live]: ../intake/workspace/mobile-checkout/browser.log
[mobile-checkout-regression]: ../intake/workspace/mobile-checkout/browser-regression.log
[checkout-reconnect-live]: ../intake/workspace/checkout-reconnect/local-async.log
[checkout-reconnect-database]: ../intake/workspace/checkout-reconnect/database.log
[checkout-reconnect-browser]: ../intake/workspace/checkout-reconnect/browser.log
[draft-worker-preview-browser]: ../intake/workspace/draft-worker-preview/browser-worker.log
[draft-worker-preview-database]: ../intake/workspace/draft-worker-preview/database.log
[draft-worker-preview-backend]: ../intake/workspace/draft-worker-preview/backend.log
[draft-worker-preview-regression]: ../intake/workspace/draft-worker-preview/browser-regression.log
[paid-order-preview-browser]: ../intake/workspace/paid-order-preview/browser-paid.log
[paid-order-preview-database]: ../intake/workspace/paid-order-preview/database.log
[paid-order-preview-backend]: ../intake/workspace/paid-order-preview-backend/backend.log
[paid-order-preview-regression]: ../intake/workspace/paid-order-preview/browser-regression.log
[visual-baseline]: <../../Orfate系统建设技术交接包V1.0.2/F.依据与素材/Orfate_店铺预览_v2.6.html>
[design-before]: ../intake/workspace/f3/design-variables-before.json
[visual-before]: ../intake/workspace/f3/visual-2026-11-23T16-31-03.762Z/report.json

### WO11 追溯系统底座（2026-12-18，本地）

依据管理工具升级规格 v1.0.3 §2.7、§2.8、§7.6、卷 4 §13 及 Claude 0033 阶段裁决。工单基线 b89dc5f，0033 阶段 dcbf1b3，已同步 main 7f90f6f，实现提交 44823a7。发布 N 候选，0034 独立草稿未合入。

| 验证项 | 本地证据 |
| --- | --- |
| 迁移与授权 | 0033 head；阶段已实测空库和含历史 active/undone 的 0032 升级，保留旧 UPDATE；四张新账本只追加。新增事件关联使用 change_history.id 的列级 INSERT RETURNING，未扩大历史值读权限。 |
| 双写桥接 | 在同事务追加 operation_reversals、写撤销历史及事件、同步旧 operations 行。单笔/整批并发只成功一次；旧 SQL 直接读取新撤销为 undone；旧 SQL 撤销后的视图为 undone；混合新旧并发只成功一次。历史投影 version +1、外部影响及 Shopify 联动使用现有回归。 |
| 原子性 | 成功变更与字段历史/对象/事件关联；业务回滚以及故障注入审计失败均无残留操作且业务版本未推进。 |
| 管理端入口 | 密码/MFA/重验消费、登录失败去重、退出、权限与审批、审批驳回和发起人撤回、敏感查看、紧急停止以及 Shopify 差异新增/变化/恢复的集成覆盖；原 access_log 双写保留。 |
| 查询与脱敏 | 对象、操作者、单据查询，复合加密分页游标；先判断模块及治理权限，字段组无权值为“无权查看”；测试混合对象、分页与筛选不可探测受限对象，成本获授权后可见；凭据、IP 原文不进入事件。 |
| 隔离回归 | PostgreSQL 16、Redis 隔离端口，TZ=UTC。实际全量 pytest 278 passed、4 warnings（39.13s）；Ruff 检查及格式 250 文件通过，54 参考文件和 25 台账／7 工单校验通过。 |

证据：[设计说明](../docs/design/WO11-trace-foundation.md) · [直接写入盘点](../docs/design/WO11-direct-write-inventory.md) · [核心机制测试](../tests/test_core_mechanisms.py) · [管理端测试](../tests/test_admin_workspace.py) · [Shopify 撤销测试](../tests/test_shopify_reversal.py) · [差异测试](../tests/test_shopify_sync.py) · [敏感出生资料验收](../tests/test_admin_customer_birth.py)。

这是本地工程候选证据，非线上部署或交叉审核结论。字段注册表、UI、客户及系统独立写入入口补齐、完整派生对象影响和 0034 后续发布仍按各自工单实施。生产、AWS、开发店均未操作。
