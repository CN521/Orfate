# Orfate 首期验收矩阵与商业签署材料

> **工单编号**：工单 01（2026-12-07 按 [PM 复核](PM-REVIEW-2026-12-07.md) 回写最新证据） ｜ **核对日期**：2026-12-07（台北时间） ｜ **执行人**：Antigravity
> **仓库核对基线**：`CN521/Orfate` 分支 `feat/antigravity-continue`（与 `origin/main` 对齐，文档复核基线 `d7698bb`；当前 AWS staging 在线镜像对应 **`2dba109`** / `AdminTask:21` / Alembic `0032`，5/5 ECS 在线）。
> **唯一规范基线**：技术交接包 V1.0.2 各卷最新版《Orfate 系统技术手册》（卷 0 `v1.0.7`、卷 1 `v1.0.4`、卷 2 `v1.0.3`、卷 3 `v1.0.3`、卷 4 `v1.0.5` 含 2026-11-24 §6.1 本地校订、卷 5 `v1.0.4`、卷 6 `v1.0.3`）。首期范围以**卷 6 §1.1**为准，必验条目以**卷 6 §5 验收总表**为准。
> **操作边界**：本轮仅回写已验证提交与实测证据，未触碰生产环境或开发店已发布主题 `Horizon`（`#160759316670`）。T1.1/T1.2 已通过，T1.3 暂缓。

## 状态定义与总览

本矩阵严格使用以下 5 种状态：

