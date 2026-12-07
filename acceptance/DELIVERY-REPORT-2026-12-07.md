# Orfate 阶段交付回报（2026-12-07）

> **汇报日期**：2026-12-07（台北时间） ｜ **执行人**：Antigravity
> **仓库与分支**：`CN521/Orfate`，`main` 与 `feat/antigravity-continue` 同步对齐
> **本轮基线区间**：`a6168f0` → `8154b11`（含本回报文档提交）
> **线上测试基线**：AWS `us-east-1` 测试账号 `045878926067` 已部署至 `2dba109`（`AdminTask:21`，Alembic `0032`，5/5 ECS 在线）；生产环境与开发店已发布主题 `Horizon`（`#160759316670`）零触碰。

---

## 一、核对所用提交与 CI / 发布记录

| 提交 | 关联工单 | 摘要 |
|---|---|---|
| `ee19afa` | 工单 01 | 产出首期验收矩阵与现状核对（[`FIRST-RELEASE-MATRIX.md`](FIRST-RELEASE-MATRIX.md)） |
| `c128379` | 工单 02 | 起草 7 项手册差异裁决与 F2 9 大类签署启动包（[`F2-DECISION-AND-SIGNOFF-PACK.md`](F2-DECISION-AND-SIGNOFF-PACK.md)），修正 `ARCHITECTURE.md` 迁移基线 |
| `804e315` | 工单 02 / 03 | 写回裁决 01–07 全部方案 A；落地迁移 `0031`、后台客户与档案/删户、首期销售汇总（零利润/毛利）、受控系统参数及前台 `DELETE /proxy/v1/me` |
| `23eeafb` | 工单 04 | staging `0031` 发布（Run `47725190537`）、Shopify `orfate-dev-12` 21 项权限 / 6 条 Webhook 只读回读、`0031` B2 5/5 离线恢复演练（RTO `37.661s`）、统一 17 项 staging F1 预检（14 pass / 3 staging 预期 fail / 0 unverified） |
| `4c2f038` | 工单 06 | 落地 Klaviyo 真实 HTTPS 传输与 15 分钟退订抑制轮询（保持公网 2 路径）、迁移 `0032`、AWS 默认关闭 `KlaviyoOutreachEnabled` 接线、店铺原生 Shopify Inbox 触发与 FAQ 回落 |
| `4d2c10d` | 运维优化 | 管理端 `/assets` 独立 `GZipMiddleware` + 1 年 `immutable` 缓存（主包传输 `902 KB → 285 KB`，`-68.4%`；`/admin/v1/*` 维持不压缩与 `no-store` 零 BREACH 风险） |
| `2dba109` | 工单 03 / 04 / 07 + 能力补齐 | 修复 `settings_routes.py` 查询 `admin_change_audit` 视图（解决 `role_admin` 权限报错）；上线 D30 离线 194 全球城市/区县与全校验 IANA 时区库；新增每日 `check_operational_reminders` 告警任务；修复 `visual-acceptance.mjs` 并产出工单 07 `v4.7` 视觉与无障碍验收报告 |
| `8df7a67` | 工单 05 / 07 | 将 T1.1/T1.2 同事接入通过记录、WO07 视觉验收包与 `2dba109` staging 8/8 线上实测结果回写 [`F3-acceptance.md`](F3-acceptance.md) |
| `8154b11` | 项目台账 | 更新 [`PROJECT_STATUS.md`](../docs/PROJECT_STATUS.md) 与 [`T1-AND-LAUNCH-CHECKLIST.md`](../docs/T1-AND-LAUNCH-CHECKLIST.md)，勾选 T1.1/T1.2 并正式登记暂缓项与第四步待签署清单 |

### CI 与实测证明
- **最新 CI 全绿**：`Orfate CI` Run `47760304242`（`checks` 3m10s + 双镜像 2m5s，`gitleaks` 0 泄露）、`Orfate Storefront CI` Run `47760304374`（构建、Theme Check 0 报错/0 警告、Node 单测 4/4、Playwright 全过）。
- **AWS staging 部署**：`Orfate AWS release` Run `47761117723`（`test` 7m52s 通过；`production` 安全拦截于审批）。
- **AWS staging 8/8 线上实测**（任务 `6b050b90846c43fdbe37c380ad0fdede`，`exitCode=0`，真实 `AdminTask:21` / `role_admin` + Redis + KMS）：
  1. 工单 03 销售汇总：`200 OK`，`0` 利润/毛利/成本字段；
  2. 工单 03 客户字段组脱敏：无 `field.birth`/`field.contact` 视角 `0` 敏感键泄漏；
  3. 工单 03 系统受控参数：`GET` + 写入/回滚 `order.delivery_fallback_days` 与 `admin_change_audit` 审计全通；
  4. 工单 03 客户删户匿名化：`public.delete_customer_account` 清零 PII/生辰并保留匿名化财务订单（`retained_orders=1`）；
  5. 裁决 07 3 位超管锁定审批：拒自批 → 第 2 超管批准进入 `cooling_off` → 第 3 超管硬件加急立即执行；
  6. 裁决 07 双超管冻结/解冻第 3 超管：目标自批被拒 → 冻结生效 → 解冻恢复；
  7. 裁决 07 紧急停机闭环：启用后写入拦截 `service_paused`、读取保持 `200 OK`、双超管批准解除恢复；
  8. D30 全球 194 地点库（含中英文别名与区县）及 `operational-reminders` 调度确认生效。
  - 测毕合成数据已清理并核实 `emergency_stop=False`（清理任务 `6cc7f9ff6f1b44318ff5b7ac650e588c`，`exitCode=0`）。
