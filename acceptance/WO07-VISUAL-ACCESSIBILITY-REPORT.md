# 工单 07｜Orfate `v4.7` 视觉基准、原生 200% 缩放与无障碍验收报告

> **初版验收日期**：2026-12-07（`4d2c10d02afe`） ｜ **尾项补验日期**：2026-12-07（候选提交 **`37a4103`**，含 [WO07 尾项工单](WO07-CLOSEOUT-WORK-ORDER.md)） ｜ **执行人**：Antigravity
> **规范口径**：《Orfate 系统技术手册》卷 1 §12.3–12.4、卷 2 §4.7、卷 3 §9、卷 6 §4.5 与 §5；按[裁决 01](F2-DECISION-AND-SIGNOFF-PACK.md#裁决-01视觉与交互蓝本版本v47-vs-v26) 批准方案 A 以 `Orfate_店铺预览_v4.7.html` 为首期蓝本，同时严格保留卷 1 `v1.0.4` 36 组设计变量基线。
> **主题 CSS 校验和（`frontend/storefront/theme/assets/orfate.css`）**：`e6d795c56635b34d…`

---

## 一、总览与逐项状态（区分既有等效视口与本次原生 200% 缩放）

| 验收项 | 覆盖范围与测试环境 | 实测结果 | 状态 | 责任角色 |
|---|---|---|---|---|
| **设计变量核对**（`design-audit.mjs`） | `4d2c10d`，3 宽度（1440 / 834 / 390）× 浅/深 × 6 配色 = 36 组合 | **1,527 / 1,527 项全过**，0 偏差 | **已通过** | 前端 / 发布 |
| **四组合全量视觉截图**（`visual-acceptance.mjs`） | `4d2c10d`，29 个模板页 × 3 宽度 × 上下文 12 配色 | **264 张全页截图生成完毕**，0 处横向溢出 | **部分覆盖（待设计签收）** | 设计负责人 / 前端 QA |
| **200% 等效视口（既有记录保留）** | `4d2c10d`，34 条预览路由，`720 CSS px / DPR 2` 等效视口 | **34 / 34 路由零溢出**（`overflows: []`） | **已通过（等效视口）** | 前端 QA |
| **任务 1｜桌面浏览器原生 200% 缩放** | **`37a4103`**，`macOS 27.2.1 (arm64)`，**Google Chrome `158.0.8127.108`**，桌面窗口 `1440×884`，Chromium 原生页面缩放 `200%`（`default_zoom_level = log(2)/log(1.2)`，实测 `dpr: 2 → 4`、`innerWidth: 1440 → 720`，`effectiveZoomRatio = 2.0`） | **35 / 35 路由零横向溢出**（34 条标准路由 + 测算结果页）、0 处页头裁切、0 处无名控件；导航/抽屉、测算、商品/购物袋/结账、订单查单、查验 5 条关键流程端到端操作正常 | **已通过（本地原生 200% 缩放）** | 前端 QA |
| **任务 2｜键盘与辅助技术（AXTree）走查** | **`37a4103`**，上述原生 200% 缩放 Chrome 中全程键盘操作（`Tab` / `Enter` / `Escape`）+ Chromium 完整 WAI-ARIA 无障碍树（`Accessibility.getFullAXTree`，macOS VoiceOver 底层消费树） | 5 条核心流程（首页导航与抽屉、测算 Step1/Step2/城市组合框/结果、商品到购物袋抽屉与结账、查单、查验）焦点顺序、抽屉开关焦点回落、控件无障碍名称、表单校验与 `role="status"`/`alert` 播报 **0 缺陷** | **部分覆盖（键盘与 AXTree 已过；可选补一次 VoiceOver 语音人工抽听）** | 前端 QA |
| **自动无障碍检查（axe-core）** | `4d2c10d`，29 模板 88 次扫描（`wcag2a`/`wcag2aa`/`wcag21a`/`wcag21aa`） | **88 / 88 次零违规** | **部分覆盖（待正式内容复扫）** | 前端 QA / 设计 |
| **减少动态效果**（`prefers-reduced-motion`） | `4d2c10d`，主视觉轮播推进 7s + 88 组合过渡时长 | 轮播不自动切换；**88 / 88 过渡数为 0** | **已通过** | 前端 QA |
| **深色模式作品图像素不变** | `4d2c10d`，商品主图 40×40 中心像素 × 3 宽度 × 6 配色 | **18 / 18 全等**（零滤镜/零色偏） | **部分覆盖（正式商拍到位后复验）** | 设计负责人 / 前端 QA |
| **静态产物零禁用字段 + Theme Check + 单测** | `4d2c10d` → `37a4103`，26 个前端构建产物 | 0 禁用字段；Theme Check 0 错误/0 警告；Node 单测 4/4 | **已通过** | 前端 / 安全 |
| **任务 3｜设计人工签收（264 张截图）** | 本地索引 `intake/workspace/f3/visual-2026-12-07T05-45-59.534Z/index.html` | 待设计负责人逐页审阅签收（若审阅方无法访问本地目录，需先提供获准的内部截图包） | **待验证（可并行）** | 设计负责人 |
| **任务 4｜真机内置浏览器（补充 04）** | iOS / Android × Instagram / TikTok 四组真机矩阵 | 待测试真机与开发店访问范围确认后使用测试身份执行 | **待验证** | 店铺 QA |
| **任务 5｜AVX-512 严格模式（卷 2 §4.7 建议项）** | **`37a4103`**，当前开发机为 Apple Silicon `arm64`（无 AVX-512） | 已登记 `numpy 2.5.3` `show_runtime()`，默认容差模式 `verify_reference` **311 条 0 不一致 + 27 / 27 全通过**；固定 `x86_64` AVX-512 节点留档待合适机器接入 | **建议项已登记（默认容差全过）** | 算法 / 运维 |

---

## 二、任务 1 实测明细：桌面浏览器原生 200% 缩放（`37a4103`）

### 1. 运行环境与实测缩放核对
- **候选提交**：`37a410307413a98346bffe1b0d7b9e5d1ec81970`
- **操作系统**：`macOS 27.2.1 (arm64)`
- **浏览器**：桌面版 **Google Chrome `158.0.8127.108`**
- **窗口尺寸**：`1440 × 884`
- **缩放实测对照**（同一桌面窗口下 100% 基准 vs 原生 200% 缩放）：
  - `100%` 基准：`outerWidth=1440`, `outerHeight=884`, `innerWidth=1440`, `innerHeight=741`, `devicePixelRatio=2`
  - `200%` 原生：`outerWidth=1440`, `outerHeight=884`, `innerWidth=720`, `innerHeight=370`, `devicePixelRatio=4`（**`effectiveZoomRatio = 2.0x`**）

### 2. 全量路由检查结果（35 / 35 通过）
- 覆盖全部 34 条预览路由（`/`、`/search?q=stone`、`/collections/all`、全部样例商品页含 `/products/stone-study`、`/blogs/journal` 及 3 篇不同模板文章、`/cart`、`/pages/preview`、`/pages/about`、`/pages/our-world`、`/pages/how-it-works`、`/pages/policy`、`/pages/faq`、`/pages/account-details`、`/pages/my-home`、`/pages/verify`、`/pages/wishlist`、`/pages/checkout`、`/pages/orders`、`/pages/aftersales`、`/pages/email-preferences`、`/pages/my-pieces`、`/pages/order-lookup`、`/pages/payment-preview`、`/pages/reading`、`/visual-missing-page`）另加测算结果页 `/pages/reading?reading=cbebec38-7e2d-47bf-bcf9-6d7eff7e5f76`：
  - **横向溢出路由数**：**`0`**（全部 `scrollWidth <= clientWidth`）
  - **页头裁切路由数**：**`0`**
  - **无无障碍名称可见控件数**：**`0`**
  - **本地截图与 JSON 归档**（gitignored 工作区目录）：
    - `intake/workspace/f3/wo07-native-200-2026-12-07T08-56-40.544Z/report.json`（含 35 张 `zoom200_*.png`）
    - `intake/workspace/f3/wo07-native-200-flows/flows-report.json`（含 5 张关键流程截图 `flow1_drawer_200.png` … `flow5_verify_200.png`）

---

## 三、任务 2 实测明细：键盘与辅助技术（AXTree）五流程走查（`37a4103`）

> **方法与边界说明**：在原生 200% 缩放的桌面 Chrome 中全程仅用键盘（`Tab` / `Enter` / `Escape`）操作，并采集 Chromium 完整 WAI-ARIA 无障碍树（`CDP Accessibility.getFullAXTree`，即 macOS VoiceOver 消费的同一无障碍树）核对角色、名称、状态与实时区播报；人工开启 VoiceOver 语音抽听作为上线前可选人工抽检项单独列明，不与自动 AXTree 混同。

| 流程与页面 | 焦点顺序与开关焦点回落 | 控件名称与 ARIA 状态 | 报错与状态播报（AXTree） | 结论 |
|---|---|---|---|---|
| **1. 首页导航与抽屉**（`/`） | 首跳 `Skip to content` → 公告链接 → `Open menu` → `Shop` → `Orfate` → `中文` → 搜索框 → `Submit search`；按 `Enter` 打开 `<dialog id="nav-drawer">` 后焦点自动进入抽屉落于 `Close menu`（`inDialog=true`），`Tab` 进入 `Discover my elements`；按 `Escape` 关闭后焦点准确回落至 `Open menu` | 触发按钮具备 `aria-haspopup="dialog"` 与名称 `Open menu`；打开后 AXTree 暴露 `dialog` 角色；0 处无名控件 | 抽屉开关状态与模态隔离正常 | **通过** |
| **2. 测算表单与结果**（`/pages/reading`） | Intro `[data-reading-start]` 按 `Enter` 进 Step 1（`h2` 带 `tabindex="-1"` 自动接管焦点）→ 切换 `Someone else` / `Myself` → `[data-reading-next]` 进 Step 2（`h2` 接管焦点，0 溢出）→ 选国家 `US` + 城市组合框 `#ReadingQuery` 键盘选定后 `Enter` 提交进入结果页（0 溢出） | Step 1 主体按钮正确切换 `aria-pressed="true"/"false"`；Step 2 城市输入具备 `role="combobox"`、`aria-expanded="false"→"true"→"false"` 与 `role="option"`；结果页暴露 `banner`/`navigation`/`main`/`contentinfo`/`status` 地标及 13 级标题 | 未填必填项提交时 AXTree 触发 `role="alert"` 报错播报；结果页具备 `role="status"` 实时区 | **通过** |
| **3. 商品到购物袋抽屉与结账**（`/products/stone-study` → `/pages/checkout`） | 商品页加购控件可见且 0 溢出；聚焦 `[data-open-bag]`（`Shopping bag`）按 `Enter` 打开 `<dialog data-bag-drawer>`，焦点落于 `Close bag`（`inDialog=true`）；按 `Escape` 关闭后焦点准确回落至 `Shopping bag`；结账页 0 溢出 | 触发链接具备 `aria-haspopup="dialog"` 与名称 `Shopping bag`；打开后 AXTree 暴露 `dialog`；结账页 0 处无名控件，地标完整 | 结账页暴露 3 处 `status` 实时区 | **通过** |
| **4. 订单与查单**（`/pages/orders`、`/pages/order-lookup`） | 键盘 `Tab` 顺序遍历查单输入项与提交按钮，原生 200% 缩放下 0 溢出 | 全部表单控件具备可见标签与无障碍名称（0 处无名控件） | 输入非法格式按 `Enter` 提交后 AXTree 触发 `role="alert"` 校验报错播报 | **通过** |
| **5. 作品查验**（`/pages/verify`） | 键盘 `Tab` 顺序遍历 `#VerifyPieceNumber` 与 4 段 `#VerifyCardCode1..4` 及提交按钮，原生 200% 缩放下 0 溢出 | 全部 5 个输入框均通过 `aria-describedby="VerifyStatus"` 关联状态提示；0 处无名控件 | 输入非法校验码按 `Enter` 提交后，`#VerifyStatus`（`role="status"`）在 AXTree 实时暴露 `status: "Check the 12-character code on the card."` | **通过** |

- **本次走查缺陷数**：**`0`**（无需代码改动，已同步修正 [`frontend/storefront/tools/visual-acceptance.mjs`](../frontend/storefront/tools/visual-acceptance.mjs) 5 项路由映射并验证 Theme Check 0 报错）。

---

## 四、任务 5 登记：AVX-512 严格模式与当前机器基准（卷 2 §4.7 建议项）

- **当前验证机器条件**：Apple Silicon `arm64`（`macOS-27.2.1-arm64-arm-64bit`，`Python 3.12.16`，`NumPy 2.5.3`），`numpy.show_runtime()` 实测 SIMD 扩展为 `NEON / NEON_FP16 / NEON_VFPV4 / ASIMD / ASIMDHP / ASIMDDP`，不含 `x86_64 AVX-512`。
- **当前候选提交默认容差模式基准（`37a4103`）**：执行 `python -m tools.verify_reference` 全过——需求引擎 **311 条、不一致 0**；颜色与产品构成 **27 / 27 通过、失败 0**（Q1 全精度最大绝对差 `5.1e-13`，存储值与报错文字 100% 全等）。
- **建议项留证计划**：待接入确认支持 AVX-512 的固定 `x86_64` 节点后，记录该节点 `numpy.show_runtime()` 并执行 `ORFATE_STRICT_FLOAT=1 OPENBLAS_NUM_THREADS=1 python -m tools.verify_reference` 补充留证。

---

## 五、遗留项与并行安排

| 遗留项 | 对应任务 | 当前状态 | 责任角色 |
|---|---|---|---|
| **设计人工签收 264 张 `v4.7` 截图**（及正式 5600K 商拍图上传后深色模式像素复验） | WO07 任务 3 | 待验证（可与 S-01–S-09 并行）；本地索引位于 `intake/workspace/f3/visual-2026-12-07T05-45-59.534Z/index.html`，如审阅方无法访问本地目录需先提供获准的内部截图包 | 设计负责人 |
| **macOS VoiceOver 语音人工抽听复核**（可选人工签字补强） | WO07 任务 2 | 键盘与 Chromium 完整 AXTree 5 流程已 0 缺陷通过；生产上线前可由 QA 开启 VoiceOver 语音人工抽听确认 | 前端 QA |
| **真机内置浏览器四组实测**（iOS / Android × Instagram / TikTok，含邮箱验证码、登录回跳、刷新会话、退出与外部浏览器回退） | WO07 任务 4（补充 04） | 待验证（待真机设备与开发店访问范围确认后使用脱敏测试账号执行） | 店铺 QA |
| **固定 AVX-512 节点严格浮点模式留档**（卷 2 §4.7 建议项） | WO07 任务 5 | 建议项已登记（`arm64` 默认容差 311/0 与 27/27 已全过） | 算法 / 运维 |

### 本地重现命令
```bash
cd frontend/storefront
node tools/design-audit.mjs theme/assets/orfate.css chrome
npm run acceptance:visual
npm run check && npm test
```