- **已通过**：该验收条件在首期规范与适用范围内已完整满足，且仓库内有可定位的代码、测试、发布或实测记录。
- **部分覆盖**：核心逻辑已在本地或 AWS staging / Shopify 开发店验证，但仍缺生产环境、真实商拍/素材、真机、AVX-512 严格模式、真实承运商或最终设计/业务复核。
- **待验证**：尚未开展目标环境实测、仓库缺少原始报告/配置回读证据，或对应首期后端/前端模块尚未完整建齐。
- **待签署**：依赖业务、财务、法务、安全或项目负责人作出商业/合规决策并书面签署。
- **二期**：卷 6 §1.1 明确划归第二期上线的功能项（其数据结构与接口的预留核对见[第四节](#四二期功能的首期数据与接口要求核对)）。

| 状态 | 矩阵条目数 | 说明 |
|---|---:|---|
| 已通过 | 3 | 卷 1 §12.4 设计变量核对（36 组 1,527 项）、减少动态效果，以及卷 2 §2.7 需求引擎 311 用例与适配核心 |
| 部分覆盖 | 43 | 本地与 AWS staging / 开发店测试支付已覆盖主链路（含工单 03/04 已部署至 staging `2dba109` 并完成 8/8 实测的客户脱敏/删户、首期销售汇总、受控系统参数、3 位超管审批/加急/冻结及紧急停机恢复，工单 06 E-2 开发店草稿 `#160807059646` 原生 Shopify Inbox 实测通过，以及 WO07 `v4.7` 264 张截图、88 次 axe 与 200% 等效视口验证），但仍缺生产环境、正式实拍/素材、原生 200% 缩放、真机、AVX-512 严格模式、真实承运商或生产 3 位真实超管 |
| 待验证 | 7 | T1.3 真实素材录入、推荐规则初始项核对与触达页、Klaviyo 实网 E-3 闭环、真机内置浏览器、D11 其余账户流程及地图服务选型确认 |
| 待签署 | 9 | F2 商业、财务、法务、隐私、承运商、正式实拍与文案、生产治理与采购签署关口 |
| 二期 | 7 | 卷 2 §7.6 定制计算、卷 3 好友分享、卷 4 §8.2/§8.3/§8.6 多地址/礼物通知/贺卡/增值服务、卷 4 §10.3 AI 客服、卷 5 §4.6–4.7 定制、§4.13 促销全套、§4.15 会员与积分 |
| **合计** | **69** | 逐条覆盖卷 6 §5 全部 6 卷验收条目、二期豁免项及 F2 首期商业/法务签署关口 |

---

## 一、首期验收矩阵（覆盖卷 6 §5 验收总表）

> 说明：凡历史记录引用 `intake/workspace/*` 的原始日志/JSON/截图，因 `intake/workspace/` 被 [`.gitignore`](../.gitignore) 忽略而未入 Git，均在本矩阵“证据位置”中链接仓库内可读台账/源码/测试，并在“缺口与下一步”中标明缺失原始归档。

### 1.1 卷 1 · 设计规范（§12.4，首期须全部通过）

| 手册章节 | 验收条件 | 状态 | 适用环境与版本 | 证据位置 | 缺口与下一步 | 验收角色 |
|---|---|---|---|---|---|---|
| 卷 1 §12.4 | 四组合视觉检查：浅/深原色 + 浅/深五主题共 12 配色 × 桌面/平板/手机 3 宽度逐页截图比对 | 部分覆盖 | 本地 `v4.7` 预览（`2026-12-07` 提交 `4d2c10d`，29 模板 264 张全页截图、0 横向溢出，按裁决 01 方案 A 以 `v4.7` 为首期蓝本）；开发店草稿 `#160807059646` | [WO07 报告](WO07-VISUAL-ACCESSIBILITY-REPORT.md)；[F3 卷 1 台账](F3-acceptance.md#卷-1--设计规范-124)；[视觉验收脚本](../frontend/storefront/tools/visual-acceptance.mjs)；[主题源码](../frontend/storefront/theme/) | 264 张本地截图位于未入库 `intake/workspace/f3/visual-2026-12-07T05-45-59.534Z/`；待设计负责人逐页审阅签字（如审阅方无法访问本地目录需先提供内部截图包），正式商拍图上线后再复验一次 | 设计负责人 / 前端 QA |
| 卷 1 §12.4 | 自动无障碍检查（axe 类工具）：每个页面模板无严重/重要违规，辅助文字色遵守 §12.2 | 部分覆盖 | 本地 `v4.7` 预览（`2026-12-07` 提交 `4d2c10d`，29 模板 88 次 axe 扫描 `wcag2a`/`wcag2aa`/`wcag21a`/`wcag21aa` 0 违规；`6d41048` Playwright 31/31 含 WCAG AA） | [WO07 报告](WO07-VISUAL-ACCESSIBILITY-REPORT.md)；[F3 卷 1 台账](F3-acceptance.md#卷-1--设计规范-124)；[无障碍回归](../frontend/storefront/tests/storefront.spec.ts) | 历史与本次原始 axe JSON 位于未入库本地目录；需在正式商品与英文文案就绪后的候选主题上覆盖桌面/平板/手机全模板再跑一轮 axe 并脱敏归档 | 前端 QA / 设计负责人 |
| 卷 1 §12.4 | 设计变量核对：正式主题设计变量值与卷 1 §2、§5、§6 逐项一致（脚本比对 36 组 1,527 项） | 已通过 | 本地与开发店草稿候选 `orfate.css`（`1da6fcf` staging F1 `design.variables=pass`；`6d41048` 1,527/1,527 全过） | [F3 卷 1 台账](F3-acceptance.md#卷-1--设计规范-124)；[F3 staging F1 记录](F3-acceptance.md#aws-测试环境启动核验)；[变量基线](../tools/preflight/design_baseline.json)；[审计脚本](../frontend/storefront/tools/design-audit.mjs) | 正式生产上线前随同一候选提交 F1 复跑校验导出主题 `orfate.css` 的 SHA-256 与变量基线 | 前端负责人 / 发布负责人 |
| 卷 1 §12.4 | 减少动态效果（`prefers-reduced-motion`）开启时无过渡、主视觉不自动轮播 | 已通过 | 本地预览与浏览器自动化（88 实例过渡数为 0，时钟推进 7 秒主视觉不切图） | [F3 卷 1 台账](F3-acceptance.md#卷-1--设计规范-124)；[主题样式](../frontend/storefront/theme/assets/)；[浏览器测试](../frontend/storefront/tests/storefront.spec.ts) | 正式店上线前在草稿预览中人工抽检一次确认无回归 | 前端 QA |
| 卷 1 §12.4 | 深色模式下作品图本身像素不变（中心区域截图比对） | 部分覆盖 | 本地预览样图（`hero.webp` 18 组 40×40 中心像素全等） | [F3 卷 1 台账](F3-acceptance.md#卷-1--设计规范-124)；[视觉脚本说明](F3-acceptance.md#本次运行与重现) | 仅验证本地生成样图；待正式天然石商拍图上传后复测深色模式零滤镜/零色偏 | 设计负责人 / 前端 QA |
| 卷 1 §12.3–12.4 | 键盘全流程可达、焦点管理、44×44 触控目标、200% 放大无横向滚动 | 部分覆盖 | 本地 `v4.7`（`2026-12-07` `4d2c10d`）：34/34 预览路由经 **`720 CSS px / DPR 2` 200% 等效视口验证** 0 横向溢出；320/390px 触控模拟通过；开发店 `/zh/collections/all` `1144px` 与 720px 等效视口零溢出（`b14583b`） | [WO07 报告](WO07-VISUAL-ACCESSIBILITY-REPORT.md)；[F3 卷 1 台账](F3-acceptance.md#卷-1--设计规范-124)；[移动端测试](../frontend/storefront/tests/preview-checkout.spec.ts) | 本次 34/34 路由为 `720 CSS px / DPR 2` **200% 等效视口验证**；仍待补齐桌面浏览器**原生 200% 缩放**实测、全流程屏幕阅读器/辅助技术走查及 iOS/Android 真机触控与内置浏览器验收 | 前端 QA |

### 1.2 卷 2 · 算法引擎（§2.7、§3.6、§4.7、§6.4；§7.6 定制留二期）

| 手册章节 | 验收条件 | 状态 | 适用环境与版本 | 证据位置 | 缺口与下一步 | 验收角色 |
|---|---|---|---|---|---|---|
| 卷 2 §2.7 | 需求引擎 311 条参考用例 0 不一致；适配层推荐等价、拒算错误码、`python -O`/版本校验、有效期 +5 分钟重算与就地重算、白名单字段裁剪 | 已通过 | 本地与 GitHub Actions CI（`vendor/` 锁定 v1.3.0，`Orfate CI` 每次提交自动运行 `verify_reference` 与 `pytest`） | [F3 卷 2 台账](F3-acceptance.md#卷-2--算法引擎)；[参考验证脚本](../tools/verify_reference.py)；[适配测试](../tests/algorithms/test_adapters.py)；[当期滚动测试](../tests/test_element_email.py)；[CI 配置](../.github/workflows/ci.yml) | 无首期工程缺口；正式候选提交须在 CI 全绿记录下归档 | 算法负责人 / 后端负责人 |
| 卷 2 §3.6 | 颜色构成 C1–C6 与 Q1/Q4 通过；颜色代码与 3 份参数文件校验和一致；服务器与录入工具同样本构成存储值全等 | 部分覆盖 | 本地与 CI（参考包 v1.1.2 校验和通过，同机录入预览与服务端一致测试通过） | [F3 卷 2 台账](F3-acceptance.md#卷-2--算法引擎)；[校验脚本](../tools/check_vendor.py)；[录入测试](../tests/test_intake.py) | 缺少影棚 5600K 真实 RAW + 色卡实拍在录入机与 AWS staging 跨机对照验收（归入 T1 / 工单 05） | 算法负责人 / 影棚录入负责人 |
| 卷 2 §4.7 | 产品构成 27 项默认容差模式通过；AVX-512 固定机器严格模式（`ORFATE_STRICT_FLOAT=1`）；数据库→`Library`→构成逐位一致；过期引用与批量重算写快照和变更历史 | 部分覆盖 | 本地与 CI 默认容差模式 27/27 通过；工作台同机一致性与批量撤销测试通过 | [F3 卷 2 台账](F3-acceptance.md#卷-2--算法引擎)；[参考验证脚本](../tools/verify_reference.py)；[工作台测试](../tests/test_composition_workbench.py) | 尚未在固定 AVX-512 机器执行严格模式并留证（卷 2 §4.7 建议项；当前新 Mac 为 Apple Silicon `arm64`，需在确认支持 AVX-512 的 x86_64 节点执行一次留档） | 算法负责人 / 运维负责人 |
| 卷 2 §6.4 | 同符合度内有货优先、售罄不跨组下沉、零符合在前排除在后、无结论隐藏双区、点选排序限分区内、筛选保序、幂等确定性、响应零数值、不合法构成退出并告警 | 部分覆盖 | 本地单元测试与集成测试；staging/开发店 5 款五行手串 `/listing` 与 `/zh` 推荐实测 | [F3 卷 2 台账](F3-acceptance.md#卷-2--算法引擎)；[排序测试](../tests/test_catalog_order.py)；[列表测试](../tests/test_reading_workflow.py)；[目录排序源码](../app/storefront/catalog_order.py) | 需以正式目录（含售罄、无属性、不合法构成告警及 `merch_rules` 异常回落样本）在 staging/预发复测所有边界态 | 后端负责人 / 运营负责人 |
| 卷 2 §7.6 | 定制计算 Q5–Q8 通过；未完成/不达标拒发；替换建议仅含可用配件；预留与释放正确；方案记录完整 | 二期 | 本地参考代码 Q5–Q8 已通过；正式工作台与接口未启用 | [F3 卷 2 台账](F3-acceptance.md#卷-2--算法引擎)；[参考验证脚本](../tools/verify_reference.py) | 卷 6 §1.1 与 §5 明确列为二期；数据结构与接口预留见[第四节](#四二期功能的首期数据与接口要求核对) | 产品经理 / 后端负责人 |

### 1.3 卷 3 · Orfate Shop（§9，首期范围内各项）

| 手册章节 | 验收条件 | 状态 | 适用环境与版本 | 证据位置 | 缺口与下一步 | 验收角色 |
|---|---|---|---|---|---|---|
| 卷 3 §9 · 数据边界 | 任何页面网络响应不含卷 2 §1.4 禁用字段；前端代码中无算法、无参数 | 部分覆盖 | 本地自动化扫描投影与字段裁剪；开发店草稿 `#160807059646` 已验证主要测算/目录/查验响应 | [F3 卷 3 台账](F3-acceptance.md#卷-3--店铺-9)；[白名单投影](../app/algorithms/public_projection.py)；[适配测试](../tests/algorithms/test_adapters.py) | 需对候选构建包 `frontend/storefront/theme/assets/` 做全量产物静态扫描，并在开发店逐页抓包核对全部首期页面零禁用字段（分享权限裁剪属二期） | 安全负责人 / 前端 QA |
| 卷 3 §9 · 测算 | 四档时间精度；地点解析与区县提示；同名同日三选一；重测次数与“信息无变化”；访客认领；隐私承诺与登录跳转回原处 | 部分覆盖 | 本地测试覆盖区县/按小时/访客恢复认领/重复测算/重测额度；开发店 + AWS staging 已验证访客与登录测算、重试幂等、农历转公历（`v4.7`） | [F3 卷 3 台账](F3-acceptance.md#卷-3--店铺-9)；[测算路由](../app/storefront/readings.py)；[测算测试](../tests/test_reading_workflow.py)；[浏览器测试](../frontend/storefront/tests/reading.spec.ts) | ① 缺 `POST /v1/readings/{id}/email`（访客发邮件保存解读码）后端实现；② 真实地图/时区服务（D30）尚未接入（当前用本地 fixture 城市表）；③ 四档时间精度逐页人工走查与正式英文文案待签 | 产品经理 / 后端负责人 / QA |
| 卷 3 §9 · 结果页 | 精确、稳健有结论、稳健无结论、无当期、AI 失败回落预写五种首期状态（共享档案留二期） | 部分覆盖 | 本地覆盖稳健有结论、无当期与 AI 失败回落；AWS staging 已实测 DeepSeek EN/ZH 流式解读至 `ready` 与 50ms 超时异常（`e0cd63d`） | [F3 卷 3 台账](F3-acceptance.md#卷-3--店铺-9)；[F3 DeepSeek 实测](F3-acceptance.md#aws-测试环境启动核验)；[AI 工作流](../app/reading_ai/workflow.py)；[OpenAI 单测](../tests/test_reading_ai_openai.py) | 需在开发店草稿上逐一截图复核精确、稳健无结论、无当期及线上 AI 失败回落预写 4 种边界视觉态；正式预写文案与提示词待业务定稿 | 产品经理 / 设计负责人 |
| 卷 3 §9 · 列表页 | 四种模式；当下/终身；三分区与分隔整行；不契合折叠与恢复；分页按行数；排序与筛选；网格与列表；主题色 | 部分覆盖 | 本地 Playwright 覆盖分区/排序/筛选/网格列表；开发店草稿 `#160807059646` + staging 实测全五行 5 款无闪烁展示与当期/本命切换（`1617e2f`） | [F3 卷 3 台账](F3-acceptance.md#卷-3--店铺-9)；[F3 列表修复记录](F3-acceptance.md#aws-测试环境启动核验)；[目录浏览器测试](../frontend/storefront/tests/catalog.spec.ts) | 需补“为亲友选购”模式、无属性分区分隔文案（D2）、不契合分区按钮文案（D19）及 3 宽度全部空态的人工逐项验收 | 前端 QA / 产品经理 |
| 卷 3 §9 · 产品页 | 推荐标记仅对推荐作品；从不契合进入无提示；无属性产品页；售罄规格与到货通知；为谁选购上下文 | 部分覆盖 | 本地与开发店已验证推荐标记、为谁选购上下文、售罄显示与多规格；`storefront_restock_requests` 表与接口已建 | [F3 卷 3 台账](F3-acceptance.md#卷-3--店铺-9)；[目录接口](../app/storefront/catalog.py)；[迁移 0014](../alembic/versions/0014_storefront_catalog.py)；[目录测试](../frontend/storefront/tests/catalog.spec.ts) | 无属性正式商品页面展示与“到货通知我”实际发信触发待结合正式目录与通知服务联调验证 | 前端 QA / 运营负责人 |
| 卷 3 §9 · 结账与订单（首期单地址） | 为谁分栏；确认收件人勾选；单地址结账与测试付款；取消次数与手续费；单件实拍图与随机码显示条件（多地址/增值服务/礼物通知/贺卡留二期） | 部分覆盖 | 本地全链 + 开发店直连 AWS staging 实测单地址加购、USD 56.00 报价、草稿、Bogus 测试支付、`orders/paid` 落库、访客查单、未发货取消与原路退款、售后附件上传与付款轮询恢复 | [F3 卷 3 台账](F3-acceptance.md#卷-3--店铺-9)；[F3 本地交易演练](F3-acceptance.md#本地交易演练)；[F3 AWS 实测](F3-acceptance.md#aws-测试环境启动核验)；[结账测试](../frontend/storefront/tests/preview-checkout.spec.ts)；[订单测试](../frontend/storefront/tests/orders.spec.ts) | 正式支付网关与手续费、正式税率/运费（D9）、取消手续费参数（D7）、以及订单中“为自己购买+签收后”查看随机码与单件实拍图在开发店的端到端联调待闭环 | 店铺运营 / QA / 财务 |
| 卷 3 §9 · 我的主页（首期不含分享、会员） | 称呼与自定义 ID 两栏规则（年 3 次）；完善资料强制；亲友档案增删改与恢复；地址上限 5 个；持有加入/删除/送礼人备注；偏好生效 | 部分覆盖 | 本地覆盖档案/分组/地址/偏好/持有完整测试；工单 03 已补齐 `DELETE /proxy/v1/me` 自助删户接口与 `0031` 匿名化留单函数；开发店已验证强制完善资料、`/pages/account-details`、`/pages/my-home` 档案与订单读取 | [F3 卷 3 台账](F3-acceptance.md#卷-3--店铺-9)；[主页接口](../app/storefront/home.py)；[账户接口](../app/storefront/accounts.py)；[迁移 0031](../alembic/versions/0031_first_release_phase2_grants.py)；[主页浏览器测试](../frontend/storefront/tests/my-home.spec.ts)；[持有测试](../tests/test_holdings.py) | ① 缺 D11 换邮箱/换手机/找回接口（受 V5a/V5b/V6 未裁决阻塞）；② 开发店草稿的亲友档案、地址、持有认领、偏好持久化写入及 `DELETE /proxy/v1/me` 需待工单 04 部署后做端到端浏览器验收 | 产品经理 / 后端负责人 / QA |
| 卷 3 §9 · 查验 | 两码正确、错误、锁定；认领与已有持有人；单件实拍图短时签名访问 | 部分覆盖 | 本地覆盖两码校验/错误/锁定/并发认领/已有持有人告警；AWS staging + 开发店 `/zh/pages/verify` 已实测正/反查验与 KMS 加密私有实拍图 `ticket` 读取（`79aa4d9`） | [F3 卷 3 台账](F3-acceptance.md#卷-3--店铺-9)；[F3 查验实拍闭环](F3-acceptance.md#aws-测试环境启动核验)；[查验接口](../app/storefront/verification.py)；[查验测试](../tests/test_piece_verification.py) | 缺实体随机码卡扫码带参（D14）及开发店真实已登录顾客两码认领与重复认领告警的线上端到端演练 | QA / 运营负责人 |
| 卷 3 §9 · 横向操作与内置浏览器 | 键盘焦点、减少动态效果、Instagram/TikTok 内置浏览器登录与回跳（补充 04）、断网重试、全错误码文案覆盖 | 待验证 | 本地验证菜单焦点、减少动态效果与结账断网恢复；真实手机与内置浏览器尚未实测 | [F3 卷 3 台账](F3-acceptance.md#卷-3--店铺-9)；[F2 补充 04](F2-verification.md#各卷其余核实项)；[断网恢复](F3-acceptance.md#本地异步结账断网恢复) | 需在 iOS / Android 真机的 Instagram 与 TikTok 内置浏览器实测 Shopify 验证码登录、回跳、退出及“在浏览器中打开”提示，并核对全部错误码英/中文文案 | 店铺 QA |
| 卷 3 §9 · 好友分享与共享档案 | 分享四种添加方式、可见范围裁剪（出生地点永不分享）、同步、撤销、关联与解除 | 二期 | 卷 6 §1.1 明确划归二期；数据表已建，前后端路由未实现 | [迁移 0001](../alembic/versions/0001_schema.sql#L186-L227)；[F3 卷 3 台账](F3-acceptance.md#卷-3--店铺-9) | 二期验收项；表与接口缺口详见[第四节](#四二期功能的首期数据与接口要求核对) | 产品经理 |

### 1.4 卷 4 · Orfate 服务器（§4.8、§6.10、§8.9、§9.6、§12.8 及各节验收；多地址、礼物通知留二期）

| 手册章节 | 验收条件 | 状态 | 适用环境与版本 | 证据位置 | 缺口与下一步 | 验收角色 |
|---|---|---|---|---|---|---|
| 卷 4 §4.8 · 入口/签名/白名单/限频/幂等 | App Proxy 篡改/过期/缺签拒访（401/403）；伪造身份无效；全接口白名单字段扫描；限频 429 与幂等键防重；每个错误码触发用例；探测防护同形同耗 | 部分覆盖 | 本地单元测试覆盖签名/幂等/限频/投影；AWS staging + 开发店通过 V10a/V10b/V10c 全部实测（`ping` 200、三态 `empty→present→empty`、2/12/16 MiB 上传、视频 Range 206、60s 代理超时上限、查验同形 404） | [F2 V10 系列](F2-verification.md#客户身份代理和应用接入)；[F3 卷 4 台账](F3-acceptance.md#卷-4--服务器)；[入口测试](../tests/test_shopify_ingress.py)；[签名实现](../app/shopify/signatures.py) | ① 需核对每个卷 4 §4.6 首期错误码均至少有 1 条自动化触发用例；② 正式店切流后复测真实 App Proxy 标头与响应边界 | 后端负责人 / 安全负责人 |
| 卷 4 §4.7 · 账户变更与删除（D11 / §12.7） | 换邮箱（双验证码+撤回+冷静期）、换手机（验证码+授权继承）、找回（强证明+等待期）、客户自助删户与不活跃账户清理 | 待验证 | `account_changes` 表已建（`0001`）；Shopify 三项合规 Webhook 已上线单测通过（`00950a1`）；工单 03 已落地 `DELETE /proxy/v1/me` 与 `delete_customer_account`（`0031`，清 PII 保留匿名化税务订单）；本地有亲友档案 30 天与访客解读 60 天清理任务 | [迁移 0001](../alembic/versions/0001_schema.sql)；[迁移 0031](../alembic/versions/0031_first_release_phase2_grants.py)；[账户接口](../app/storefront/accounts.py)；[合规 Webhook 测试](../tests/test_shopify_compliance_webhooks.py)；[工单 03 测试](../tests/test_work_order_03.py)；[定时任务](../app/tasks/__init__.py) | ① 缺 `POST /v1/me/email-change` 等 D11 其余路由（受 V5a/V5b/V6 未裁决阻塞）；② 缺不活跃账户 2 年/10 年自动清理任务；③ 缺事务邮件/短信服务（D31）选型接入；④ `DELETE /proxy/v1/me` 待 CI PostgreSQL 集成测试与 staging 实测 | 账户负责人 / 法务 / 后端负责人 |
| 卷 4 §5.3 · 审批执行与锁定清单 | 规则匹配、锁定清单不可绕过、不能自批、冷静期单人取消、预约生效、第三位超管加急、两人冻结超管、执行前版本检查、72h 作废 | 部分覆盖 | 本地测试覆盖全部审批状态机、冷静期、加急、冻结与挂起；**2026-12-07 AWS staging（`2dba109` / `AdminTask:21`，Release Run `47761117723`，实测任务 `6b050b90846c43fdbe37c380ad0fdede`）**按裁决 07 方案 A 临时补建第 2、3 位测试超管，实测通过锁定规则拒自批→第 2 超管批准进 `cooling_off`→第 3 超管加急执行（`approval_id=5`），以及双超管冻结/解冻第 3 超管（目标自批被拒），测毕已清零合成测试超管（`6cc7f9ff6f1b44318ff5b7ac650e588c`） | [F3 2026-12-07 8/8 实测](F3-acceptance.md#aws-测试环境启动核验)；[交付回报](DELIVERY-REPORT-2026-12-07.md)；[审批策略](../app/admin_system/approval_policy.py)；[审批服务](../app/admin_system/approvals.py)；[治理路由](../app/admin/governance_routes.py)；[管理测试](../tests/test_admin_workspace.py) | staging 实测采用临时合成超管与模拟硬件校验标记；生产上线前仍须配齐 3 位真实超管并完成真实受控硬件密钥（`AdminHardwareRoots`）全流程实演 | 安全负责人 / 超级管理员 |
| 卷 4 §6.10 · Shopify 适配层 | 签名正反用例；Webhook 去重与乱序；断 Webhook 后每小时对账补齐；越界检测；熔断；紧急停止零写入；API 版本与库存比较设置 | 部分覆盖 | 本地覆盖全部适配单测；开发店 + AWS staging 已实测：`products/update` & `orders/paid` 真实投递、`recover_paid_orders` 漏收补拉与幂等、草稿 12h 到期关闭释放预留、发货回写、原路退款、未发货取消、补充 02 `changeFromQuantity` 并发拦截（`b14583b`）、后台建品传图推 Shopify（`dc5c610`）；2026-12-07 只读回读确认 `orfate-dev-12` 实授 21 项展开权限与 6 条 Webhook | [F2 补充 01/02](F2-verification.md#各卷其余核实项)；[F3 卷 4 台账](F3-acceptance.md#卷-4--服务器)；[适配层源码](../app/shopify/)；[同步测试](../tests/test_shopify_sync.py) | ① 付款与草稿过期删除并发竞态待在开发店实测；② 越界检测、同步熔断与紧急停止零写入需在 staging 实盘演练一次 | Shopify 技术负责人 / 后端负责人 |
| 卷 4 §7 · 定时与事件任务 | 幂等任务、单实例 Beat、紧急停止拦截触达与促销；当期重算、元素变化预告、待付款失效、签收判定、审批到点、对账、清理任务 | 部分覆盖 | `app/tasks/__init__.py` 已部署 **21** 个首期定时任务并在 staging（`2dba109`）单实例 Beat 运行（含 `klaviyo-suppression-poll` 15 分钟抑制轮询与 `operational-reminders` 每日备份/恢复演练超期告警）；本地测试覆盖核心任务幂等 | [定时任务表](../app/tasks/__init__.py)；[D30/提醒测试](../tests/test_step3_places_and_reminders.py)；[测试](../tests/test_element_email.py)；[订单测试](../tests/test_orders.py) | 缺不活跃账户清理（待 S-02 税务留存年限签署后定案）、附件 2 年转归档与导出文件 24h 清理任务；二期任务（生日提醒/生日券/新品触达/礼物通知/定制超时/预算监控）留待二期 | 后端负责人 / 运维负责人 |
| 卷 4 §8.9 · 订单与结账（首期单地址） | 单地址全流程；售后首期 4 类处置联动；12h 失效释放库存；取消次数与手续费；礼品包裹标记（多地址/增值服务/礼物通知/贺卡/定制留二期） | 部分覆盖 | 本地全链通过；开发店已验证单地址草稿、测试支付、12h 到期关单、未发货取消退款、发货、售后附件与原路退款 | [F3 卷 4 台账](F3-acceptance.md#卷-4--服务器)；[结账测试](../tests/test_checkout.py)；[订单测试](../tests/test_orders.py)；[发货测试](../tests/test_shipping.py)；[售后测试](../tests/test_aftersales.py) | 待闭环：① 退换货补退差价（V3b/D25）；② 正式运费与税率（D9）；③ 真实承运商 `DELIVERED` 事件（V4）；④ 售后“完好/修复再售、拆解回收、报损”在 staging 连同 Shopify 库存同步实测 | 后端负责人 / 售后负责人 / 物流负责人 |
| 卷 4 §8.2/§8.3/§8.6 · 多地址、礼物通知、贺卡与增值服务 | 多地址拆子单与按州计税（D32）、礼物通知与电子贺卡定时发送与发送前取消、增值服务互斥与依赖校验 | 二期 | 卷 6 §1.1 与 §5 明确划归二期；结账输入模型已拦截返回 `addon_rule_violation (feature_disabled)` | [结账校验源码](../app/storefront/checkout_inputs.py#L28-L45)；[F2 V12](F2-verification.md#shopify-和订单)；[迁移 0001](../alembic/versions/0001_schema.sql#L623-L685) | 二期验收项；表字段与接口缺口详见[第四节](#四二期功能的首期数据与接口要求核对) | 产品经理 / 税务负责人 |
| 卷 4 §9.6 · 作品编号、随机码与持有 | 随机码 Luhn-mod-32 校验与纠错；同形查验失败；限频与锁定；持有部分唯一约束并发成立；退换换卡、维修不换卡；订单查看随机码条件 | 部分覆盖 | 本地全覆盖单测与并发约束（`uq_holdings_active_piece`）；AWS staging + 开发店实测 `/proxy/v1/verify` 与 KMS 私有实拍图（`79aa4d9`） | [F3 卷 4 台账](F3-acceptance.md#卷-4--服务器)；[随机码源码](../app/core/random_codes.py)；[迁移 0001 唯一索引](../alembic/versions/0001_schema.sql#L1415-L1416)；[查验测试](../tests/test_piece_verification.py)；[持有测试](../tests/test_holdings.py) | 待在开发店实测实体卡格式（D14）扫码、高失败率告警触发、以及退换货换卡后旧卡失效+新卡可查全链路 | 后端负责人 / 运营负责人 |
| 卷 4 §10.2 · AI 解读层 | 不做命理计算、不直连数据库、无 PII 字段清单（14 项）、流式存档复用、30s 超时回落预写、提示词版本管理 | 部分覆盖 | AWS staging 实测 DeepSeek `deepseek-chat` EN（23.12s）与 ZH（16.72s）流式输出至 `ready`、完结清空 `inputs_enc`、后台 `ReadingAI.tsx` 升级与双语重试上线（`e0cd63d`、`e04e70a`） | [F3 DeepSeek 实测](F3-acceptance.md#aws-测试环境启动核验)；[AI 输入边界](../app/reading_ai/inputs.py)；[AI 适配器](../app/reading_ai/provider.py)；[AI 工作流](../app/reading_ai/workflow.py)；[AI 单测](../tests/test_reading_ai_openai.py) | ① 确认正式 AI 服务商无训练/无留存商业合同并写入隐私政策（补充 08）；② 轮换测试期曾在对话粘贴的 DeepSeek Key；③ 正式提示词与预写文案定稿验收 | 产品经理 / 安全负责人 / 法务 |
| 卷 4 §10.3 · AI 客服接待 | 基于每小时同步的 FAQ/政策与只读订单工具接待客户，严禁读取出生信息或执行写操作，按需转人工 | 二期 | 卷 6 §1.1 明确划归二期（首期客服窗口直接转人工）；仓库无客服表与路由 | [F3 卷 5 台账](F3-acceptance.md#卷-5--管理工具)；[F2 V7](F2-verification.md#shopify-和订单) | 二期验收项；表与接口缺失详见[第四节](#四二期功能的首期数据与接口要求核对) | 产品经理 / 客服负责人 |
| 卷 4 §11.1 · Klaviyo 与元素变化触达 | 推送档案与元素变化事件（无出生/构成值）；服务器执行每周 1/每月 4 封频控与优先级；免登录签名偏好中心；退订回写 `consents` | 待验证 | 工单 06（`4c2f038` → `2dba109`，迁移 `0032`，Release Run `47743765440` / `47761117723`）已将真实 HTTPS `KlaviyoHttpTransport`（`profile-import` / `events` / 退订批量抑制 + 15 分钟 `sync_klaviyo_suppressions` 定时拉取回写 `consents`）、零出生/评分载荷校验、`https://` 偏好源站支持及 `KlaviyoOutreachEnabled` 接线**部署至 AWS staging（开关默认关闭，公网保持严格 2 路径）**；CI 与单测全绿 | [F2 补充 07](F2-verification.md#各卷其余核实项)；[F3 2026-12-07 记录](F3-acceptance.md#aws-测试环境启动核验)；[Klaviyo 模块](../app/outreach/klaviyo.py)；[迁移 0032](../alembic/versions/0032_klaviyo_worker_grants.py)；[工单 06 测试](../tests/test_work_order_06.py)；[服务模板](../infra/aws/services.json) | 缺独立 Klaviyo 测试/正式账号凭证注入与实网验收（待 **E-3** 授权配置测试 Key 后在 staging 实测“发信→退订→下一轮成功轮询回写 `consents`→再次触发跳过”并核对事件字段与公网 2 路径，详[2.3 节](#23-klaviyo-退订闭环与人工客服选型现有证据与缺口)） | 运营负责人 / 云安全 / 后端负责人 |
| 卷 4 §11.6 · 地图与时区（D30） | 经服务端 `/v1/places` 代理地图服务，仅传地名/坐标不传生日，校验 IANA 时区存在性 | 待验证 | `2dba109` 已上线离线全球 194 城市/区县与全校验 IANA 时区库（`app/storefront/places_data.py`，覆盖美国 50 州+DC、中国省市及主要区县、港澳台及全球主要城市，含中英文别名、零外部位置外泄），staging `AdminTask:21` 实测通过 | [全球地点库](../app/storefront/places_data.py)；[地点解析源码](../app/storefront/reading_inputs.py)；[单测](../tests/test_step3_places_and_reminders.py)；[F2 补充 08](F2-verification.md#各卷其余核实项) | 待产品/采购书面确认 D30 是否采用零外泄离线库（可按需扩展县级）或额外接入外部地图服务商（Google Maps / Mapbox）以覆盖全量偏远县镇经度边界 | 后端负责人 / 采购负责人 |
| 卷 4 §12.8 · 安全与加密 | 外部端口扫描仅 2 路径；`role_storefront` 拒查成本表；导出密文不可读；数据密钥轮换兼容；日志/错误监控无 PII；删户无残留明文 | 部分覆盖 | 本地全覆盖最小权限、4 账本触发器、脱敏日志、密文封装与轮换单测；staging F1 已验证公网 ALB 2 路径、`security.perimeter`、`security.secrets`、`security.repository_scan`、`security.database_roles` | [F3 卷 4 台账](F3-acceptance.md#卷-4--服务器)；[F3 staging F1 记录](F3-acceptance.md#aws-测试环境启动核验)；[数据库权限测试](../tests/test_database_migration.py)；[安全测试](../tests/test_core_mechanisms.py)；[加密实现](../app/core/crypto.py) | ① 生产环境独立外部端口/渗透测试；② 真实云 KMS 密钥轮换与密文解密抽验；③ 删户后全表无残留明文演练；④ 错误监控服务（如 Sentry 关闭请求体采集）生产接入验收 | 安全负责人 / 运维负责人 |
| 卷 4 §13 · 变更历史、三级快照与紧急停止 | 永久追加 `change_history`；钱/量修改必填原因；操作/批次快照 30 天撤销含冲突检测与 Shopify 反向同步；一键紧急停止 | 部分覆盖 | 本地测试覆盖事务服务层审计、撤销冲突、Shopify 联动撤销与紧急停止；**2026-12-07 AWS staging（`2dba109` / `AdminTask:21`，实测任务 `6b050b90846c43fdbe37c380ad0fdede`）**实测全链路通过“开启紧急停止 → DB 与 Redis 同步置位 → 写入被 `service_paused` 阻断 / 只读保持 `200 OK` → 超管批准解除恢复（清理任务 `6cc7f9ff6f1b44318ff5b7ac650e588c` 核实 `emergency_stop=False`）” | [F3 2026-12-07 8/8 实测](F3-acceptance.md#aws-测试环境启动核验)；[交付回报](DELIVERY-REPORT-2026-12-07.md)；[事务服务层](../app/core/service.py)；[Shopify 联动撤销](../app/shopify/reversal.py)；[撤销测试](../tests/test_shopify_reversal.py)；[核心测试](../tests/test_core_mechanisms.py) | staging 已闭环紧急停机与解除；生产上线前仍需在正式环境以 3 位真实超管走查一次操作/批次 30 天撤销冲突与 Shopify 反向同步 | 后端负责人 / 超级管理员 |
| 卷 4 §14–15 · 备份、镜像与监控告警 | 每日加密异地对象锁备份、3 条 CloudWatch 告警与 SNS 邮件投递、恢复演练、完整监控指标（含 P95 耗时、任务积压、AI 回落率等） | 部分覆盖 | staging 已上线 Backblaze B2 `COMPLIANCE` 对象锁每日定时备份（`ENABLED`）、SNS 双主题邮件实投、3 条 CloudWatch 告警全 `OK`、`Recovery-drill` 2.476s 离线解密恢复 | [恢复演练记录](Recovery-drill.md#测试环境异地加密备份与离线恢复实测2026-12-06)；[运维模板](../infra/aws/operations.json)；[F3 告警闭环](F3-acceptance.md#aws-测试环境启动核验) | ① 生产需配置 `StorefrontProbeUrl`（无密码正式店）、RDS PITR 14 天、以及卷 4 §15 其余告警项（测算 P95 > 2s、Webhook 积压 > 15m、AI 回落 > 10%、定时任务漏跑等）；② 补 `0030` 样本含 5 服务拉起的恢复演练（见[第五节](#五已完成演练证据保留与覆盖范围说明)） | 运维负责人 / 安全负责人 |

### 1.5 卷 5 · 管理工具与本地录入工具（各模块“验收”行与 §5.3，首期范围内各模块）

| 手册章节 | 验收条件 | 状态 | 适用环境与版本 | 证据位置 | 缺口与下一步 | 验收角色 |
|---|---|---|---|---|---|---|
| 卷 5 §3 · 权限、审批与治理 | 三层权限（模块/字段组/敏感操作）、字段组缺失整键不出现、权限模板、3 位超管与锁定清单、WebAuthn/TOTP 会话过期 | 部分覆盖 | 本地全通过；AWS staging 已上线 `Governance.tsx`，实测超管 `owner-test` Passkey 登录、**2026-12-07 T1.1/T1.2 同事 `yunpeng` 独立账号首登两步验证与最小权限隔离**，以及 **`2dba109` / `AdminTask:21`（`6b050b90846c43fdbe37c380ad0fdede`）3 位超管锁定审批/加急/冻结与紧急停机恢复实测** | [F3 2026-12-07 实测](F3-acceptance.md#aws-测试环境启动核验)；[交付回报](DELIVERY-REPORT-2026-12-07.md)；[治理路由](../app/admin/governance_routes.py)；[管理测试](../tests/test_admin_workspace.py) | 受控硬件根证书（`AdminHardwareRoots` 现为 `[]`）、生产 3 位真实超管硬件密钥演练及 Tailscale 设备吊销应急通路待实测 | 安全负责人 / 超级管理员 |
| 卷 5 §4.1 · 采购与供应商 | 部分到货多次收货数量正确；进价随批次带入且字段组过滤生效；成品采购直接进产品库存并同步 Shopify | 部分覆盖 | 本地测试通过；staging 已上线 `Supply.tsx` 中文结构化采购/供应商表单（`c46f3c4`） | [F3 卷 5 台账](F3-acceptance.md#卷-5--管理工具)；[采购路由](../app/admin/procurement_routes.py)；[管理测试](../tests/test_admin_workspace.py) | 缺真实供应商采购单、分批收货及成品采购同步 Shopify 开发店的线上端到端走查（含无 `field.cost`/`field.supplier` 员工视角验证） | 采购负责人 / 运营负责人 |
| 卷 5 §4.2 · 配件库 | 设计/库存双入口读写同一数据；设计面板不出现进价；标签改版后过期引用清单正确；停用配件不进入替换建议 | 部分覆盖 | 本地测试通过；staging 已上线 `Supply.tsx`（含色卡测色引导）并写入样例标签/配件/物料/预设 | [F3 卷 5 台账](F3-acceptance.md#卷-5--管理工具)；[库路由](../app/admin/library_routes.py)；[录入测试](../tests/test_intake.py) | 待设计与采购同事在 staging 上用真实天然石色号/配件演练标签改版→过期引用清单→批量重算（T1 协同验收） | 设计负责人 / 采购负责人 |
| 卷 5 §4.3 · 产品构成工作台 | 工作台与参考代码构成逐位相同；面积/颗数两种预填；设计预检与卷 2 §4.5 一致；批量重算可整批撤销 | 部分覆盖 | 本地测试全通过；staging 已上线 `Composition.tsx` 并已为 5 款测试手串计算生效构成 | [F3 卷 5 台账](F3-acceptance.md#卷-5--管理工具)；[工作台路由](../app/admin/composition_routes.py)；[工作台测试](../tests/test_composition_workbench.py) | 待设计师在 staging 使用真实配件库走查预填、设计预检与批量重算撤销并业务签署 | 设计负责人 / 产品经理 |
| 卷 5 §4.4 · 商品 | 未录构成不能上架；改价毛利保护（有/无成本两种情形）；越界处理两种选择均写变更历史；建品/传图/推 Shopify | 部分覆盖 | 本地测试覆盖构成门槛/毛利保护/越界；staging 已实测 S3 传图+建品+Worker 推 Shopify 闭环（`803879a`、`dc5c610`） | [F3 卷 5 台账](F3-acceptance.md#卷-5--管理工具)；[F3 阶段 2 实测](F3-acceptance.md#aws-测试环境启动核验)；[商品路由](../app/admin/catalog_routes.py)；[商品测试](../tests/test_catalog.py)；[建品同步测试](../tests/test_product_creation_sync.py) | 需在 staging 实盘走查一次“有成本/无成本改价毛利保护 + 超阈值审批”及“Shopify 后台直改价格触发越界→后台接受/写回”闭环 | 运营负责人 |
| 卷 5 §4.5 · 库存与生产 | 生产入库后配件、成品、Shopify 三处数字一致；作品编号连续分配且绑定批次；盘点期间有成交不覆盖；调拨不改总量 | 部分覆盖 | 本地全覆盖单测；开发店通过 `changeFromQuantity` 盘点防覆盖（补充 02）；staging 已上线 `Inventory.tsx` | [F3 卷 5 台账](F3-acceptance.md#卷-5--管理工具)；[库存路由](../app/admin/inventory_routes.py)；[库存测试](../tests/test_inventory.py) | 待运营/生产同事在 staging 执行一次完整“生产入库→扣配件→生成批次与连续编号→Shopify 加库存→三处核对”实测 | 运营负责人 / 生产负责人 |
| 卷 5 §4.6–4.7 · 定制工作台与工单 | 定制设计实时面板、不达标拦截、替换建议、物料预留、工单状态流转、3 天确认、暂停接单 | 二期 | 卷 6 §1.1 明确划归二期；数据表已建，前后端路由未实现 | [F3 卷 5 台账](F3-acceptance.md#卷-5--管理工具)；[迁移 0001](../alembic/versions/0001_schema.sql#L716-L755) | 二期验收项；表与接口缺口详见[第四节](#四二期功能的首期数据与接口要求核对) | 产品经理 |
| 卷 5 §4.8 · 订单与发货 | 扫描错件拦截；绑卡关联订单；无字段组看不到地址与联系方式；发货写 Shopify 运单（多地址子单留二期） | 部分覆盖 | 本地覆盖扫码/错件/权限/状态机；开发店实测拣货、绑卡与 `fulfillmentCreate` 写入 UPS 运单（`F3 本地交易演练`）；staging 已上线 `Shipping.tsx` / `ShippingScan.tsx` | [F3 卷 5 台账](F3-acceptance.md#卷-5--管理工具)；[发货路由](../app/admin/shipping_routes.py)；[发货测试](../tests/test_shipping.py) | 待选定监控打包台（D24）、验证移动端扫码枪/手机打包页实操、无 `field.contact` 员工视图隐藏地址及真实承运商运单回传 | 运营负责人 / 物流负责人 |
| 卷 5 §4.9 · 作品编号与持有 | 生命周期按卷 4 §9.5 流转；补发旧码失效新码可查；任何页面不显示随机码原码 | 部分覆盖 | 本地全覆盖单测；staging 已上线 `Pieces.tsx` 与 `/admin/v1/pieces/*` | [F3 卷 5 台账](F3-acceptance.md#卷-5--管理工具)；[作品路由](../app/admin/piece_routes.py)；[编号测试](../tests/test_pieces.py)；[持有测试](../tests/test_holdings.py) | 待结合实体卡片（D14）在 staging 演练一次“补发卡片→旧码查验失败→新码查验通过”及“报损注销不可再认领” | 客服负责人 / 运营负责人 |
| 卷 5 §4.10 · 售后 | 五类售后（首期 4 类，定制留二期）与四种处置联动；维修不换卡不解除持有；退款只在 Shopify 发生并镜像回写 | 部分覆盖 | 本地全覆盖 4 种处置与维修不换卡；开发店实测 `refundCreate` 原路退款与余额不一致拦截；staging 已上线 `AfterSales.tsx` 与附件上传 | [F3 卷 5 台账](F3-acceptance.md#卷-5--管理工具)；[售后路由](../app/admin/aftersale_routes.py)；[售后测试](../tests/test_aftersales.py)；[退款测试](../tests/test_shopify_refunds.py) | 待在 staging 串联后台审批售后单→选择 4 种处置→触发真实 Shopify 原路退款/库存回补/拆解回配件库存完整闭环，并按 D25 补退换货差价规则 | 售后负责人 / 运营负责人 |
| 卷 5 §4.11 · 客户与档案 | 无字段组整列不出现；查看完整出生信息须重验留痕；删户无残留明文；按引擎版本批量重算可在切换前放弃 | 部分覆盖 | 工单 03 已部署至 AWS staging（`2dba109` / `AdminTask:21`）并实测通过（`6b050b90846c43fdbe37c380ad0fdede`）：无 `field.birth`/`field.contact` 员工视角列表与详情整键省略（`leaked_keys=0`）、`public.delete_customer_account` 清零客户 PII/生辰并保留匿名化财务订单（`retained_orders=1`） | [F3 2026-12-07 实测](F3-acceptance.md#aws-测试环境启动核验)；[客户路由](../app/admin/customer_routes.py)；[客户页面](../frontend/admin/src/Customers.tsx)；[迁移 0031](../alembic/versions/0031_first_release_phase2_grants.py)；[工单 03 测试](../tests/test_work_order_03.py) | 待浏览器 UI 走查 `birth-full` 重验查看留痕与告警展示、以及按引擎版本批量重算影子对比（生产前复核） | 后端负责人 / 前端负责人 / 超级管理员 |
| 卷 5 §4.12 · 推荐规则 | 修改系统推荐规则不改变推荐分区成员；后台预览与店铺实际排序一致（利润率维度本期禁用） | 待验证 | `merch_rules` 表已建，`app/storefront/catalog_order.py` 已实现排序与回落；2026-12-06 裁决 06 方案 A 批准首期沿用数据库初始规则，后台独立编辑/预览页延后至二期 | [裁决 06 记录](F2-DECISION-AND-SIGNOFF-PACK.md#裁决-06首期后台缺失-5-个次级模块与自助删户范围)；[迁移 0001](../alembic/versions/0001_schema.sql#L310-L322)；[排序实现](../app/storefront/catalog_order.py) | 需在工单 04/正式发布前核对数据库初始规则配置与线上排序一致性 | 后端负责人 / 运营负责人 |
| 卷 5 §4.13 · 促销与自动化全套 | 七板块组合、试运行、预算上限、毛利底线、未登记促销标出 | 二期 | 卷 6 §1.1 明确划归二期（首期仅内置“元素变化提醒”见 §4.14）；`promo_rules`/`promo_runs` 表及越界检测已建 | [F3 卷 5 台账](F3-acceptance.md#卷-5--管理工具)；[迁移 0001](../alembic/versions/0001_schema.sql#L833-L861) | 二期验收项；表与接口缺口见[第四节](#四二期功能的首期数据与接口要求核对) | 产品经理 |
| 卷 5 §4.14 · 营销触达（首期元素变化邮件） | 同周多触发仅发一封且按优先级；顺延下周发；退订回写；后台可查客户触达记录与 Klaviyo 同步状态 | 待验证 | 本地与 CI 已通过 `element_reminders` / `outreach_log` 频控与退订回写测试；**工单 06（`4c2f038` → `2dba109`，迁移 `0032`，Release Run `47743765440` / `47761117723`）已将真实 HTTPS `KlaviyoHttpTransport` 与 15 分钟 `sync_klaviyo_suppressions` 定时抑制轮询部署至 AWS staging（`KlaviyoOutreachEnabled` 默认关闭，公网保持严格 2 路径，裁决 04 方案 A 已定案）**；按裁决 06 方案 A，后台独立触达记录/配置页（`/admin/v1/outreach/*`）首期暂不单建 | [F3 2026-12-07 记录](F3-acceptance.md#aws-测试环境启动核验)；[裁决 04/06 记录](F2-DECISION-AND-SIGNOFF-PACK.md)；[Klaviyo 模块](../app/outreach/klaviyo.py)；[迁移 0032](../alembic/versions/0032_klaviyo_worker_grants.py)；[工单 06 测试](../tests/test_work_order_06.py)；[提醒测试](../tests/test_element_email.py) | ① 待 **E-3** 单独授权后使用独立 Klaviyo 测试账号完成 staging 端到端实测（发信→退订→下一轮成功轮询回写 `consents`→再次触发跳过）；② 后台独立触达查询/配置界面按裁决 06 方案 A 留待二期补齐，首期走参数/只读查询排查 | 运营负责人 / 后端负责人 |
| 卷 5 §4.15 · 会员与积分 | 积分流水汇总等于余额、退款扣回、过期作废、券包与生日券 | 二期 | 卷 6 §1.1 明确划归二期；`points_ledger`（只追加触发器）与 `coupons` 表已建 | [F3 卷 5 台账](F3-acceptance.md#卷-5--管理工具)；[迁移 0001](../alembic/versions/0001_schema.sql#L863-L888) | 首期须保订单留存完整（见卷 6 §1.3）；二期权限/接口缺口见[第四节](#四二期功能的首期数据与接口要求核对) | 产品经理 |
| 卷 5 §4.16 · 客服（首期直接转人工） | 从人工客服系统链接进入管理工具时权限照常生效；首期客服窗口直接转人工（AI 客服留二期） | 部分覆盖 | 2026-12-06 裁决 05 方案 A 选定首期原生 Shopify Inbox；**2026-12-07 完成 WO06 E-2 开发店未发布草稿 `#160807059646`（`Orfate v2.7.5`，`--nodelete --only` 精准推送，已发布主题 `Horizon` `#160759316670` 零改动）实测通过**：只读回读核实 `orfate_shopify_inbox_enabled=true` 与官方 Inbox App Embed（`shopify://apps/inbox/blocks/chat/841fc607-4181-4ad1-842d-e24d7f8bad6b`）已启用，页脚/商品页 `[data-open-support]` 触发原生浮窗收发消息并进入 Shopify Inbox 人工收件箱，`support.ts` 零出生/测算 PII 传递 | [F3 2026-12-07 E-2 实测](F3-acceptance.md#aws-测试环境启动核验)；[F2 V7 记录](F2-verification.md#shopify-和订单)；[客服触发脚本](../frontend/storefront/src/support.ts)；[工单 06 测试](../tests/test_work_order_06.py) | ① 正式店上线时需在正式店启用官方 Shopify Inbox 并复核人工客服跳后台深链权限；② 记录开发店实测发现的官方提示“Inbox 与市场驱动型发货不兼容”，供正式店发货/市场配置前复核 | 客服负责人 / 技术负责人 |
| 卷 5 §4.17 · 经营数据（首期仅订单与销售列表） | 销售数据与 Shopify 报表核对一致；页面无利润/毛利计算结果（完整经营看板留二期） | 部分覆盖 | 工单 03 已部署至 AWS staging（`2dba109` / `AdminTask:21`）并实测 `/admin/v1/sales/orders` 返回 `200 OK`、严格零利润/毛利/成本字段（`6b050b90846c43fdbe37c380ad0fdede`） | [F3 2026-12-07 实测](F3-acceptance.md#aws-测试环境启动核验)；[销售汇总路由](../app/admin/sales_routes.py)；[销售汇总页面](../frontend/admin/src/Sales.tsx)；[工单 03 测试](../tests/test_work_order_03.py) | 待在开发店/正式店与 Shopify 官方销售及退款报表逐单核对金额与币种一致 | 财务负责人 / 运营负责人 / 前端负责人 |
| 卷 5 §4.18 · 系统 | 全部卷 4 参数可修改且即时生效；锁定清单须两位超管通过；操作日志仅超管可见；告警/备份/紧急停止/AI 提示词版本 | 部分覆盖 | 后台已上线治理/审批/审计（`Governance.tsx`）、Shopify 同步（`ShopifySync.tsx`）、AI 版本管理（`ReadingAI.tsx`）、告警/备份状态/紧急停止及受控参数配置 `SystemSettings.tsx`；**`2dba109` 修复 `settings_routes.py` 查询 `admin_change_audit` 视图并在 staging（`AdminTask:21`）实测通过受控参数读写回滚、3 位超管锁定审批/加急/冻结与紧急停机解除** | [F3 2026-12-07 实测](F3-acceptance.md#aws-测试环境启动核验)；[受控参数路由](../app/admin/settings_routes.py)；[参数配置页](../frontend/admin/src/SystemSettings.tsx)；[工单 03 测试](../tests/test_work_order_03.py)；[管理根路由](../app/admin/routes.py) | 待在生产环境配齐 3 位真实超管与受控硬件密钥后复核操作日志与恢复演练日期展示 | 超级管理员 / 后端负责人 |
| 卷 5 §5.3 · 本地录入工具 | 同组样本预览与服务器计算逐位相同；单条非法整批退回；断网保留草稿；RAW 不离开本地 | 待验证 | 本地单元测试通过（`tests/test_intake.py`）；AWS staging `intake-test.zhonghaohao.win/healthz` 返回 200 | [F3 卷 5 台账](F3-acceptance.md#卷-5--管理工具)；[本地录入工具](../intake/)；[录入路由](../app/intake/routes.py)；[录入测试](../tests/test_intake.py) | 尚未由同事在真实录入电脑上使用真实 RAW 照片 + 色卡通过 Tailscale 跑完 `intake.local` 整批推送与服务端回读（属 T1 / 工单 05，暂列待处理） | 影棚录入负责人 / 技术负责人 |

### 1.6 卷 6 · 实施与运维（§4.6 安全测试、§4.7 恢复演练、§1.3 数据留存、§3 数据初始化、§6.1 首次上线）

| 手册章节 | 验收条件 | 状态 | 适用环境与版本 | 证据位置 | 缺口与下一步 | 验收角色 |
|---|---|---|---|---|---|---|
| 卷 6 §4.6 · 安全测试 | 外部端口扫描仅 2 路径；签名伪造；越权访问他人档案；数据库最小权限；日志无 PII；依赖漏洞扫描；上线前建议第三方渗透测试 | 部分覆盖 | 本地覆盖签名/越权/DB 权限/脱敏；staging F1 已验证公网 ALB 2 路径、外网 7 项探活、`gitleaks` 0 发现（Run `47610355664`）与 5 角色 + 4 账本触发器 | [F3 卷 6 台账](F3-acceptance.md#卷-6--上线核对)；[F3 staging F1 记录](F3-acceptance.md#aws-测试环境启动核验)；[预检证据校验](../tools/preflight/evidence.py)；[CI 扫描](../.github/workflows/ci.yml) | ① 缺容器镜像与 Python/Node 依赖 CVE 漏洞扫描纳入候选发布证据；② 缺正式生产环境外部端口扫描与渗透测试结论；③ 需在单一候选提交补跑完整 F1 并留档 | 安全负责人 / 运维负责人 |
| 卷 6 §4.7 · 恢复演练 | 隔离环境从异地对象锁备份恢复库与附件，启动 5 服务，跑卷 4 §4.8 与卷 2 用例，抽查密文解密，核对 RPO ≤ 5 分钟、RTO ≤ 8 小时 | 部分覆盖 | 本地 `8828f90` 完整 5 服务恢复（`12.609s`）；2026-12-06 AWS staging B2 `COMPLIANCE` 对象锁真实备份 + 离线 `age` 解密恢复至空库（`2.476s`，`alembic=0029`） | [恢复演练记录](Recovery-drill.md)；[F3 卷 6 台账](F3-acceptance.md#卷-6--上线核对)；[拉取脚本](../infra/aws/pull_backup.py) | ① 12-06 staging 样本为 `0029`（早于 `0030` 上线）且未对恢复库拉起 5 服务和抽验密文解密；② 生产 RDS PITR（14 天、RPO ≤ 5m）及生产异地桶/离线密钥恢复须在生产上线前实测签署（见[第三节](#31-数据库迁移-0030-vs-staging-0030-vs-离线恢复样本-0029)与[第五节](#五已完成演练证据保留与覆盖范围说明)） | 运维负责人 / 安全负责人 |
| 卷 6 §1.3 · 首期数据留存核对 | 订单镜像完整留存客户、订单号、付款时间、明细实付、运费税费分列、退款取消、为谁购买；访客下单同邮箱登录归户；生日/亲友/持有/同意完整留存 | 部分覆盖 | 本地与开发店补拉实测 `audit_order_retention` 0 缺项；`accounts.py` 已实现 `claim_local_orders` 登录后归户；2026-12-06 staging F1 9 项 DB 检查中有 2 项受 12-04 V10c 合成数据影响 | [F3 卷 6 台账](F3-acceptance.md#卷-6--上线核对)；[留存审计工具](../tools/audit_order_retention.py)；[归户实现](../app/storefront/accounts.py#L163)；[预检 DB 逻辑](../tools/preflight/database.py#L301-L309) | ① 需清理 staging 遗留合成数据并重新对 `retention.orders` 与 `catalog.piece_numbering` 跑出 0 缺项报告；② 生产候选上线前与首笔真实交易后在只读副本运行 `audit_order_retention` 留证 | 数据/财务负责人 / 后端负责人 |
| 卷 6 §3 · 数据初始化 | 3 位超管→组织权限→四库→真实作品构成（五行全有主导款）→生产入库编号→参数→品牌/政策/AI 英文文案 | 部分覆盖 | 开发店/staging 已具备 5 款五行手串主导款全覆盖（木1/火1/土1/金1/水1）与全站零 404 内页，但全为测试合成素材且仅 1 位超管 | [F3 卷 6 台账](F3-acceptance.md#卷-6--上线核对)；[F3 12-06 上线记录](F3-acceptance.md#aws-测试环境启动核验)；[T1 清单](../docs/T1-AND-LAUNCH-CHECKLIST.md) | 生产环境初始化须严格经管理工具与录入工具录入真实数据（严禁直写库），涵盖 3 位超管、真实天然石四库、真实商拍目录、连续号段与全套正式文案 | 运营负责人 / 超级管理员 |
| 卷 6 §6.1 · F4 回退与 F5 72h 值守准备 | 一键回退镜像/主题/可逆迁移；正式店发布后 24/48/72h 日报采集与值守 | 部分覆盖 | staging 已实测 F4 镜像回退/滚回（`197.13s`/`197.29s`）及 F5 真实 24h UTC 窗口日报生成（`role_admin`，`alb_target_5xx_pct=0.1859%`、`ai_fallback_pct=0.0%`） | [F4 回退记录](F4-rollback.md#aws-测试环境实地回退演练记录2026-12-06)；[F5 值守演练](F5-launch.md#aws-测试环境日报实地演练2026-12-06)；[日报工具](../tools/launch_summary.py) | ① 正式店发布主题切换回退与生产 RDS PITR 建新库待生产前签署；② 生产日报须切换至只读副本 `role_readonly` 并自正式发布时刻起连跑 24/48/72h | 技术负责人 / 运维负责人 |

### 1.7 F2 商业、法务与上线前治理签署条目（纳入首期上线关口）

| 手册章节 | 验收条件 | 状态 | 适用环境与版本 | 证据位置 | 缺口与下一步 | 验收角色 |
|---|---|---|---|---|---|---|
| 卷 6 §6.1 / F2 V2b | 正式支付网关开通及逐单手续费核对（支付与退款各 1 笔实单对账） | 待签署 | 正式店（未开通）；开发店仅用 Bogus 测试网关 | [F2 V2b](F2-verification.md#shopify-和订单) | 见[第二节](#二f2-商业与法务签署清单) | 财务负责人 / 店铺运营 |
| 卷 6 §6.1 / F2 V8b | 美国各州销售税配置、多州税务合规及 IRS 税务留存年限书面确认 | 待签署 | 正式店（未配置）；开发店税率设为 `0` | [F2 V8b](F2-verification.md#法务网络和灾备)；[配置模板](../.env.example#L18) | 见[第二节](#二f2-商业与法务签署清单) | 财务负责人 / 税务顾问 |
| 卷 6 §6.1 / D9 / D7 / D25 | 包邮门槛、运费模板、部分取消退款、发货前取消手续费及售后退换修政策参数定案 | 待签署 | 正式店（未定案）；staging 暂用测试运费 USD 8.00 与默认取消阈值 | [F2 V3a/V3b](F2-verification.md#shopify-和订单)；[T1 清单](../docs/T1-AND-LAUNCH-CHECKLIST.md#二正式上线前商业内容与法务确认f2-开放项) | 见[第二节](#二f2-商业与法务签署清单) | 运营负责人 / 售后负责人 |
| 卷 6 §6.1 / D10 / 补充 05 | 正式政策页（退换货、隐私、服务条款、亲友授权、会员历史积分口径）及各州隐私退出链接/GPC/像素声明 | 待签署 | 正式店（未发布）；开发店仅为测试占位页 | [F2 补充 05](F2-verification.md#各卷其余核实项)；[T1 清单](../docs/T1-AND-LAUNCH-CHECKLIST.md#二正式上线前商业内容与法务确认f2-开放项) | 见[第二节](#二f2-商业与法务签署清单) | 法务负责人 / 品牌负责人 |
| 卷 6 §6.1 / D31 | Shopify 订单/发货/退款通知模板（按卷 1 视觉规范）及事务邮件/短信服务商选型（D31） | 待签署 | 正式店（未定制）；D31 未选型 | [F2 补充 08](F2-verification.md#各卷其余核实项)；[卷 4 §11.2 依据](F2-verification.md#各卷其余核实项) | 见[第二节](#二f2-商业与法务签署清单) | 店铺运营 / 技术负责人 |
| 卷 4 §11.5 / F2 V4 | 首发承运商确认、真实运单 `DELIVERED` Webhook 回传验证及无回传自动签收天数确认 | 待签署 | 开发店仅验证 `fulfillmentCreate` 写 UPS 测试运单号，无真实送达回调 | [F2 V4](F2-verification.md#shopify-和订单)；[F3 发货实测](F3-acceptance.md#本地交易演练) | 见[第二节](#二f2-商业与法务签署清单) | 物流负责人 / 技术负责人 |
| 卷 4 §12/§14 / V6 / V8a / V11a / 补充 06 | 隐私合规与三地灾备签署：DOJ 跨境与三地存放国家（D22）、短信书面同意（V6）、受保护客户数据授权（V11a/V11b）、数据泄露通知矩阵（补充 06）、主密钥分持（D23） | 待签署 | 测试环境仅单美东区 + B2 `us-east-005` + 单机离线私钥；生产未签署 | [F2 法务网络和灾备](F2-verification.md#法务网络和灾备)；[F2 补充 06](F2-verification.md#各卷其余核实项) | 见[第二节](#二f2-商业与法务签署清单) | 法务负责人 / 安全负责人 / 运维负责人 |
| 卷 6 §3 / D14 / D17 | 正式天然石商品实拍图、品牌页/FAQ/Journal 中英文正式定稿、Shopify 托管页译文复核及实体随机码卡/刻字物料 | 待签署 | 开发店当前 5 款手串均为生成样图，内页为测试译文 | [项目状态](../docs/PROJECT_STATUS.md#已完成和已验收)；[T1 清单](../docs/T1-AND-LAUNCH-CHECKLIST.md#二正式上线前商业内容与法务确认f2-开放项) | 见[第二节](#二f2-商业与法务签署清单) | 品牌内容负责人 / 设计负责人 |
| 卷 6 §2.1 / F2 V9a / 补充 08 | 生产治理与采购签署：GitHub Pro/Team 升级（`main` 保护 + `production` 人工审批）、生产独立 AWS 账号与 7 栈参数、Tailscale 商用套餐与网络锁（V9a）、云/监控/地图/打包台合同留档（补充 08） | 待签署 | 当前私有免费 GitHub 仓库调用分支保护返回 HTTP 403；生产 AWS 未建栈 | [F2 CI/CD 复核](F2-verification.md#法务网络和灾备)；[F2 V9a / 补充 08](F2-verification.md#各卷其余核实项)；[T1 清单](../docs/T1-AND-LAUNCH-CHECKLIST.md#三github-保护与生产-aws-建栈参数清单) | 见[第二节](#二f2-商业与法务签署清单) | 项目负责人 / 采购负责人 / 运维负责人 |

---

## 二、F2 商业与法务签署清单

### 2.1 首期上线前必须签署的商业、内容与法务项

| 签署类别 | 关联编号 | 待决定事项 | 责任岗位 | 所需材料 | 签署条件 | 当前状态 |
|---|---|---|---|---|---|---|
| **正式支付与逐单手续费** | V2a、V2b | 确定正式店 Shopify 套餐（Basic 或更高）、启用支付网关（Shopify Payments 等）、逐单支付与退款手续费采集口径及会计软件直连方案 | 财务负责人、店铺运营、Shopify 技术负责人 | 正式店账单/套餐确认截图；1 笔真实支付 + 1 笔真实退款的 `OrderTransaction.fees` 与 `ShopifyPaymentsBalanceTransaction` 核对表 | 金额、币种、净入账与费用归集在财务报表与后台订单镜像间 0 差额，双方书面签字 | 待签署 |
| **税务** | V8b、卷 6 §6.1 | 确认美国各州销售税征收范围与 Shopify Tax 配置；确定联邦/州税务记录留存年限（核实手册“约 7 年”基线）及删户匿名化后必须保留的字段清单 | 财务负责人、税务顾问、法务负责人 | 美国各州经济联结（Nexus）清单；税务顾问出具的留存年限与匿名化留存字段书面意见 | Shopify 正式店结账试算税额核对无误；税务留存年限与匿名化规则写入 `settings` 及隐私政策 | 待签署 |
| **运费与取消/售后政策参数** | D7、D9、D25、V3a、V3b | 确定包邮门槛、基础运费、部分取消运费退款口径、已付款未发货超月免费 3 次后的取消手续费（D7）、退货期限与运费承担、礼物退货退款去向、维修与串珠免费重串政策（D25）、换货补退差价规则 | 店铺运营、售后负责人、财务负责人 | 运费模板配置清单；取消与售后政策参数表（含明确金额/天数/免责条款） | Shopify 正式店运费模板与后台参数完全对齐；开发店/预发完成超免费次数取消与退换差价测试 | 待签署 |
| **政策页与隐私声明** | D10、补充 05 | 定稿并发布退换货政策、隐私政策、服务条款、亲友授权措辞、会员历史积分补录条款口径；明确美国各州（如 CCPA/CPRA）“不出售/不共享”退出链接、GPC 响应与实际分析/广告像素清单 | 法务负责人、品牌内容负责人、店铺 QA | 律师审定版英文（及如启用中文则含中文）政策全文；Shopify Customer Privacy 横幅、GPC 与像素加载前后抓包记录 | 正式店全部政策 URL 可访问且纳入页脚与结账页；同意前零营销像素加载、GPC 生效经 QA 留证 | 待签署 |
| **通知模板与事务通道** | D31、卷 4 §11.2、卷 6 §6.1 | 按卷 1 设计规范定稿 Shopify 订单确认、发货、退款、取消通知模板；选定事务邮件与短信服务商（Postmark / AWS SES / Twilio 等）用于账户安全与后续通知 | 店铺运营、设计负责人、技术负责人 | 定制后的 Shopify 通知模板预览截图（含测试订单实发邮件）；D31 服务商功能/定价/DPA 与发信域 SPF/DKIM/DMARC 配置记录 | 实发订单/发货/退款邮件版式与文案无错漏；如启用 D31 服务商则完成域名认证与送达率验证 | 待签署 |
| **承运商与送达回传** | V4、D24、卷 4 §11.5 | 确定首发承运商清单；核验承运商在 Shopify `fulfillments/update` 中是否稳定回传 `DELIVERED`；确定无回传时的自动确认签收天数（当前默认 `14` 天）；确定监控打包台采购方案（D24） | 物流负责人、运营负责人、技术负责人 | 首发承运商清单与真实运单测试日志（覆盖 `IN_TRANSIT`→`DELIVERED`、乱序/重放）；自动确认天数确认书；打包台方案选型说明 | 至少 1 笔真实运单验证送达回调推动持有加入，或书面批准兜底自动签收天数与手机网页扫码降级作业方案 | 待签署 |
| **隐私、跨境与灾备合规** | V6、V8a、V11a、V11b、D20、D22、D23、补充 06、补充 08 | 书面决定数据库三份存放国家（D22）并评估美国 DOJ 数据安全规则跨境限制（V8a）；律师确认换手机号继承短信授权的 TCPA 合规性（V6）；确认正式店与自建应用同组织归属及受保护客户数据授权（V11a/V11b）；签署美国各州数据泄露通知矩阵（补充 06）；确定生产 KMS 离线主密钥 3 份 2/3 保管人（D23）及 Tailscale 商用套餐/网络锁（V9a）与全部供应商合同/退出条款（补充 08） | 法务负责人、安全负责人、运维负责人、采购负责人 | D22 三地位置与访问人员清单；V6 律师意见书；V11a/V11b Shopify 组织与授权截图；各州数据泄露响应时限矩阵；D23 离线密钥分持演练记录；各外部服务商（AWS/B2/Tailscale/AI/地图/监控/客服）报价与 DPA 归档 | 以上全部书面文件经对应负责人签字归档，且与生产 7 栈部署参数、离线密钥保管流程完全一致 | 待签署 |
| **正式商品实拍照片与实物物料** | 卷 6 §3、§9.1–9.2、D14 | 完成首期全部上架天然石作品的 5600K 影棚主图与单件实拍图（替换测试生成样图）；定案随机码卡片印刷规格、二维码落地页规范与作品刻字方式（D14） | 设计负责人、影棚拍摄负责人、供应链/运营负责人 | 正式作品实拍图包（通过深色模式像素比对与 4:5 规格检查）；实体随机码卡与刻字打样实拍及扫码查验记录 | 全目录正式商品图在正式店加载无色偏、五行每行至少 1 款主导作品实拍到位；实体卡片防伪扫码通过 | 待签署 |
| **全站中英文业务文案** | D2、D12、D13、D15、D17、D19、卷 6 §3 | 定稿全站英文（及若开放中文则含中文）品牌页（About / How It Works / Our World / FAQ / Journal）、产品描述、无属性分隔线（D2）、不契合按钮（D19）、“为 TA 购买”日期表述（D13）、Logo/过渡元素（D15）、AI 提示词与预写文案；复核 Shopify 托管登录/结账页译文 | 品牌内容负责人、产品经理、设计负责人 | 全部页面与文案定稿对照表；AI 提示词与预写文案审核稿（确认符合卷 0 §5 第 13 条无玄学/无恐惧/无疗效承诺）；托管页截图 | 逐页核对零占位符、零误导性/焦虑性用语、关键导航与错误码文案 100% 覆盖 | 待签署 |

### 2.2 需要项目负责人裁决的手册差异（单列）

| # | 差异主题 | 手册规范基线 | 仓库/测试环境现状 | 影响与风险 | 需项目负责人裁决的问题 |
|---|---|---|---|---|---|
| 1 | **视觉与交互蓝本版本** | 卷 0 §1.5、卷 1 `v1.0.4`、卷 3 `v1.0.3` 规定蓝本为 `Orfate_店铺预览_v2.6.html`（仓库 [README](../README.md) 曾引 `v2.7.5`） | 2026-12-05 阶段 3 前台主题（`bab16bc`→`6d41048`）与后台 UI（`c46f3c4`）均已按 `Orfate_店铺预览_v4.7.html` 完成 1:1 升级；`design_baseline.json` 仍沿用卷 1 `v1.0.4` 36 组变量；264 张截图停留在旧版 | 验收时设计与 QA 对齐口径分裂（按 `v2.6` 还是 `v4.7` 判错） | 是否正式批准以 `v4.7` 取代 `v2.6` 作为首期视觉与交互蓝本，并同步安排卷 1/卷 3 升版与新截图基准生成？ |
| 2 | **首期对外展示语言（D17）** | 卷 0 §2.1、卷 4 §3.2 规定“展示语言为英文，首发只有 `en`”（D17 待决） | 开发店已启用 `/zh` 简体中文路由、导入 28 条商品/页面 `zh-CN` 译文，且上线了中英文双语 DeepSeek 流式 AI 解读（`e0cd63d`） | 若首期对外开放 `/zh`，则全部品牌页、政策页、托管结账页与错误文案须双语同时通过验收；若首期仅对外开放 `en`，则上线前须关闭正式店中文发布渠道 | 正式裁决 D17：正式店首期仅对顾客开放英文（中文仅内部/后续开放），还是中英文双语同步首发？ |
| 3 | **二期接口首期建设口径** | 卷 6 §1.1 规定“全部功能的数据表与接口在首期就按卷 4 完整建好，第二期只是打开功能开关并补上界面，不改数据结构” | 仓库已在 `0001_schema.sql` 建齐绝大多数二期表，但**几乎全部二期业务接口路由（分享、定制、促销、会员、礼物通知、AI 客服、多地址）尚未实现**（详[第四节](#四二期功能的首期数据与接口要求核对)） | 若按字面严守卷 6 §1.1，则首期上线前须额外开发大量未启用接口；若调整为“首期建齐表结构与开关边界、二期补接口与页面”，则需书面豁免/修订卷 6 §1.1 | 裁决首期是接受“数据结构首期就位 + 二期补齐接口与界面”，还是必须在首期补齐全部二期接口（或至少补齐 `points_ledger` 权限与缺失字段）？ |
| 4 | **公网两路径边界 vs Klaviyo 退订入口** | 卷 0 §3.4、卷 4 §2.1 强制“公网仅开放 `/proxy/*` 与 `/webhooks/shopify` 两个路径”；F1 `evidence.py` 硬编码此白名单 | 本地已在 `app/storefront/email_preferences.py` 实现 `POST /webhooks/klaviyo`，但 AWS `services.json` 未开放该路由，且 Klaviyo System Webhooks 仅限高阶计划/合作伙伴 | 公网边界与退订回写方案直接冲突，且影响 F1 安全检查结论 | 裁决方案 A（放宽公网白名单增开 `/webhooks/klaviyo` 并升级 Klaviyo 计划）vs 方案 B（坚持公网两路径不变，改由 Worker 定时轮询 Klaviyo Suppression List / 依赖 Shopify 营销同意回写 + 自建免登录偏好中心）？ |
| 5 | **超级管理员人数与测试治理** | 卷 0 §5 第 15 条、卷 5 §3.4 规定设 **3 位**超级管理员（锁定清单须 2 人通过、第 3 人可加急、2 人可冻结被盗超管） | AWS staging 当前仅初始化 1 位超管 `owner-test`，无法实测双人审批与加急/冻结路径 | 上线前缺少真实环境双人治理与硬件安全密钥演练证据 | 是否授权在 staging 补建第 2、3 位测试超管完成闭环演练，并确定生产 3 位真实超管及硬件安全密钥清单？ |
| 6 | **首期后台缺失的 5 个次级模块范围** | 卷 6 §1.1 首期管理工具列明含“客户与档案、推荐规则、系统（全参数）、经营数据（首期订单与销售列表）、营销触达” | 当前后台已上线核心 9 模块，但上述 5 项尚未建齐独立后台页面/接口（见[1.5 节](#15-卷-5--管理工具与本地录入工具各模块验收行与-53首期范围内各模块)） | 运营与客服在首期上线后可能缺少后台查客户/删户、调推荐权重、改通用参数及查触达/销售汇总的操作界面 | 逐项裁决哪些为首期上线前必补（建议必补：客户删户与重验查询、首期销售汇总、通用参数配置），哪些可降级为只读 SQL/工单代办延后？ |
| 7 | **App Proxy 60s 限制与 AI 轮询定案** | 卷 4 §10.2 建议 1 秒轮询 `GET /v1/readings/{id}/text?after=n`，同时标注“核实是否支持流式响应” | V10c 已实证 Shopify App Proxy 超时上限约 55–65 秒，当前采用轮询增量读取已稳定通过 EN/ZH 实测 | 无需新增公网入口即可稳定规避 60s 限制 | 确认将“1 秒轮询 + 同步代理接口远低于 60s”列为正式定案，关闭流式代理核实项 |

### 2.3 Klaviyo 退订闭环与人工客服选型（现有证据与缺口）

| 专项 | 现有仓库与实测证据 | 明确缺口 | 关闭条件与责任人 |
|---|---|---|---|
| **Klaviyo 退订闭环**（卷 4 §11.1、卷 5 §4.14、F2 补充 07） | ① 2026-12-06 裁决 04 方案 A 定案：**坚持公网 2 路径不变，由 Worker 定时拉取 Klaviyo Suppression List 回写 `consents`**；<br>② 迁移 [`0023_element_email.py`](../alembic/versions/0023_element_email.py) 已建齐表结构；<br>③ 工单 06 已在 [`app/outreach/klaviyo.py`](../app/outreach/klaviyo.py) 实现真实 HTTPS `KlaviyoHttpTransport`（`POST /profile-import/`、`POST /events/`、`POST /profile-suppression-bulk-create-jobs/`、`GET /profiles/` 15 分钟分页轮询退订/垃圾邮件抑制回写 `consents` + `klaviyo_unsubscribe_receipts` 去重、禁含出生/评分字段护栏与错误零密钥泄漏）；<br>④ [`app/tasks/__init__.py`](../app/tasks/__init__.py) 新增每 15 分钟 `klaviyo-suppression-poll` 任务，[`infra/aws/services.json`](../infra/aws/services.json) 新增默认关闭的 `KlaviyoOutreachEnabled` 与受控密钥注入 `ORFATE_KLAVIYO_API_KEY`；<br>⑤ [`tests/test_work_order_06.py`](../tests/test_work_order_06.py) 与 [`tests/test_aws_release.py`](../tests/test_aws_release.py) 单测全绿。 | ① 运营尚未提供真实 Klaviyo 测试/正式账号 API Key 与配置好的英文模板；<br>② 尚未在 AWS staging 注入 `ORFATE_KLAVIYO_API_KEY`、开启 `KlaviyoOutreachEnabled=true` 跑通实网发信与 15 分钟拉取退订闭环。 | ① 运营开通测试/正式 Klaviyo 账号并配置英文模板，通过 Secrets Manager 注入 `ORFATE_KLAVIYO_API_KEY`；<br>② 在 staging 开启 `KlaviyoOutreachEnabled=true` 跑通“触发元素变化→发信→点免登录偏好页/退订→定时拉取回写 `consents`→不再发信”闭环。<br>**责任人**：运营负责人 + 云安全 + 后端负责人 |
| **人工客服选型**（卷 4 §11.3、卷 5 §4.16、F2 V7） | ① 2026-12-06 裁决 04 方案 A 选定首期直接采用 **Shopify Inbox 原生浮窗**（不自建聊天窗口、严禁传递出生信息）；<br>② 工单 06 已在主题 [`settings_schema.json`](../frontend/storefront/theme/config/settings_schema.json)、[`footer.liquid`](../frontend/storefront/theme/sections/footer.liquid)、[`product.liquid`](../frontend/storefront/theme/sections/product.liquid) 与 [`support.ts`](../frontend/storefront/src/support.ts) 新增 `orfate_shopify_inbox_enabled` 开关与原生浮窗触发（含 FAQ 回落与零 PII 校验），Theme Check 81/81 零违规、`design-audit.mjs` 1,527/1,527 全过。 | ① 开发店/正式店尚未在 Shopify 后台安装启用官方 Shopify Inbox App Embed 并推送最新草稿主题 `#160807059646`；<br>② 尚未在真实开发店实测顾客触发原生 Inbox 对话、人工接单及深链回后台权限边界。 | ① 在开发店/正式店安装启用 Shopify Inbox App Embed 并在草稿主题开启 `orfate_shopify_inbox_enabled`；<br>② 实测访客/登录顾客发起咨询→人工接单→深链回后台受权限约束。<br>**责任人**：客服负责人 + 技术负责人 |

---

## 三、三处口径差异专项复核

### 3.1 数据库迁移 `0031`、staging `0031` 与 B2 离线恢复样本 `0031`（工单 04 已闭环）

| 维度 | 记录版本 | 对应提交 / 证据位置 | 核实事实 | 结论 |
|---|---|---|---|---|
| **仓库 Alembic 迁移** | `0031`（head） | [`alembic/versions/0031_first_release_phase2_grants.py`](../alembic/versions/0031_first_release_phase2_grants.py)（提交 `804e315`） | 在 `0030` 基础上补齐 `points_ledger` 四角色 `SELECT` 授权、`uq_points_ledger_historical_backfill` 索引及 `delete_customer_account` 函数；[`docs/ARCHITECTURE.md`](../docs/ARCHITECTURE.md#L36) 已同步为 `0031`。 | **已一致** |
| **AWS Staging RDS** | `0031` | `Orfate AWS release` Run `47725190537`（`test` 阶段 8m3s 成功，提交 `804e315`）；[F3 12-07 记录](F3-acceptance.md#aws-测试环境启动核验) | 执行 `alembic upgrade head` 升至 `0031`，5/5 ECS 与 3/3 ALB 目标健康，私网探活新路由全部返回 `401` 鉴权拦截。 | **已一致** |
| **B2 离线恢复演练样本** | `0031` | [恢复演练记录](Recovery-drill.md#测试环境-0031-异地备份与-55-隔离全链路恢复实测2026-12-07工单-04) | 2026-12-07 手动触发 `BackupTask`（`3d127e3aa2464020a50384b4e589bca1`）生成 `database/daily/2026-12-07/010445.dump.age`，经 `pull_backup.py` 校验 `COMPLIANCE` 锁与 SHA-256，内存解密+恢复 `0.42s`，确认 `alembic_version = 0031`、解密 `readings.result_enc` 成功并拉起全部 5 进程（`9.26s`，总 RTO `37.661s`，满足 F1 `backup.recovery_drill` 5/5 项）。 | **已闭环（差异清零）** |

### 3.2 Shopify `orfate-dev-12` 的 `17` / `21` 项权限记录差异（工单 04 已查明并统一）

- **2026-12-07 只读回读实证**（`orfate-dev-bpug5ck1.myshopify.com`，App `Orfate Dev` `gid://shopify/App/453352062977`，Installation `gid://shopify/AppInstallation/738448179390`，Admin GraphQL `2026-10`）：
  1. `currentAppInstallation.accessScopes` 精确返回 **21 项**：`9` 项 `write_*`（`write_app_proxy`、`write_draft_orders`、`write_files`、`write_fulfillments`、`write_inventory`、`write_merchant_managed_fulfillment_orders`、`write_orders`、`write_products`、`write_publications`）+ Shopify 自动伴生展开的 `9` 项对应 `read_*` + `3` 项只读（`read_customers`、`read_discounts`、`read_locations`）；
  2. OAuth Token `scope` 字段返回去重最小集合为 **12 项**（`9` 项 `write_*` + `3` 项只读）；
  3. 历史文档曾手算 `13 + 4 = 17` 项系未计入 Shopify 自动伴生展开所致；现已将 [`docs/PROJECT_STATUS.md`](../docs/PROJECT_STATUS.md#L14)、[`acceptance/F3-acceptance.md`](F3-acceptance.md#L231) 与 [`acceptance/AWS-staging-handoff.md`](AWS-staging-handoff.md#L132) 统一为 **21 项展开权限（对应 OAuth 最小去重 12 项）**；
  4. 同步回读确认 **6 条业务 Webhook**（`CUSTOMERS_UPDATE`、`DISCOUNTS_UPDATE`、`FULFILLMENTS_UPDATE`、`INVENTORY_LEVELS_UPDATE`、`ORDERS_PAID`、`PRODUCTS_UPDATE`）均指向 `https://api-test.zhonghaohao.win/webhooks/shopify`。
- **结论**：**已闭环（差异清零）**。

### 3.3 F1 只读总检（`tools/preflight`）统一候选提交归档（提交 `804e315`，2026-12-07）

2026-12-07 针对单一候选提交 `804e3152804bad81bd9a608e58826f53c6de842d`（`Orfate CI` Run `47673035720`、`Orfate AWS release` Run `47725190537`）完成全量 17 项 `tools/preflight --environment staging` 核验（8 项非库 + `design.variables` 来自实时 AWS/B2/CI/主题；9 项 DB 检查由 `role_readonly` 跑在同一刻落盘的 `0031` 恢复库 `database/daily/2026-12-07/010445.dump.age` 上）：**`14 pass / 3 fail / 0 unverified`**。

| 检查项（共 17 项） | 类别 | `804e315` 统一结果 | 实测详情与生产前要求 |
|---|---|---|---|
| `configuration.runtime` | 非库（证据） | **fail（staging 预期）** | 59/59 项比对完成，仅 `database_pitr_days = 1`（测试免费层）vs 生产基线 `14` 天 |
| `security.public_routes` | 非库（证据） | **pass** | 公网 ALB 严格仅放行 2 路径（`/proxy/v1/*`、`/webhooks/shopify`） |
| `security.perimeter` | 非库（证据） | **pass** | 7 项公网探活（`/`、`/admin/v1`、`/intake/v1`、`/healthz`、`/openapi.json` 均 `404`；`/proxy/v1/me` `403`；`POST /webhooks/shopify` `401`）+ 安全组 + 0 其他公网 ALB |
| `security.secrets` | 非库（证据） | **pass** | 7 组 Secrets Manager（含最新 `ORFATE_LOCAL_PIECE_LOOKUP_KEY` 与 `ORFATE_AI_API_KEY`）版本与任务注入 0 问题 |
| `security.repository_scan` | 非库（证据） | **pass** | 同提交 `804e315` CI Run `47673035720` `gitleaks` 全历史扫描 0 发现 |
| `backup.object_lock` | 非库（证据） | **pass** | `2026-12-07/010445` DB（30d）与媒体清单（730d）`COMPLIANCE` 锁定校验通过 |
| `backup.recovery_drill` | 非库（证据） | **pass** | `0031` 隔离恢复 5/5 项全绿（`database`/`media`/`services`/`decrypted_fields`/`smoke_tests`，RTO `37.661s`） |
| `design.variables` | 非库（主题） | **pass** | `804e315` 候选 `orfate.css` 36 组合 1,527 项比对 0 差异 |
| `configuration.database` | 数据库（9 项） | **pass** | 0 偏差 |
| `configuration.approvals` | 数据库（9 项） | **pass** | 6 类审批规则全匹配 |
| `catalog.composition` | 数据库（9 项） | **pass** | 0 异常构成 |
| `catalog.element_coverage` | 数据库（9 项） | **pass** | 木 1 / 火 1 / 土 1 / 金 1 / 水 1 全覆盖 |
| `catalog.piece_batches` | 数据库（9 项） | **pass** | 0 断链 |
| `catalog.piece_numbering` | 数据库（9 项） | **fail（staging 合成数据）** | 精确查明为 12-04 V10c 合成测试件 `V10C-QA-20261204-1`、`V10C-QA-20261204-2`、`V10C-QA-20261204-3`（`number=NULL`） |
| `security.database_roles` | 数据库（9 项） | **pass** | 5 角色 + 4 账本触发器 0 问题（实证 `0031` 授权合规） |
| `backup.latest` | 数据库（9 项） | **pass** | `backup_status` 与 `media_backup_status` 均在 26h 内 `ok` |
| `retention.orders` | 数据库（9 项） | **fail（staging 合成数据）** | 登记订单 3 笔，精确查明仅 12-04 合成单 `OF-CA9035AB59734C168362736995DB2DC3` 缺 `paid_lines`；其余 2 笔真实测试单 0 缺项 |

- **结论**：staging 口径差异与 `unverified` 全部清零（`0 unverified`）；生产上线前须在生产独立只读副本（`role_readonly` + `sslmode=verify-full` + 14 天 PITR + 零合成测试数据）达到 **17/17 `pass`**。

---

## 四、二期功能的首期数据与接口要求核对

> 规范依据：**卷 6 §1.1**（“全部功能的数据表与接口在首期就按卷 4 完整建好，第二期只是打开功能开关并补上界面，不改数据结构”）。以下逐项核对仓库（`a6168f0`）对卷 4 §3.3、§4.5、§5.4、§7 的实际落地情况。

### 4.1 二期功能到迁移、模型、路由与功能开关的映射表

| 二期功能（卷 6 §1.1） | 卷 4 要求（表 / 接口 / 任务） | 现有迁移与表结构 | 现有模型 / 路由 / 功能开关 | 已确认缺失项（精确到表/字段/约束/权限/接口） | 核对结论 |
|---|---|---|---|---|---|
| **1. 好友分享与关联** | 表：`shares`、`share_settings`、`share_codes`、`profiles.source`/`linked_share_id`；<br>接口：`/v1/sharing/settings`、`/v1/sharing/codes`、`/v1/sharing/requests`、`.../approve`、`/v1/sharing/{id}/link`、`/v1/sharing/sync`、`DELETE /v1/sharing/{id}` | [`0001_schema.sql`](../alembic/versions/0001_schema.sql#L186-L227) 已完整建表、外键 `fk_profiles_linked_share_id` 及索引；[`0001_grants.sql`](../alembic/versions/0001_grants.sql) 已授 `role_storefront`/`role_admin`/`role_worker` 权限；[`0015_profile_home.py`](../alembic/versions/0015_profile_home.py#L66) 清理任务已联动撤销 `shares` | `app/profiles/__init__.py` 为空文件（0 字节）；`app/storefront/` 与 `infra/aws/services.json` **无任何 `/v1/sharing/*` 路由与分享功能开关** | **表约束缺口**：`shares` 缺少 `(profile_id, recipient_customer_id)` 活跃唯一索引（防重复有效分享）；<br>**接口全缺**：缺少 7 组 `/proxy/v1/sharing/*` 路由及共享档案按 `visibility` 裁剪的服务层逻辑与功能开关 | 表基本就位，**接口与开关缺失** |
| **2. 定制（设计工作台、工单、店铺定制页）** | 表：`custom_orders`、`custom_designs`、`material_reservations`；<br>接口：`/v1/custom`、`GET /v1/custom/{no}`、`confirm-design`/`revise`/`confirm-finished`、`/admin/v1/workbench/*`（实时面板/替换建议）、`/admin/v1/custom/*`；<br>任务：报价 14 天过期、成品 3 天自动确认 | [`0001_schema.sql`](../alembic/versions/0001_schema.sql#L429-L441) 与 [L716–L755](../alembic/versions/0001_schema.sql#L716-L755) 已建三表及外键 `fk_material_reservations_custom_order_id`；[`0015_profile_home.py`](../alembic/versions/0015_profile_home.py#L57) 清理函数保护被 `custom_orders` 引用的记录；[`app/admin/workspace.py`](../app/admin/workspace.py#L24-L25) 已登记模块与搜索键 | `app/custom/__init__.py` 为空（0 字节）；`app/algorithms/workbench.py` 仅封装产品构成预检，未封装 `live_panel()`/`swap_suggestions()`/`auto_schemes()`；**无 `/proxy/v1/custom*`、`/admin/v1/custom*` 路由与“暂停接单”开关** | **表字段缺口**：① `custom_orders` 缺少关联正式订单的 `order_id bigint REFERENCES orders(id)` 及 `finished_images jsonb`、`finished_sent_at timestamptz`（卷 5 §4.7 成品 3 天自动确认必需）；② `custom_designs` 缺少显式 `reading_id`、`engine_version`、`composition_code_version` 列（卷 2 §7.3）；<br>**接口与任务全缺**：缺全部客户/管理定制接口、预留转领用服务及定时任务 | 表基本就位但缺 2 处字段，**接口/算法封装/任务缺失** |
| **3. 促销规则与自动化全套**（首期仅内置元素变化提醒） | 表：`promo_rules`、`promo_runs`；<br>接口：`/admin/v1/promotions/*`（七板块规则、可执行性检查、试运行、上下线）；<br>任务：自动化规则执行、每 10 分钟预算监控 | [`0001_schema.sql`](../alembic/versions/0001_schema.sql#L833-L861) 已建两表；[`0014_storefront_catalog.py`](../alembic/versions/0014_storefront_catalog.py#L18-L25) 已建 `storefront_catalog_promotions` 视图供店铺读促销展示；[`app/shopify/mutations.py`](../app/shopify/mutations.py) 有部分折扣变更模板 | `app/promotions/__init__.py` 为空（0 字节）；**无 `/admin/v1/promotions/*` 路由、无七板块规则可执行性校验/试运行服务、无预算监控任务与独立开关** | **表字段缺口**：`promo_rules` 缺少 `name text` 显式列（目前依赖 `public_settings` JSONB）；<br>**接口与任务全缺**：缺全部后台促销与自动化路由、试运行引擎、Shopify 折扣翻译编排与每 10 分钟预算监控 Beat 任务 | 表基本就位，**接口与任务缺失** |
| **4. 会员与积分、券包、生日券** | 表：`coupons`、`points_ledger`（只追加）；<br>接口：`GET /v1/membership`、`/admin/v1/membership/*`；<br>任务：每日生日券发放、积分过期作废、历史积分补录 | [`0001_schema.sql`](../alembic/versions/0001_schema.sql#L863-L888) 已建两表；[`0001_guards.sql`](../alembic/versions/0001_guards.sql#L17-L19) 已建 `points_ledger_append_only` 触发器；[`0031_first_release_phase2_grants.py`](../alembic/versions/0031_first_release_phase2_grants.py) 已补齐四角色 `SELECT` 授权与 `uq_points_ledger_historical_backfill` 部分唯一索引 | **无 `/proxy/v1/membership` 与 `/admin/v1/membership/*` 路由、无开关、无积分入账/扣回/补录服务** | **DB 授权与去重缺口已由 `0031` 本地修复**（待 CI 与工单 04 迁移生效）；<br>**二期接口与任务**（裁决 03 方案 A 划归二期）：缺 `GET /proxy/v1/membership`、管理路由与生日券/过期/补录任务 | **DB 预留缺口已补迁移 `0031`**；接口与任务按裁决 03 留二期 |
| **5. 礼物通知与电子贺卡** | 表：`gift_notices`、`ecards`；<br>接口：`PATCH /v1/orders/{no}/notices/{id}`、结账提交携带 `gift_notices`/`ecards`；<br>任务：每分钟扫描发送 | [`0001_schema.sql`](../alembic/versions/0001_schema.sql#L655-L685) 已建两表并授三角色读写权限 | [`app/storefront/checkout_inputs.py`](../app/storefront/checkout_inputs.py#L31-L45) 已在 `QuoteInput` 接收 `gift_notices`/`ecards` 字段并显式拦截返回 `addon_rule_violation (feature_disabled)`；**无 `PATCH /proxy/v1/orders/{no}/notices/{id}` 路由、无每分钟发送任务与启用开关** | **表字段缺口**：`gift_notices` 与 `ecards` 均缺少 `send_timing text`（区分下单后/发货时/派送时/指定时间）及 `is_anonymous boolean`、`message_enc bytea`（贺卡正文密文）；<br>**接口与任务全缺**：缺 `PATCH /proxy/v1/orders/{no}/notices/{id}`、结账落库逻辑、事务邮件（D31）发送任务与功能开关 | 表缺 3 个业务字段；结账有禁入护栏，**核心接口与任务缺失** |
| **6. 增值服务** | 表：`addon_services`、`order_addons`；<br>接口：结账 `quote`/`checkout` 校验互斥与依赖、后台增值服务配置接口 | [`0001_schema.sql`](../alembic/versions/0001_schema.sql#L623-L653) 已建两表及外键 `fk_order_addons_addon_service_id` | [`app/storefront/checkout_inputs.py`](../app/storefront/checkout_inputs.py#L31-L45) 已在 `QuoteInput` 接收 `addons` 并拦截返回 `addon_rule_violation (feature_disabled)`；**无增值服务查询/校验/后台配置路由与开关** | **接口全缺**：缺客户侧获取可用增值服务列表接口、报价/结账互斥依赖校验与计价落库逻辑、后台增值服务 CRUD 路由 | 表已就位；结账有禁入护栏，**接口与规则引擎缺失** |
| **7. 多地址结账（D32）** | 表：`orders.group_no`、`addresses`；<br>接口：`POST /v1/checkout/quote`（`address_assignments`）、`POST /v1/checkout`（拆子订单与按地址计运费/税） | [`0001_schema.sql`](../alembic/versions/0001_schema.sql#L582-L606) 已建 `orders.group_no` + 索引 `ix_orders_group_no`、`addresses` 表 | [`app/storefront/checkout_inputs.py`](../app/storefront/checkout_inputs.py#L28-L45) 已接收 `address_assignments` 并显式拦截返回 `addon_rule_violation (feature_disabled)`；无多地址开关 | **模型/接口缺口**：当前 `checkout_quotes`（`0018`）与 `shopify_checkout_drafts`（`0025`）仅支持单地址单订单映射；缺多地址拆子订单、分地址运费与税务适配（须待 D32 裁决方案 A/B/C 后确定是否新增子单地址/税费分摊列） | 通用主表 `group_no` 已就位，**多地址拆单接口待 D32 裁决后建** |
| **8. AI 客服**（首期窗口直接转人工） | 表：未在卷 4 §3.3 显式列表，但卷 4 §10.3/§11.3/卷 5 §4.16 需存会话、转人工原因、满意度、内部话术、FAQ/政策同步；<br>接口：`POST /v1/support/sessions`、`.../messages`、`/admin/v1/support/*`；<br>任务：每小时同步 Shopify FAQ 与政策 | **0001–0030 全部迁移中均无客服会话/话术/FAQ 同步表**（`app/ai/__init__.py` 为空；仅 `workspace.py` 有 `"support"` 模块键） | **无任何客户侧/管理侧客服路由、无只读订单查询工具函数、无 FAQ 同步任务、无功能开关** | **表全缺**：缺 `support_sessions`、`support_messages`、`support_playbooks`、`shopify_mirror_faqs_policies`（或等价表）；<br>**接口与任务全缺**：缺 `POST /proxy/v1/support/sessions`、`.../messages`、`/admin/v1/support/*`、每小时 FAQ/政策同步任务与 AI 客服开关 | **表、接口、任务、开关全部缺失** |
| **9. 经营数据看板**（首期仅订单与销售列表） | 视图/查询：只读副本汇总测算漏斗、推荐效果、定制漏斗、客户五行分布（最小组 ≥ 20 人）、售后率、认领率、自动化效果、库存周转；<br>接口：`/admin/v1/analytics/*` | `0001_grants.sql` 已给 `role_readonly` 授部分订单/商品只读列，但未给 `readings`/`holdings`/`aftersales`/`outreach_log` 聚合视图授权 | `app/admin/workspace.py` 有 `"analytics"` 模块键；**无 `/admin/v1/analytics/*` 路由与汇总视图** | **视图与授权缺口**：缺只读聚合视图与 `role_readonly` 脱敏授权（禁止下钻个人、最小组 20 人门槛）；<br>**接口全缺**：缺 `/admin/v1/analytics/*` 路由及异步脱敏导出任务 | **聚合视图、授权与接口缺失** |
| **10. 营销触达其余类别**（亲友生日、生日券、适合的新品、促销节日） | 表：`outreach_log`、`holiday_calendar`；<br>任务：亲友生日提醒（提前 21 天）、生日券、作品上架触发“适合你的新品”（含 D5 开关）、促销与节日触达 | [`0001_schema.sql`](../alembic/versions/0001_schema.sql#L890-L914) 已建两表；[`0023_element_email.py`](../alembic/versions/0023_element_email.py) 仅扩展了 `element_reminders` | `app/outreach/` 仅实现 `element_changes` 逻辑与开关；**无 `holiday_calendar` 管理路由、无 D5 开关代码、无其余 3 类触发任务** | **接口与任务缺口**：缺 `holiday_calendar` CRUD 路由、新品上架评估触发器（调用 `evaluate_en`）、亲友生日扫描任务、优先级合并队列（元素变化 > 亲友生日 > 适合的新品 > 促销与节日）及 D5 开关 | 基础表已就位，**其余类别任务/合并队列与管理接口缺失** |

### 4.2 证据不足／待核实项目清单（单列）

以下二期预留项因业务规则或技术选型未定，当前无法仅凭仓库代码确认最终数据结构是否满足“二期不改表”要求，列为**待核实**：

1. **`custom_designs` 版本字段落位**：`0001_schema.sql` 中 `custom_designs` 仅含 `design_snapshot jsonb`、`evaluation jsonb`、`pass_line jsonb`，未单设 `reading_id`/`engine_version`/`composition_code_version` 列；需核实二期是否接受存入 `evaluation` JSONB 还是必须在首期补显式列与索引。
2. **多地址结账（D32）对 `orders` / `order_items` / `checkout_quotes` 的结构影响**：方案 A/B/C 对 Shopify 订单一对多映射、多州税额分摊及退货退款关联的字段需求不同，在 D32 书面选定前无法核实现有 `orders.group_no` + `shopify_checkout_drafts` 是否足以零迁移支撑。
3. **`promo_rules.rule_config` 七板块 JSON 契约与 Shopify 折扣翻译能力（V1a/V1b）**：`promo_rules` 以单个 `jsonb` 承接七板块规则，但尚未定义 Pydantic 校验模型，且 V1a/V1b（Functions 套餐限制、亲友门槛、自动加赠）尚未确定实现方式，待核实。
4. **历史积分补录（卷 6 §1.3）与部分退款/折扣分摊口径（D10）**：现有 `orders` 已存整单 `subtotal_minor`/`discount_minor`/`shipping_minor`/`tax_minor`/`total_minor`，但 `order_items` 在 `0001_schema.sql` 中**无单件实付金额列**（`paid_minor` / 折扣分摊需核查 `0018`/`0019` 迁移与 `shopify_mirror_orders` 是否完整记录逐行实付金额），需在会员条款 D10 确定前核实按明细补录积分的数据完备性。
5. **AI 客服只读工具与 FAQ 同步表结构**：卷 4 §3.3 原表清单本身未列出客服相关表，需项目负责人确认是补建独立表还是由第三方客服系统托管历史会话（仅在服务器存最小审计索引）。

---

## 五、已完成演练证据保留与覆盖范围说明

以下三项关键运维演练已在测试环境实测通过并留证，**后续工单无需重复做已覆盖部分**，但上线生产前须补齐各自“未覆盖边界”：

| 演练项 | 已完成实测证据 | 明确覆盖范围 | 明确未覆盖范围（生产前必补） |
|---|---|---|---|
| **1. F4 回退与滚回演练** | ① 本地全链（`2026-11-24`，`3930ce0` ↔ `f6714c2`）：关闭开关→切主题→切 5 镜像→`0024→0023` 降级总计 **`37.766s`**，验证 `0023→0022` 有损保护拒绝；<br>② AWS staging 实地演练（`2026-12-06`，`6a9e601` ↔ `803879a`）：变更集原地回退 5 ECS + BackupTask **`197.13s`**、全 TLS 探活通过，滚回 **`197.29s`**，核对 RDS 自动快照与 `LatestRestorableTime`。<br>出处：[F4 回退手册与演练记录](F4-rollback.md#aws-测试环境实地回退演练记录2026-12-06) | 应用与备份镜像 CloudFormation 原地回退/滚回、5 ECS 服务稳定、3 ALB 目标健康、本地可逆迁移降级与有损降级拒绝、本地主题切换。 | 未在真实 Shopify 店铺执行“已发布主题切换回退”（开发店已发布主题为 `Horizon` 禁止触碰）；未在 AWS 执行真实 RDS PITR 建新库切换与线上迁移降级。 |
| **2. Backblaze B2 异地加密备份与离线数据库恢复演练** | ① 本地全链（`2026-11-24`，`8828f90`）：总计 `12.609s`；<br>② AWS staging 首次实测（`2026-12-06`）：`0029` 归档解密+恢复 `2.476s`；<br>③ **AWS staging `0031` 5/5 隔离全链路实测（`2026-12-07`）**：`BackupTask` `3d127e3aa2464020a50384b4e589bca1` 落盘 `database/daily/2026-12-07/010445.dump.age`，`pull_backup.py` 校验 `COMPLIANCE` + SHA-256，内存 `age` 解密 + `pg_restore` `0.42s`，确认 `alembic_version=0031` 与 `points_ledger` 四角色 `SELECT`，内存解密 `readings.result_enc` 成功，拉起全部 5 进程 `9.26s` + 冒烟全过，总 RTO **`37.661s`**（满足 F1 `backup.recovery_drill` 5/5 项）。<br>出处：[恢复演练记录](Recovery-drill.md#测试环境-0031-异地备份与-55-隔离全链路恢复实测2026-12-07工单-04) | AWS ECS→Backblaze B2 跨云加密传输、`COMPLIANCE` 对象锁与 SHA-256 完整性、离线 `age` 私钥内存解密不落盘、`pg_restore` 空库恢复 `0031`、密文字段解密校验、5 进程恢复启动与冒烟校验。 | 生产三地存放国家（D22）、生产离线主密钥分持（D23）及生产隔离账户复演尚未签署执行。 |
| **3. F5 24 小时值守日报实地演练** | ① 本地合成（`2026-11-24`）：边界/空值/矛盾计数校验通过；<br>② AWS staging 实地演练（`2026-12-06`，UTC `2026-12-05T10:00Z`–`2026-12-06T10:00Z`）：公网 ALB `538` 请求 / `5xx=1`（`0.1859%`）、3 条告警均 `OK`、Logs Insights `engine_timeouts=0`、`AdminTask` 只读事务跑通 `launch_daily_counts.sql`、`ai_ready=5` / `ai_fallback_pct=0.0%`，零 PII 输出。<br>出处：[F5 值守演练](F5-launch.md#aws-测试环境日报实地演练2026-12-06) | CloudWatch ALB 指标、告警转换计数、Logs Insights 引擎超时查询、PostgreSQL 只读聚合 SQL 与 `tools.launch_summary` 零 PII 汇总全链路。 | 仅覆盖 staging 单个 24 小时窗口，且因测试 RDS 无只读副本而借 `role_admin` 只读事务执行；正式 24/48/72 小时值守须于生产上线后在 `role_readonly` 只读副本执行。 |

---

## 六、后续可执行工单清单

> 凡涉及 AWS staging、Shopify 开发店、外部服务、账号、权限或测试数据的工单，执行前必须先向用户提交精确目标、操作范围、验证方式与清理计划并获明确批准。

### 工单 02（7 项裁决已于 2026-12-06 批准方案 A；F2 商业签署进行中）｜项目负责人裁决手册差异与 F2 商业/法务签署启动包
- **交付与裁决记录**：[F2-DECISION-AND-SIGNOFF-PACK.md](F2-DECISION-AND-SIGNOFF-PACK.md)——7 项手册差异裁决（裁决 01–07）已由项目负责人于 2026-12-06 全部批准**方案 A**；F2 9 大类商业/法务项（`S-01`–`S-09`）仍保持 `待签署` 等待各业务岗位提交书面材料与签署。

### 工单 03（2026-12-07 已完成并经 staging `2dba109` 线上实测通过）｜补齐首期后台与前台缺失闭环及 `points_ledger` 授权修复
- **交付与实测**：按裁决 03 与裁决 06 方案 A 完成并在 AWS staging（`2dba109` / `AdminTask:21`，实测任务 `6b050b90846c43fdbe37c380ad0fdede`）验证通过：
  1. 迁移 [`0031_first_release_phase2_grants.py`](../alembic/versions/0031_first_release_phase2_grants.py)（`points_ledger` 四角色 `SELECT` 授权、`uq_points_ledger_historical_backfill` 部分唯一索引、`public.delete_customer_account` 安全删除函数，已在线实测删户清 PII 保留匿名化订单 `retained_orders=1`）；
  2. 后台客户与档案（[`customer_routes.py`](../app/admin/customer_routes.py) + [`Customers.tsx`](../frontend/admin/src/Customers.tsx)，线上验证无字段组 `leaked_keys=0`）、首期订单与销售汇总（[`sales_routes.py`](../app/admin/sales_routes.py) + [`Sales.tsx`](../frontend/admin/src/Sales.tsx)，线上验证零利润/毛利）、受控系统参数（[`settings_routes.py`](../app/admin/settings_routes.py) 已修为读 `admin_change_audit` 视图 + [`SystemSettings.tsx`](../frontend/admin/src/SystemSettings.tsx)，线上验证切换/回滚与审计）；
  3. 店铺自助删户 `DELETE /proxy/v1/me`（[`accounts.py`](../app/storefront/accounts.py)）及 CI PostgreSQL 集成测试全绿。

### 工单 04（2026-12-07 全部闭环，含 3 超管审批/加急/冻结与紧急停机实演）｜Staging 发布、三处口径差异清零与治理实演
- **已完成实证（提交 `804e315` → `2dba109`）**：
  1. `Orfate CI`（Run `47673035720` / `47760304242`）+ `Orfate AWS release`（Run `47725190537` / `47761117723`，`test` 均全绿，升级至 `0031` → `0032`；`production` 安全拦截于审批）；
  2. 只读回读 Shopify 开发店 `orfate-dev-12` 精确确认 **21 项展开权限 / 12 项最小 OAuth 权限 + 6 条 Webhook**，已统一修正全部文档；
  3. 手动触发 `BackupTask` 生成 `0031` B2 归档并完成 5/5 隔离全链路恢复演练（总 RTO **`37.661s`**）；
  4. 针对同一候选提交 `804e315` 完成 17 项统一 F1 预检（**14 pass / 3 staging 预期 fail / 0 unverified**）；
  5. 2026-12-07 在 staging（`2dba109` / `AdminTask:21`，实测任务 `6b050b90846c43fdbe37c380ad0fdede`）完成 3 位超管锁定审批拒自批→冷静期→第 3 超管加急、双超管冻结/解冻第 3 超管与紧急停机→写入阻断/读取 200→超管解除全链路实测并清零合成数据（`emergency_stop=False`）。

### 工单 05（T1.1/T1.2 已于 2026-12-07 通过；T1.3 真实素材录入暂缓）｜T1 同事接入与真实天然石素材全链路验收
- **已完成**：T1.1（同事 `yunpeng` 加入 `cn521.github` Tailnet，最小权限 ACL 仅放行私网 `TCP 443` + VPC DNS `53` 且直连 `admin-test`/`intake-test` 通过）与 T1.2（独立员工账号 `yunpeng` 离线 Argon2 初始化密码、两步验证首登及权限隔离验证通过）。
- **暂缓项（T1.3）**：待真实天然石 RAW 照片与色卡到位后，再按 [T1-AND-LAUNCH-CHECKLIST.md](../docs/T1-AND-LAUNCH-CHECKLIST.md#13-真实素材录入与业务流程验收暂缓待真实色卡与-raw-素材到位后执行) 跑通 `intake.local` 色卡测色与跨机一致性验收。

### 工单 06（E-2 开发店草稿 Shopify Inbox 已于 2026-12-07 实测通过；待单独确认后执行 E-3 Klaviyo 实网联调）｜Klaviyo 真实对接与人工客服系统联调验收
- **已部署至 staging（`4c2f038` → `2dba109`，迁移 `0032`）**：① [`app/outreach/klaviyo.py`](../app/outreach/klaviyo.py) 真实 HTTPS `KlaviyoHttpTransport` 与 15 分钟 `sync_klaviyo_suppressions` 定时任务（公网维持严格 2 路径）；② [`infra/aws/services.json`](../infra/aws/services.json) 默认关闭的 `KlaviyoOutreachEnabled` 与 `ORFATE_KLAVIYO_API_KEY` 受控注入；③ [`frontend/storefront/src/support.ts`](../frontend/storefront/src/support.ts) 及主题原生 Shopify Inbox 触发与 FAQ 回落；④ CI、Theme Check 与单测全绿。
- **E-2 已完成（2026-12-07）**：仅向开发店未发布草稿 `#160807059646` 精准推送 WO06 改动（`Horizon` `#160759316670` 零改动），启用官方 Inbox App Embed 与 `orfate_shopify_inbox_enabled=true` 后完成草稿端到端唤起、对话转人工收件箱与零 PII 核验，并记录 Shopify 市场驱动型发货兼容性提示。
- **待单独确认项（E-3）**：AWS staging + 独立 Klaviyo 测试账号端到端发信/退订/轮询回写/复发跳过实测。

### 工单 07（本地 `v4.7` 视觉与无障碍验收包已完成；待设计签字、原生 200% 缩放、真机与 AVX-512 留证）｜移动端真机兼容、视觉基准复核与 AVX-512 严格模式留证
- **已完成（2026-12-07，`4d2c10d`，[WO07 报告](WO07-VISUAL-ACCESSIBILITY-REPORT.md)）**：1,527/1,527 设计变量、29 模板 264 张截图（0 溢出）、34/34 路由 `720 CSS px / DPR 2` **200% 等效视口验证**（0 溢出）、88/88 axe 0 违规、107/107 动效及深色模式 40×40 中心像素全等、26 静态产物 0 禁用字段。
- **剩余外部项**：① 设计负责人审阅签字 264 张本地截图（如无法访问本地目录需先提供内部截图包）；② 桌面浏览器**原生 200% 缩放**及屏幕阅读器走查留证；③ iOS / Android 真机 Instagram 与 TikTok 内置浏览器登录/回跳/退出验收（补充 04）；④ 固定 `x86_64` AVX-512 节点执行 `ORFATE_STRICT_FLOAT=1` 27 项严格模式留证。

### 工单 08｜正式生产建栈、GitHub 治理、正式店内容验收与 F5 上线 72h 值守
- **优先级**：上线总关口（仅在工单 02–07 全部关闭后启动）
- **前置依赖**：全部 F2 商业/法务签署关闭、正式商品实拍与中英文文案就绪、GitHub 升级至 Pro/Team、生产独立 AWS 账号与正式店开通
- **目标环境与授权范围**：**生产级独立书面审批**——GitHub 仓库治理、生产独立 AWS 账号 7 栈、生产 Backblaze B2 桶与离线 3 份 2/3 主密钥、正式 Shopify 店铺
- **负责岗位**：
  - 技术验证责任岗位：技术负责人、运维负责人、安全负责人、数据库负责人
  - 业务签署责任岗位：项目负责人（MA）、店铺运营、财务、法务、物流、品牌负责人
- **核心任务与验收条件**：严格按 [T1-AND-LAUNCH-CHECKLIST.md](../docs/T1-AND-LAUNCH-CHECKLIST.md#三github-保护与生产-aws-建栈参数清单) 与 [F5-launch.md](F5-launch.md) 完成 `main` 分支保护、`production` 人工审批、生产 7 栈部署（含 14 天 PITR、只读副本、无密码 `StorefrontProbeUrl`、完整告警与 3 位真实超管）、同一候选提交 17/17 生产 F1 预检、生产恢复与回退演练、正式店草稿内部验收集结、发布后 1 笔真实下单与原路退款及 24/48/72 小时只读副本值守日报。