- **工单 07 `v4.7` 本地视觉与无障碍验收**（[`WO07-VISUAL-ACCESSIBILITY-REPORT.md`](WO07-VISUAL-ACCESSIBILITY-REPORT.md)）：36 组设计变量 `1,527/1,527` 全过、29 模板 `264` 张截图 0 溢出、34 路由 `720 CSS px / DPR 2` 200% 等效视口 0 溢出（原生浏览器 200% 缩放仍需单独留证）、88 次 axe 扫描 0 违规、107/107 动效及深色模式 40×40 中心像素全等、26 个构建产物 0 禁用字段。

---

## 二、变更文件清单（`a6168f0..8154b11`，共 40 个文件）

### 1. 验收与项目文档（9 个）
- 新增 [`acceptance/FIRST-RELEASE-MATRIX.md`](FIRST-RELEASE-MATRIX.md)
- 新增 [`acceptance/F2-DECISION-AND-SIGNOFF-PACK.md`](F2-DECISION-AND-SIGNOFF-PACK.md)
- 新增 [`acceptance/WO07-VISUAL-ACCESSIBILITY-REPORT.md`](WO07-VISUAL-ACCESSIBILITY-REPORT.md)
- 修改 [`acceptance/F3-acceptance.md`](F3-acceptance.md)、[`acceptance/AWS-staging-handoff.md`](AWS-staging-handoff.md)、[`acceptance/Recovery-drill.md`](Recovery-drill.md)
- 修改 [`docs/ARCHITECTURE.md`](../docs/ARCHITECTURE.md)、[`docs/PROJECT_STATUS.md`](../docs/PROJECT_STATUS.md)、[`docs/T1-AND-LAUNCH-CHECKLIST.md`](../docs/T1-AND-LAUNCH-CHECKLIST.md)

### 2. 数据库迁移与 AWS 基础设施（3 个）
- 新增 [`alembic/versions/0031_first_release_phase2_grants.py`](../alembic/versions/0031_first_release_phase2_grants.py)
- 新增 [`alembic/versions/0032_klaviyo_worker_grants.py`](../alembic/versions/0032_klaviyo_worker_grants.py)
- 修改 [`infra/aws/services.json`](../infra/aws/services.json)

### 3. 后端服务与定时任务（12 个）
- 管理端：修改 [`app/admin/__init__.py`](../app/admin/__init__.py)、[`app/admin/auth.py`](../app/admin/auth.py)；新增 [`app/admin/customer_routes.py`](../app/admin/customer_routes.py)、[`app/admin/sales_routes.py`](../app/admin/sales_routes.py)、[`app/admin/settings_routes.py`](../app/admin/settings_routes.py)
- 触达与 Klaviyo：修改 [`app/outreach/config.py`](../app/outreach/config.py)、[`app/outreach/klaviyo.py`](../app/outreach/klaviyo.py)、[`app/outreach/reminders.py`](../app/outreach/reminders.py)
- 店铺与地点库：修改 [`app/storefront/accounts.py`](../app/storefront/accounts.py)、[`app/storefront/reading_inputs.py`](../app/storefront/reading_inputs.py)；新增 [`app/storefront/places_data.py`](../app/storefront/places_data.py)
- 定时任务：修改 [`app/tasks/__init__.py`](../app/tasks/__init__.py)

### 4. 管理端与店铺前端（11 个）
- 管理端 UI：新增 [`frontend/admin/src/Customers.tsx`](../frontend/admin/src/Customers.tsx)、[`frontend/admin/src/Sales.tsx`](../frontend/admin/src/Sales.tsx)、[`frontend/admin/src/SystemSettings.tsx`](../frontend/admin/src/SystemSettings.tsx)；修改 [`frontend/admin/src/main.tsx`](../frontend/admin/src/main.tsx)
- 店铺主题与验收脚本：新增 [`frontend/storefront/src/support.ts`](../frontend/storefront/src/support.ts)；修改 [`frontend/storefront/src/main.ts`](../frontend/storefront/src/main.ts)、[`frontend/storefront/src/zh-CN.json`](../frontend/storefront/src/zh-CN.json)、[`frontend/storefront/theme/config/settings_schema.json`](../frontend/storefront/theme/config/settings_schema.json)、[`frontend/storefront/theme/sections/footer.liquid`](../frontend/storefront/theme/sections/footer.liquid)、[`frontend/storefront/theme/sections/product.liquid`](../frontend/storefront/theme/sections/product.liquid)、[`frontend/storefront/tools/visual-acceptance.mjs`](../frontend/storefront/tools/visual-acceptance.mjs)

