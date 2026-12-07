# 工单 07｜Orfate `v4.7` 视觉基准、原生 200% 缩放与无障碍验收报告

> **初版验收日期**：2026-12-07（`4d2c10d02afe`） ｜ **原生 200% 缩放与 AXTree 补验**：2026-12-07（`37a4103`，含 [WO07 尾项工单](WO07-CLOSEOUT-WORK-ORDER.md)） ｜ **VoiceOver 语音补验**：2026-12-07（`eac8552`，含 [WO07 VoiceOver 补验工单](WO07-VOICEOVER-FOLLOWUP.md)） ｜ **购物袋异步焦点复测**：2026-12-07（候选提交 **`e797283`**，含 [WO07 购物袋异步焦点复测工单](WO07-BAG-FOCUS-AND-MOBILE-WORK-ORDER.md)） ｜ **执行人**：Antigravity
> **规范口径**：《Orfate 系统技术手册》卷 1 §12.3–12.4、卷 2 §4.7、卷 3 §9、卷 6 §4.5 与 §5；按[裁决 01](F2-DECISION-AND-SIGNOFF-PACK.md#裁决-01视觉与交互蓝本版本v47-vs-v26) 批准方案 A 以 `Orfate_店铺预览_v4.7.html` 为首期蓝本，同时严格保留卷 1 `v1.0.4` 36 组设计变量基线。
> **主题 CSS 校验和（`frontend/storefront/theme/assets/orfate.css`）**：`e6d795c56635b34d…`（本次 VoiceOver 补验未修改 CSS）

---

## 一、总览与逐项状态（明确区分等效视口、原生 200% 缩放、AXTree 与 VoiceOver 实际语音）

| 验收项 | 覆盖范围与测试环境 | 实测结果 | 状态 | 责任角色 |
|---|---|---|---|---|
| **设计变量核对**（`design-audit.mjs`） | `4d2c10d`，3 宽度（1440 / 834 / 390）× 浅/深 × 6 配色 = 36 组合 | **1,527 / 1,527 项全过**，0 偏差 | **已通过** | 前端 / 发布 |
| **四组合全量视觉截图**（`visual-acceptance.mjs`） | `4d2c10d`，29 个模板页 × 3 宽度 × 上下文 12 配色 | **264 张全页截图生成完毕**，0 处横向溢出 | **部分覆盖（待设计签收）** | 设计负责人 / 前端 QA |
| **200% 等效视口（既有记录保留）** | `4d2c10d`，34 条预览路由，`720 CSS px / DPR 2` 等效视口 | **34 / 34 路由零溢出**（`overflows: []`） | **已通过（等效视口）** | 前端 QA |
| **任务 1｜桌面浏览器原生 200% 缩放** | **`37a4103`**，`macOS 27.2.1 (arm64)`，**Google Chrome `158.0.8127.108`**，桌面窗口 `1440×884`，Chromium 原生页面缩放 `200%`（`default_zoom_level = log(2)/log(1.2)`，实测 `dpr: 2 → 4`、`innerWidth: 1440 → 720`，`effectiveZoomRatio = 2.0`） | **35 / 35 路由零横向溢出**（34 条标准路由 + 测算结果页）、0 处页头裁切、0 处无名控件；导航/抽屉、测算、商品/购物袋/结账、订单查单、查验 5 条关键流程端到端操作正常 | **已通过（本地原生 200% 缩放）** | 前端 QA |
| **任务 2A｜键盘与 Chromium AXTree 暴露（既有证据）** | **`37a4103`**，上述原生 200% 缩放 Chrome 全程键盘操作（`Tab` / `Enter` / `Escape`）+ `CDP Accessibility.getFullAXTree` | 5 条核心流程焦点顺序、抽屉开关焦点回落、控件无障碍名称、表单校验与 `role="status"`/`alert` 实时区暴露 0 缺陷 | **已通过（键盘与 AXTree）** | 前端 QA |
| **任务 2B｜macOS VoiceOver 五流程实际语音补验与购物袋异步焦点复测** | **`eac8552` → `e797283`**，`macOS 27.2.1 (arm64, Build 26B7131)`，**Google Chrome `158.0.8127.108`**，桌面窗口 `1440×884`、原生 `200%` 缩放（`innerWidth=720`, `dpr=4`），开启系统 **VoiceOver**（系统语言 `zh-Hans-CN`、字幕面板 `caption window enabled = true`、AppleScript 实时采集 `content of last phrase` 原文），全程键盘操作 + 本地合成测试数据 | ① 五流程初测暴露 **3 处真实焦点/语音缺陷**，修复后（`eac8552`）5/5 流程全过；② 购物袋慢响应（`PATCH /cart` 延迟 `900ms`）复测复现了响应前 Tab 切换被抢焦及 `.bag-status:empty{display:none}` 导致实时区不播报的问题，修复后（`e797283`）新增常驻无障碍树 `[data-bag-live]`、焦点保留逻辑及可重复 Playwright 回归（`shopping-bag.spec.ts` **3/3 通过**），慢响应 3 种场景 + 修改收件人 + 移除商品均经键盘与 VoiceOver 复测通过 | **已通过（本地桌面 Chrome + VoiceOver 实机语音 + 慢响应回归）** | 前端 QA |
| **自动无障碍检查（axe-core）** | `4d2c10d`，29 模板 88 次扫描（`wcag2a`/`wcag2aa`/`wcag21a`/`wcag21aa`） | **88 / 88 次零违规** | **部分覆盖（待正式内容复扫）** | 前端 QA / 设计 |
| **减少动态效果**（`prefers-reduced-motion`） | `4d2c10d`，主视觉轮播推进 7s + 88 组合过渡时长 | 轮播不自动切换；**88 / 88 过渡数为 0** | **已通过** | 前端 QA |
| **深色模式作品图像素不变** | `4d2c10d`，商品主图 40×40 中心像素 × 3 宽度 × 6 配色 | **18 / 18 全等**（零滤镜/零色偏） | **部分覆盖（正式商拍到位后复验）** | 设计负责人 / 前端 QA |
| **静态产物零禁用字段 + Theme Check + 单测 + 慢响应回归** | `4d2c10d` → `37a4103` → `eac8552` → `e797283`，26 个前端构建产物 | 0 禁用字段；Theme Check 0 错误/0 警告；Node 单测 4/4；`npx playwright test tests/shopping-bag.spec.ts` **3/3 通过** | **已通过** | 前端 / 安全 |
| **任务 3｜设计人工签收（264 张截图）** | [设计签收台账](WO07-DESIGN-SIGNOFF-LEDGER.md)；本机索引 `intake/workspace/f3/visual-2026-12-07T05-45-59.534Z/review-gallery.html` 与 `index.html`；离线截图包 `intake/workspace/f3/orfate-wo07-visual-264-4d2c10d.zip`（`58.14 MB`） | 步骤 1 核验通过（**264 / 264 张 PNG 全部可读**，`0` 损坏/`0` 断链，`4d2c10d..89cb891` `orfate.css` 校验和未变、视觉零差异）；已签收 **0** / 有差异 **0** / 待复验 **0** / 待审阅 **264**，已列为待办事项等待设计负责人择期审阅签收 | **待验证（已列为待办，待设计负责人书面签收）** | 设计负责人 |
| **任务 4｜真机内置浏览器（补充 04）** | iOS / Android × Instagram / TikTok 四组真机矩阵 | 当前不具备真机条件，按工单暂缓；待用户恢复该任务后再确认设备、测试账号及未发布开发店草稿访问范围 | **待验证（暂缓）** | 店铺 QA |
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

## 三、任务 2A 既有证据：键盘与 Chromium AXTree 实时区暴露（`37a4103`）

> **边界说明**：本节仅记录 `37a4103` 在原生 200% 缩放 Chrome 中通过 `CDP Accessibility.getFullAXTree` 验证的 WAI-ARIA 无障碍树与实时区暴露证据，与第四节 macOS VoiceOver 实际语音记录严格分列，不互相替代。

| 流程与页面 | 焦点顺序与开关焦点回落 | 控件名称与 ARIA 状态 | 报错与实时区暴露（AXTree） | 结论 |
|---|---|---|---|---|
| **1. 首页导航与抽屉**（`/`） | 首跳 `Skip to content` → 公告链接 → `Open menu` → `Shop` → `Orfate` → `中文` → 搜索框 → `Submit search`；按 `Enter` 打开 `<dialog id="nav-drawer">` 后焦点自动落于 `Close menu`（`inDialog=true`），`Tab` 进入 `Discover my elements`；按 `Escape` 关闭后焦点准确回落至 `Open menu` | 触发按钮具备 `aria-haspopup="dialog"` 与名称 `Open menu`；打开后 AXTree 暴露 `dialog` 角色；0 处无名控件 | 抽屉开关状态与模态隔离正常 | **通过（AXTree）** |
| **2. 测算表单与结果**（`/pages/reading`） | Intro `[data-reading-start]` 按 `Enter` 进 Step 1（`h2` 带 `tabindex="-1"` 自动接管焦点）→ 切换 `Someone else` / `Myself` → `[data-reading-next]` 进 Step 2（`h2` 接管焦点，0 溢出）→ 选国家 `US` + 城市组合框 `#ReadingQuery` 键盘选定后 `Enter` 提交进入结果页（0 溢出） | Step 1 主体按钮正确切换 `aria-pressed="true"/"false"`；Step 2 城市输入具备 `role="combobox"`、`aria-expanded="false"→"true"→"false"` 与 `role="option"`；结果页暴露 `banner`/`navigation`/`main`/`contentinfo`/`status` 地标及 13 级标题 | 未填必填项提交时 AXTree 触发 `role="alert"` 报错暴露；结果页具备 `role="status"` 实时区 | **通过（AXTree）** |
| **3. 商品到购物袋抽屉与结账**（`/products/stone-study` → `/pages/checkout`） | 商品页加购控件可见且 0 溢出；聚焦 `[data-open-bag]`（`Shopping bag`）按 `Enter` 打开 `<dialog data-bag-drawer>`，焦点落于 `Close bag`（`inDialog=true`）；按 `Escape` 关闭后焦点准确回落至 `Shopping bag`；结账页 0 溢出 | 触发链接具备 `aria-haspopup="dialog"` 与名称 `Shopping bag`；打开后 AXTree 暴露 `dialog`；结账页 0 处无名控件，地标完整 | 结账页暴露 3 处 `status` 实时区 | **通过（AXTree）** |
| **4. 订单与查单**（`/pages/orders`、`/pages/order-lookup`） | 键盘 `Tab` 顺序遍历查单输入项与提交按钮，原生 200% 缩放下 0 溢出 | 全部表单控件具备可见标签与无障碍名称（0 处无名控件） | 输入非法格式按 `Enter` 提交后 AXTree 触发 `role="alert"` 校验报错暴露 | **通过（AXTree）** |
| **5. 作品查验**（`/pages/verify`） | 键盘 `Tab` 顺序遍历 `#VerifyPieceNumber` 与 `#VerifyCardCode1..3` 及提交按钮，原生 200% 缩放下 0 溢出 | 全部输入框均通过 `aria-describedby="VerifyStatus"` 关联状态提示；0 处无名控件 | 输入非法校验码按 `Enter` 提交后，`#VerifyStatus`（`role="status"`）在 AXTree 实时暴露 `status: "Check the 12-character code on the card."` | **通过（AXTree）** |

---

## 四、任务 2B 实测明细：macOS VoiceOver 五流程实际语音补验（`eac8552`）

### 1. 运行环境与 VoiceOver 设置
- **候选提交**：**`eac8552`**（基于 `fb79e67`，含下方 3 处实机 VoiceOver 缺陷修复；前端 `npm run build && npm run check && npm test` 全绿，Theme Check 0 错误/0 警告，4/4 单测通过）
- **操作系统**：`macOS 27.2.1 (arm64, Build 26B7131)`
- **浏览器**：桌面版 **Google Chrome `158.0.8127.108`**（本地预览 `http://127.0.0.1:4178/` + 合成测试数据代理，未连 AWS staging、未触碰生产及 Horizon 主题）
- **浏览器缩放**：桌面窗口 `1440 × 884`，Chromium 原生 **`200%`** 缩放（实测 `innerWidth=720`, `innerHeight=370`, `dpr=4`）
- **VoiceOver 设置**：系统原生 **VoiceOver** 开启，系统语言 `zh-Hans-CN`，字幕窗口启用（`caption window enabled = true`），经系统授权通过 VoiceOver AppleScript 实时采集每步真实播报 `content of last phrase` 原文
- **脱敏原始归档**（gitignored 本地工作区）：`intake/workspace/f3/wo07-voiceover-walkthrough/voiceover-transcript.json`（完整脱敏语音摘录已写入本节表格）

### 2. 初测发现的 3 处真实语音／焦点缺陷与修复复测记录

> 以下 3 处问题在静态 AXTree 走查中未暴露，由本次实机 macOS VoiceOver 走查直接检出，并已在 **`eac8552`** 完成最小化修复与实机复测通过：

1. **流程 2｜测算城市组合框选定选项后焦点掉回 `<body>`**
   - **复现步骤**：在 `/pages/reading` Step 2 选择国家 `US`，于 `#ReadingQuery` 输入 `New` 展开城市列表，按 `ArrowDown` 聚焦 `New York, NY` 后按 `Enter` 选中。
   - **修复前实测**：`pickCity()` 直接隐藏 `#ReadingCityList` 而未归还焦点，导致 `document.activeElement` 落回 `<body>`。
   - **修复实现**：[`frontend/storefront/src/pages/reading.ts`](../frontend/storefront/src/pages/reading.ts) 在 `pickCity()` 与列表内按 `Escape` 时通过 `suppressCityOpen` 守卫把焦点安全归还至 `#ReadingQuery`（不重复弹出列表），并补充 `ArrowDown`/`ArrowUp` 选项间键盘导航。
   - **修复后复测**：焦点稳落 `<input id="ReadingQuery" role="combobox" aria-expanded="false">`，VoiceOver 实测朗读 `New York, NY （1/1）` → `New York, NY Birth city 列表框弹出 已折叠 组合框` → `已折叠 New York, NY`。
2. **流程 3｜购物袋抽屉修改数量／移除商品时焦点掉出弹窗且无变化播报**
   - **复现步骤**：在 `/products/stone-study` 按 `Enter` 点击 `Add to bag` 打开 `<dialog data-bag-drawer>`，修改数量为 `3` 后按 `Enter` 提交 `Update quantity`。
   - **修复前实测**：`busy()` 禁用提交按钮叠加 `drawBag()` 执行 `items.replaceChildren()` 导致焦点掉出弹窗落回 `<body>`（`inDialog=false`），且 `drawBag()` 将 `[data-bag-status]` 清空为 `""`，VoiceOver 仅朗读 `Update quantity 按钮`，随后静默、完全未传达数量变化。
   - **修复实现**：[`frontend/storefront/src/pages/shopping-bag.ts`](../frontend/storefront/src/pages/shopping-bag.ts) 与 [`frontend/storefront/src/zh-CN.json`](../frontend/storefront/src/zh-CN.json) 新增 `"Quantity updated."`（`数量已更新。`）与 `"Item removed from bag."`（`已从购物袋移除。`），在改数量、改收件人、移除商品后写入 `[data-bag-status]`（`role="status"`）并将焦点落于弹窗内状态区（`tabIndex=-1`），确保焦点留在弹窗内且状态变化立即播报。
   - **修复后复测**：改数量后焦点停留在 `<p role="status">Quantity updated.</p>`（`inDialog=true`），VoiceOver 实测朗读 **`Quantity updated. 状态`**；移除商品后焦点停留在 `<p role="status">Item removed from bag.</p>`（`inDialog=true`），VoiceOver 实测朗读 **`Item removed from bag. 状态`**。
3. **流程 3｜结账页 Contact → Delivery 步骤切换在 VoiceOver 下异步失焦**
   - **复现步骤**：在 `/pages/checkout` 填写 `test@example.com` 后聚焦 `Continue to delivery` 按 `Enter`。
   - **修复前实测**：同步隐藏当前 `<form data-checkout-contact>` 导致开启 VoiceOver 时系统辅助功能异步失焦，焦点落回 `<body>` 且未朗读 `Delivery` 标题。
   - **修复实现**：[`frontend/storefront/src/pages/checkout.ts`](../frontend/storefront/src/pages/checkout.ts) 在 `switchTo()` 中先显示目标步骤再隐藏前一步，并在 `60ms` 后若焦点被异步清回 `<body>` 则保底聚焦目标步骤 `<h2>`。
   - **修复后复测**：焦点稳落 `<h2>Delivery</h2>`，VoiceOver 实测朗读 **`标题级别2 Delivery`**。

### 3. 五条核心流程实际 VoiceOver 语音核验明细（`eac8552` 复测通过）

| 流程与页面 | 触发操作（全程键盘 + 合成数据） | 实测焦点位置 | 预期信息 | VoiceOver 实际朗读内容（`content of last phrase` 原文） | 结论 | 证据位置 |
|---|---|---|---|---|---|---|
| **1. 首页导航与抽屉**<br>（`/`） | ① 聚焦 `Open menu`；② `Enter` 打开抽屉；③ `Tab` 下移；④ `Escape` 关闭 | ① `button[aria-label="Open menu"]`；② `button[aria-label="Close menu"]`（`inDialog=true`）；③ `a`（`Discover my elements`，`inDialog=true`）；④ 准确回落 `Open menu`（`inDialog=false`） | 打开后朗读对话框和首个焦点元素；关闭后焦点返回触发按钮并朗读 | ① `Open menu 对话框弹出 按钮 Primary navigation 导航`<br>② `Menu 对话框 包含6个项目 Close menu 按钮`<br>③ `链接 Discover my elements Store menu 导航`<br>④ `Open menu 对话框弹出 按钮 Primary navigation 导航` | **通过** | 本表脱敏记录；本地 `voiceover-transcript.json`（`flow1_home_nav_drawer`） |
| **2. 测算表单与结果**<br>（`/pages/reading`） | ① `Enter` 开始进 Step 1；② 切换 `Someone else` / `Myself`；③ `Enter` 进 Step 2；④ 空表单提交触发必填报错；⑤ 填 `1995-06-15 10:30`、国家 `US`，城市框输入 `New` → `ArrowDown` + `Enter` 选中 `New York, NY`；⑥ `Enter` 提交出结果 | ① `<h2>Who is this reading for?</h2>`；② `button[aria-pressed="true"]`；③ `<h2>Birth details</h2>`；④ `#ReadingYear`；⑤ `#ReadingQuery`（`role="combobox"`, `aria-expanded="true"→"false"`，修复后不再掉回 `<body>`）；⑥ `<h1>Your reading points to Metal</h1>` | 步骤切换、主体切换、必填报错、城市组合框展开/选项/选中折叠、测算结果与解读状态均有清晰语音反馈 | ① `Start my reading 按钮 主体内容` → `标题级别2 Who is this reading for?`<br>② `Someone else 切换按钮 Person 组` → `已选择 Someone else 切换按钮`；`Myself 切换按钮` → `已选择 Myself 切换按钮`<br>③ `Continue 按钮 主体内容` → `标题级别2 Birth details`<br>④ `Calculate my reading 按钮` → `请在列表中选择一项。 请在列表中选择一项。`<br>⑤ `已展开 列表框 3个项目` → `New York, NY （1/1）` → `New York, NY Birth city 列表框弹出 已折叠 组合框` → `已折叠 New York, NY`<br>⑥ `Calculate my reading 按钮` → `Sample five-element interpretation for local VoiceOver verification.` | **通过（修复后复测通过）** | [`reading.ts`](../frontend/storefront/src/pages/reading.ts)；本表脱敏记录；本地 `voiceover-transcript.json`（`flow2_reading`） |
| **3. 商品、购物袋与结账**<br>（`/products/stone-study` → 购物袋抽屉 → `/pages/checkout`） | ① `Enter` 加购打开抽屉；② 改数量为 `3` 按 `Enter` 提交 `Update quantity`；③ `Escape` 关闭回商品页；④ 从页头 `Shopping bag` `Enter` 打开抽屉并 `Enter` 移除商品后 `Escape` 关闭；⑤ `/pages/checkout` 空邮箱提交；⑥ 填 `test@example.com` 进 Delivery；⑦ 邮编填 `00000` 触发服务端 `validation_failed`；⑧ 改 `10001` 进 Review | ① `Close bag`（`inDialog=true`）；② `<p role="status">Quantity updated.</p>`（`inDialog=true`）；③ 回落 `Add to bag`；④ 移除后 `<p role="status">Item removed from bag.</p>`（`inDialog=true`），`Escape` 回落 `Shopping bag, 1 item`；⑤ `#CheckoutEmail`；⑥ `<h2>Delivery</h2>`；⑦ 提交后实时区播报；⑧ `<h2>Review order</h2>` | 抽屉开关与焦点回落可听辨；购物袋数量变更与移除有状态播报且不丢焦；结账页前端必填与服务端错误、步骤切换均有语音传达 | ① `Add to bag 按钮 文章标记` → `Shopping bag 对话框 包含3个项目 Close bag 按钮`<br>② `Update quantity 按钮` → `Quantity updated. 状态`<br>③ `Add to bag 按钮 文章标记`<br>④ `对话框弹出 链接 Shopping bag, 4 items Store tools 导航` → `Shopping bag 对话框 包含3个项目 Close bag 按钮` → `Remove Stone Study from bag 按钮` → `Item removed from bag. 状态` → `对话框弹出 链接 Shopping bag, 1 item Store tools 导航`<br>⑤ `Continue to delivery 按钮 主体内容` → `请填写此字段。 请填写此字段。`<br>⑥ `Continue to delivery 按钮` → `标题级别2 Delivery`<br>⑦ `Review order 按钮 主体内容` → `Check the highlighted information and try again.`<br>⑧ `Review order 按钮 主体内容` → `标题级别2 Review order` | **通过（修复后复测通过）** | [`shopping-bag.ts`](../frontend/storefront/src/pages/shopping-bag.ts)；[`checkout.ts`](../frontend/storefront/src/pages/checkout.ts)；本表脱敏记录；本地 `voiceover-transcript.json`（`flow3_product_bag_checkout`） |
| **4. 订单与查单**<br>（`/pages/order-lookup`） | ① `Tab` 浏览单号与邮箱输入框；② 提交不存在的合成单号 `OF-0000…0000` + `wrong@example.com`；③ 提交有效合成单号 `OF-0123456789ABCDEF0123456789ABCDEF` + `test@example.com` | ① `#OrderLookupNumber` → `#OrderLookupEmail`；② 触发 `[data-order-status]`（`role="status"`）；③ 焦点自动移至结果 `<h2>OF-0123456789ABCDEF0123456789ABCDEF</h2>` | 两个输入项标签、必填属性、未找到订单错误提示及成功查单结果标题均可听辨 | ① `Order number 必需 编辑文本`；`Email used at checkout 必需 菜单弹出 邮箱`<br>② `Find order 按钮` → `We couldn’t find an order with those details.`<br>③ `Find order 按钮` → `标题级别2 OF-0123456789ABCDEF0123456789ABCDEF` | **通过** | 本表脱敏记录；本地 `voiceover-transcript.json`（`flow4_order_lookup`） |
| **5. 作品查验**<br>（`/pages/verify`） | ① `Tab` 依次遍历作品编号与 3 段卡片验证码；② 编号输 `BAD` 提交；③ 编号输 `OF-00000001`、验证码输无效 `AAAA-BBBB-CCCC` 提交；④ 验证码改有效合成校验码 `2345-6789-ABC9` 提交 | ① `#VerifyPieceNumber` → `#VerifyCardCode1` → `#VerifyCardCode2` → `#VerifyCardCode3`；② 回焦 `#VerifyPieceNumber`（`aria-invalid="true"`）；③ 回焦 `#VerifyCardCode1`（`aria-invalid="true"`）；④ 聚焦 `<h2 id="VerifyPieceTitle">Stone Study</h2>` | 作品编号与 3 段验证码输入项可清晰区分识别；两类校验错误与验证成功状态更新均有语音反馈 | ① `Engraved piece number OF-00000001 必需 编辑文本`；`Card code, part 1 of 3 XXXX 必需 编辑文本 Card code 组`；`Card code, part 2 of 3 XXXX 必需 编辑文本`；`Card code, part 3 of 3 XXXX 必需 编辑文本`<br>② `Verify piece 按钮` → `Check the number engraved on the piece.`<br>③ `Verify piece 按钮 主体内容` → `Check the 12-character code on the card.`<br>④ `Verify piece 按钮 主体内容` → `Piece verified.` | **通过** | 本表脱敏记录；本地 `voiceover-transcript.json`（`flow5_verify_piece`） |

### 4. 购物袋慢响应异步焦点复测、修复与回归（`e797283`）

- **复现基线与实测条件**：先在交班基线 `869190f`（含 `eac8552`）对本地合成预览注入 **`900ms` 延迟 `PATCH /cart`** 响应并留证（本地 `intake/workspace/f3/wo07-bag-slow-focus/slow-bag-before.json`）：
  - **已复现焦点抢夺**：在响应前 `Tab` 切至 `Checkout` 链接（场景 2A）或 `Remove Stone Study from bag` 按钮（场景 2B），`900ms` 后 `status.focus()` 无条件将焦点抢回 `<p role="status">Quantity updated.</p>`；且未先校验抽屉是否仍处于打开状态（场景 3）。
  - **同步发现的实时区根因**：`orfate.css` 第 382 行存在 `.bag-status:empty{display:none}`，使 `[data-bag-status]` 为空时移出无障碍树，在场景 2A/2B 不移动焦点时浏览器不触发首次实时区播报。
- **最小修复与可重复回归（`e797283`）**：
  - [`frontend/storefront/src/pages/shopping-bag.ts`](../frontend/storefront/src/pages/shopping-bag.ts)：引入 `isOpenSurface` / `focusWasLost` / `announceBagUpdate` 及 `data-bag-control` 控件标识——仅当操作从购物袋内发起、抽屉/页面仍处于打开状态且焦点因按钮禁用而丢失（回落 `body`）时才聚焦状态区；若用户在慢响应期间已 `Tab` 至其他静态或重绘区控件，则保留其焦点（重绘区精准回焦对应控件）并向常驻实时区播报；若用户已按 `Esc` 关闭抽屉，则保持抽屉关闭、不抢回焦点。
  - [`frontend/storefront/theme/snippets/bag-content.liquid`](../frontend/storefront/theme/snippets/bag-content.liquid)：在不改动 `orfate.css`（保持 `v4.7` 样式与 CSS 校验和不变）的前提下新增常驻无障碍树的 `<p class="sr" data-bag-live role="status" aria-live="polite" aria-atomic="true"></p>`。
  - [`frontend/storefront/tests/shopping-bag.spec.ts`](../frontend/storefront/tests/shopping-bag.spec.ts)：新增可重复门控慢响应回归用例，覆盖等待响应、响应前 Tab 至 `Checkout`、响应前 Tab 至重绘 `Remove`、响应前 `Esc` 关闭、修改收件人与移除商品；运行命令 `cd frontend/storefront && npx playwright test tests/shopping-bag.spec.ts` **3 / 3 通过（4.9s）**，同时 `npm run build && npm run check && npm test` 全绿（Theme Check 0 错/0 警，Node 单测 4/4）。
- **修复后实机键盘与 macOS VoiceOver 复测明细（`e797283`，`900ms` 延迟，本地归档 `intake/workspace/f3/wo07-bag-slow-focus/slow-bag-after-vo.json`）**：

| 场景 | 响应前状态与焦点 | 响应到达后抽屉与焦点 | VoiceOver 实际朗读内容（`last phrase` 原文） | 结论 |
|---|---|---|---|---|
| **1. 改数量（1→3），等待响应** | 抽屉打开，提交前焦点在 `Update quantity` | 抽屉保持打开，数量更新为 `3`，状态为 `Quantity updated.`，焦点落于抽屉内 `<p role="status">Quantity updated.</p>`（`inDialog=true`） | `Update quantity 按钮` → **`Quantity updated. 状态`** | **通过** |
| **2A. 改数量（1→4），响应前 Tab 到 `Checkout`** | 抽屉打开，焦点已移至 `<a href="/pages/checkout">Checkout</a>` | 抽屉保持打开，数量更新为 `4`，`[data-bag-status]` 与 `[data-bag-live]` 更新为 `Quantity updated.`，焦点**保持在 `Checkout`**（`inDialog=true`） | `链接 Checkout` → **`Quantity updated.`**（未抢夺焦点） | **通过** |
| **2B. 改数量（1→5），响应前 Tab 到重绘区 `Remove`** | 抽屉打开，焦点已移至 `Remove Stone Study from bag` 按钮 | 抽屉保持打开，数量更新为 `5`，`[data-bag-status]` 与 `[data-bag-live]` 更新为 `Quantity updated.`，焦点**精准保持在重绘后的 `Remove Stone Study from bag` 按钮**（`inDialog=true`） | `Remove Stone Study from bag 按钮` → **`Remove Stone Study from bag 按钮 Remove Stone Study from bag 文章标记`**（焦点未被抢回状态区；`[data-bag-live]` 同步暴露 `Quantity updated.`） | **通过** |
| **3. 改数量（1→6），响应前按 `Esc` 关闭抽屉** | `Esc` 后 `drawerOpen=false`，焦点返回触发按钮 `Shopping bag, 1 item` | `900ms` 响应到达后**抽屉保持关闭**（`drawerOpen=false`），焦点**稳定留在 `Shopping bag` 触发按钮**，标签更新为 `Shopping bag, 6 items` | `对话框弹出 链接 Shopping bag, 1 item Store tools 导航` → **`Shopping bag, 6 items`** | **通过** |
| **附加回归｜修改收件人（Self → Alex）** | 抽屉打开，提交 `Save recipient` | 抽屉保持打开，状态为 `Recipient updated.`，焦点落于抽屉内 `<p role="status">Recipient updated.</p>`（`inDialog=true`） | `Save recipient 按钮 文章标记` → **`Recipient updated. 状态`** | **通过** |
| **附加回归｜移除商品（1→0 清空）** | 抽屉打开，提交 `Remove Stone Study from bag` | 抽屉保持打开，状态为 `Your bag is empty.`，焦点落于抽屉内 `<p role="status">Your bag is empty.</p>`（`inDialog=true`） | `Remove Stone Study from bag 按钮 Remove Stone Study from bag 文章标记` → **`Your bag is empty. 状态`** | **通过** |

---

## 五、任务 5 登记：AVX-512 严格模式与当前机器基准（卷 2 §4.7 建议项）

- **当前验证机器条件**：Apple Silicon `arm64`（`macOS-27.2.1-arm64-arm-64bit`，`Python 3.12.16`，`NumPy 2.5.3`），`numpy.show_runtime()` 实测 SIMD 扩展为 `NEON / NEON_FP16 / NEON_VFPV4 / ASIMD / ASIMDHP / ASIMDDP`，不含 `x86_64 AVX-512`。
- **当前候选提交默认容差模式基准（`37a4103`）**：执行 `python -m tools.verify_reference` 全过——需求引擎 **311 条、不一致 0**；颜色与产品构成 **27 / 27 通过、失败 0**（Q1 全精度最大绝对差 `5.1e-13`，存储值与报错文字 100% 全等）。
- **建议项留证计划**：待接入确认支持 AVX-512 的固定 `x86_64` 节点后，记录该节点 `numpy.show_runtime()` 并执行 `ORFATE_STRICT_FLOAT=1 OPENBLAS_NUM_THREADS=1 python -m tools.verify_reference` 补充留证。

---

## 六、遗留项与并行安排

| 遗留项 | 对应任务 | 当前状态 | 责任角色 |
|---|---|---|---|
| **设计人工签收 264 张 `v4.7` 截图**（及正式 5600K 商拍图上传后深色模式像素复验） | WO07 任务 3 | 待验证（**已列为待办事项**，可与 S-01–S-09 并行）；步骤 1 已核验 264/264 张 PNG 无损坏且 `4d2c10d..89cb891` 视觉零变更，台账见 [WO07-DESIGN-SIGNOFF-LEDGER.md](WO07-DESIGN-SIGNOFF-LEDGER.md)，本机交互画廊位于 `intake/workspace/f3/visual-2026-12-07T05-45-59.534Z/review-gallery.html`，离线包位于 `intake/workspace/f3/orfate-wo07-visual-264-4d2c10d.zip` | 设计负责人 |
| **真机内置浏览器四组实测**（iOS / Android × Instagram / TikTok，含邮箱验证码、登录回跳、刷新会话、退出与外部浏览器回退） | WO07 任务 4（补充 04） | 待验证（**当前暂缓**，待用户恢复该任务后再确认设备、测试账号与未发布开发店草稿访问范围） | 店铺 QA |
| **固定 AVX-512 节点严格浮点模式留档**（卷 2 §4.7 建议项） | WO07 任务 5 | 建议项已登记（`arm64` 默认容差 311/0 与 27/27 已全过） | 算法 / 运维 |

### 本地重现命令
```bash
cd frontend/storefront
npm run build
node tools/design-audit.mjs theme/assets/orfate.css chrome
npm run acceptance:visual
npm run check && npm test
npx playwright test tests/shopping-bag.spec.ts
```