### 5. 自动化测试（5 个）
- 新增 [`tests/test_work_order_03.py`](../tests/test_work_order_03.py)、[`tests/test_work_order_06.py`](../tests/test_work_order_06.py)、[`tests/test_step3_places_and_reminders.py`](../tests/test_step3_places_and_reminders.py)
- 修改 [`tests/test_aws_release.py`](../tests/test_aws_release.py)、[`tests/test_database_migration.py`](../tests/test_database_migration.py)

---

## 三、首期验收矩阵各状态条目数（实数核计）

来源：[`acceptance/FIRST-RELEASE-MATRIX.md`](FIRST-RELEASE-MATRIX.md)（严格未提前虚报任何依赖生产实测或书面签字的条目）：

| 状态 | 条目数 | 口径说明 |
|---|---:|---|
| **已通过** | **3** | 卷 1 设计变量 1,527 项、减少动态效果、卷 2 需求引擎 311 参考用例 |
| **部分覆盖** | **42** | 主链路、staging 实测（含工单 03/04、3 超管/紧急停机、T1.1/T1.2）及 WO07 本地视觉/无障碍已覆盖，待生产环境、正式商拍、真机或业务签字后转绿 |
| **待验证** | **8** | T1.3 真实色卡 RAW 录入、推荐规则初始项核对、Klaviyo 实网账号闭环、Shopify Inbox 开发店实测、真机内置浏览器（补充 04）、D11 其余换邮箱/手机流程、触达后台排查页（二期）、D30 地图选型确认（注：已上线 194 城市零外泄离线库） |
| **待签署** | **9** | F2 商业、财务、法务、物流、设计与生产治理签署关口（`S-01`–`S-09`） |
| **二期** | **7** | 卷 6 §1.1 明确划归二期的功能（表结构与预留约束已就位） |
| **合计** | **69** | — |

---

## 四、工单 01–08 完成总览与未关闭高优先级条目

| 工单 | 状态 | 说明 |
|---|---|---|
| **工单 01**（首期验收矩阵） | **已完成** | 69 项验收矩阵与现状核对落地 |
| **工单 02**（7 项裁决 + F2 签署包） | **裁决已完成 / 商业待签** | 7 项工程差异裁决全批方案 A；`S-01`–`S-09` 保持 `待签署` |
| **工单 03**（后台客户/销售/参数 + 自助删户 + `0031`） | **已完成** | 代码、CI、staging 部署与 8/8 线上实测全通 |
| **工单 04**（staging 发布 + 三口径清零 + 3 超管/紧急停机） | **已完成** | 21 项权限回读、`0031` B2 5/5 恢复、统一 F1、3 超管审批/加急/冻结与紧急停机全过 |
| **工单 05**（T1 同事接入与真实素材录入） | **T1.1/T1.2 已完成 / T1.3 暂缓** | `yunpeng` Tailscale 最小权限直连 + 独立账号两步验证首登通过；T1.3 真实色卡 RAW 录入待素材到位 |
| **工单 06**（Klaviyo 真实对接 + 原生 Shopify Inbox） | **工程已完成 / 待实网账号** | 代码、迁移 `0032`、AWS 默认关闭接线与主题钩子全绿上线 staging；待 Klaviyo 测试 Key 与开发店草稿启用 Shopify Inbox |
| **工单 07**（`v4.7` 视觉基准、无障碍、真机与 AVX-512） | **本地验收已完成 / 待人工与真机** | 264 截图/88 axe/200% 放大/静态扫描全过；待设计签字、真机 IG/TikTok 内置浏览器验证、x86 AVX-512 节点留档 |
| **工单 08**（正式生产 7 栈、GitHub 治理与 F5 72h 值守） | **待启动** | 须在 `S-01`–`S-09` 与前置工单全部关闭后启动 |

### 未关闭的高优先级条目（P0 / P1）
1. **P0｜F2 商业与法务签署（`S-01`–`S-09`，9 项均 `待签署`）**：
   - 用户已明确暂缓拍板并交由对应职能书面确认：**S-03** 运费与取消手续费（D7/D9）、**S-03** 退换货期限与手串重串（D25）、**S-05** 事务邮件/短信通道及 TCPA（D31/V6）、**S-06** 首发承运商/自动签收天数/打包台（V4/D24）；
   - 其余同步推进：**S-01**（正式支付与逐单手续费）、**S-02**（美国销售税与留存年限）、**S-04**（律师审定英文政策页/GPC/像素）、**S-07**（跨境合规/三地灾备/供应商 DPA/3 位生产超管离线密钥）、**S-08**（5600K 正式商拍与实体防伪卡）、**S-09**（正式英文文案/AI 提示词定稿/GitHub Pro 升级与生产独立 AWS 账号）。
2. **P1｜工单 05（T1.3 真实素材录入，暂缓）**：待真实天然石 RAW 照片与色卡到位后执行。
3. **P1｜工单 06 实网账号联调**：待 Klaviyo 测试 Key 与开发店 Shopify Inbox 实测闭环。
4. **P1｜工单 07 人工与真机尾项**：设计签字 `v4.7` 264 张截图、真机 IG/TikTok 内置浏览器验收（补充 04）、AVX-512 机器留档。
5. **P0（总关口）｜工单 08**：上述关闭后启动生产建栈与上线 72h 值守。

---

## 五、建议优先执行的下一张工单与待确认外部操作范围

### 建议推进顺序
1. **业务并行线（立即可启动）**：分发 [`F2-DECISION-AND-SIGNOFF-PACK.md`](F2-DECISION-AND-SIGNOFF-PACK.md) 启动 **工单 02 商业/法务签署（`S-01`–`S-09`）**，并安排设计审阅签字 **工单 07 `v4.7` 截图包**。
2. **运维成本控制（今日体验完毕后立即执行）**：将 AWS staging 5 个 ECS 缩容回 `0/0`（节省约 \$0.123/小时）。
3. **下一张技术联调工单**：优先收口 **工单 06 实网联调**（依赖最少，拿到 Klaviyo 测试 Key + 开发店推送草稿启用 Shopify Inbox 即可闭环）；色卡与 RAW 到位后再执行 **工单 05（T1.3）**；最终进入 **工单 08**。

### 需用户书面确认的外部操作确切范围（未经明确授权不执行）

| 编号 | 外部操作 | 确切目标与范围 | 验证方式 | 清理 / 回退方案 |
|---|---|---|---|---|
| **E-1** | **AWS staging 缩容省费** | 仅变更 AWS 测试账号 `045878926067`（`us-east-1`）栈 `orfate-test-services` 参数 `ActivateServices=false`（5 个 ECS `desired=0`）；完整保留 RDS 数据、S3 媒体、B2 每日定时备份（`ENABLED`）与告警；**零触碰生产** | `ecs describe-services` 核实 5/5 服务 `desired=0, running=0` | 下次联调切回 `ActivateServices=true`，约 2 分钟恢复 |
| **E-2** | **工单 06：推送最新主题至开发店草稿并测 Shopify Inbox** | 仅推送 `frontend/storefront/theme` 至开发店 `orfate-dev-bpug5ck1.myshopify.com` **未发布草稿 `#160807059646`（`Orfate v2.7.5`）**，并在该草稿启用官方 Shopify Inbox App Embed；**严禁触碰已发布主题 `Horizon`（`#160759316670`）及生产店** | 在 `#160807059646` 预览页实测点击客服唤起原生浮窗、零出生/测算 PII 传递，Theme Check 0 报错 | 关闭草稿开关 `orfate_shopify_inbox_enabled` 或从上一版本回推草稿 `#160807059646` |
| **E-3** | **工单 06：Klaviyo 实网测试联调** | 仅向测试账号 `045878926067` Secrets Manager `orfate/test/ecs/worker` 写入测试 `ORFATE_KLAVIYO_API_KEY`，并在 `orfate-test-services` 临时开启 `KlaviyoOutreachEnabled=true`（公网 ALB 严格维持 2 路径）；用单个合成测试邮箱验证发信→退订→15 分钟回写 `consents` | 确认 Klaviyo 测试后台事件无出生/评分字段、退订后 15 分钟内 `consents` 回写 `granted=false` 且复发跳过 | 测毕恢复 `KlaviyoOutreachEnabled=false`（或按需保留）并清理合成测试联系记录 |
| **E-4** | **工单 08：生产建栈与 GitHub 治理**（F2 全签后单独审批） | 升级 GitHub Pro/Team（开启 `main` 保护与 `production` 审批）；在**全新独立生产 AWS 账号**部署 7 套 `orfate-prod-*` 栈、正式 B2 对象锁桶、3 份 2/3 离线密钥与正式 Shopify 店铺 | 同一候选提交 17/17 生产 F1 预检、生产恢复/回退演练及 24/48/72h 只读副本值守日报 | 按 [`F4-rollback.md`](F4-rollback.md) 原地切回旧主题、旧镜像摘要与 RDS PITR 基线 |
