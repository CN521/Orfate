# 工单 WO07｜`v4.7` 264 张视觉截图索引与设计签收台账

> **工单依据**：[WO07 设计签收工单](WO07-DESIGN-SIGNOFF-WORK-ORDER.md) ｜ **关联报告**：[WO07 视觉与无障碍验收报告](WO07-VISUAL-ACCESSIBILITY-REPORT.md) ｜ **验收矩阵**：[首期验收矩阵](FIRST-RELEASE-MATRIX.md)
> **规范基线**：《Orfate 系统技术手册》卷 1 §12.4、卷 3 §9、卷 6 §4.5 与 §5；按[裁决 01](F2-DECISION-AND-SIGNOFF-PACK.md#裁决-01视觉与交互蓝本版本v47-vs-v26) 方案 A 以 `Orfate_店铺预览_v4.7.html` 为首期蓝本，同时保留卷 1 `v1.0.4` 36 组设计变量。
> **责任分工**：Antigravity（截图包核对、索引整理、差异修复与台账回写） ｜ **签收人**：**设计负责人**（须书面确认后方可关闭条目）

---

## 一、截图包核对与基线登记（步骤 1 已核验）

| 核对项 | 实测登记值 |
|---|---|
| **截图生成基线** | `4d2c10d02afe23534bb9ed42afa37bd369688711`（`4d2c10d`） |
| **当前交班基线** | `89cb891`（合入设计签收工单 `aeb44ee`） |
| **主题 CSS 校验和（`orfate.css`）** | `e6d795c56635b34d560575568a7b6526bef137069b8a1a91391e0f7535831b74`（`4d2c10d..89cb891` 期间 **100% 未变更**） |
| **`4d2c10d..89cb891` 主题视觉变更核查** | `frontend/storefront/theme/` 仅 `snippets/bag-content.liquid` 新增 1 行视觉隐藏 `.sr` 屏幕阅读器实时区（`0px`），**零视觉渲染差异** |
| **截图完整性核验** | **264 / 264 张 PNG 全部可读**（PNG 文件头与宽高有效，`0` 损坏、`0` 断链、最小单张 `46,056 B`、总计 `57.93 MB`、`0` 横向溢出） |
| **宽度覆盖** | 桌面 `1440×1000`、平板 `834×1112`、手机 `390×844`（3 宽度） |
| **配色规则覆盖** | 26 个公共模板页 × 2 配色（`light/dark × original`）× 3 宽度 = **156 张**；<br>3 个上下文主题色页（`collection`、`product`、`page.my-home`）× 12 配色（`light/dark × original/wood/fire/earth/metal/water`）× 3 宽度 = **108 张**；<br>合计 **264 张** |
| **本机原始索引入口** | `intake/workspace/f3/visual-2026-12-07T05-45-59.534Z/index.html`（含 `report.json`） |
| **本机交互审阅画廊** | `intake/workspace/f3/visual-2026-12-07T05-45-59.534Z/review-gallery.html`（支持按模板/宽度/浅深/配色筛选、缩略图预览、原图灯箱及一键导出 Markdown 签收清单） |
| **可转发离线内部截图包** | `intake/workspace/f3/orfate-wo07-visual-264-4d2c10d.zip`（`58.14 MB`，gitignored 本地文件；含 `index.html`、`review-gallery.html`、`report.json` 与全部 264 张 PNG，可供无法访问本机目录的设计负责人离线解压审阅） |

---

## 二、当前签收汇总（已列为待办事项，等待设计负责人择期书面审阅）

| 指标 | 数量 | 说明 |
|---|---:|---|
| **截图总数** | **264** | 29 个模板／页面样例 × 适用配色 × 3 宽度 |
| **已签收（通过）** | **0** | 等待设计负责人逐项审阅并书面确认 |
| **有差异** | **0** | 尚未发现或登记设计差异 |
| **待复验** | **0** | 差异修复后待设计复验数 |
| **待审阅（开放）** | **264** | 全部 29 个模板页等待设计负责人审阅 |

---

## 三、29 个模板页 × 配色 × 宽度逐项审阅清单（264 张）

> **审阅重点**：对照 `v4.7` 蓝本与卷 1 §12.4，核对布局、字体、配色（浅/深及上下文五主题）、关键控件与 `1440 / 834 / 390 px` 三种宽度下的呈现。每个模板页在设计负责人确认后将「结论」更新为 `通过` / `有差异` / `待复验` 并登记签收人与日期；部分组合存在差异时按单张截图拆分至第四节《设计差异与复验记录》。

### 3.1 上下文 12 配色模板（3 页 × 12 配色 × 3 宽度 = 108 张）

> 适用配色：`light/dark` × `{original, wood, fire, earth, metal, water}`；宽度：`1440 / 834 / 390 px`。

| # | 模板 | 路由 | 截图目录（相对索引目录） | 张数 | 结论 | 签收人 | 日期 | 备注 |
|---:|---|---|---|---:|---|---|---|---|
| 1 | `collection` | `/collections/all` | `collection/{1440,834,390}-{light,dark}-{original,wood,fire,earth,metal,water}.png` | 36 | 待审阅 | — | — | 含筛选、排序与 12 配色 |
| 2 | `product` | `/products/stone-study` | `product/{1440,834,390}-{light,dark}-{original,wood,fire,earth,metal,water}.png` | 36 | 待审阅 | — | — | 正式商拍到位后另复验深色模式中心像素 |
| 3 | `page.my-home` | `/pages/my-home` | `page.my-home/{1440,834,390}-{light,dark}-{original,wood,fire,earth,metal,water}.png` | 36 | 待审阅 | — | — | 个人主页上下文 12 配色 |

### 3.2 公共 2 配色模板（26 页 × 2 配色 × 3 宽度 = 156 张）

> 适用配色：`light-original`、`dark-original`；宽度：`1440 / 834 / 390 px`。

| # | 模板 | 路由 | 截图目录（相对索引目录） | 张数 | 结论 | 签收人 | 日期 | 备注 |
|---:|---|---|---|---:|---|---|---|---|
| 4 | `index` | `/` | `index/{1440,834,390}-{light,dark}-original.png` | 6 | 待审阅 | — | — | 首页主视觉与导航 |
| 5 | `search` | `/search?q=stone` | `search/{1440,834,390}-{light,dark}-original.png` | 6 | 待审阅 | — | — | 搜索结果页 |
| 6 | `blog` | `/blogs/journal` | `blog/{1440,834,390}-{light,dark}-original.png` | 6 | 待审阅 | — | — | 品牌日志列表 |
| 7 | `article` | `/blogs/journal/notes-on-stone` | `article/{1440,834,390}-{light,dark}-original.png` | 6 | 待审阅 | — | — | 标准文章页 |
| 8 | `article.gallery` | `/blogs/journal/gallery` | `article.gallery/{1440,834,390}-{light,dark}-original.png` | 6 | 待审阅 | — | — | 图集文章页 |
| 9 | `article.interview` | `/blogs/journal/interview` | `article.interview/{1440,834,390}-{light,dark}-original.png` | 6 | 待审阅 | — | — | 访谈文章页 |
| 10 | `cart` | `/cart` | `cart/{1440,834,390}-{light,dark}-original.png` | 6 | 待审阅 | — | — | 独立购物袋页 |
| 11 | `page` | `/pages/preview` | `page/{1440,834,390}-{light,dark}-original.png` | 6 | 待审阅 | — | — | 通用内容页 |
| 12 | `page.about` | `/pages/about` | `page.about/{1440,834,390}-{light,dark}-original.png` | 6 | 待审阅 | — | — | 关于 Orfate |
| 13 | `page.our-world` | `/pages/our-world` | `page.our-world/{1440,834,390}-{light,dark}-original.png` | 6 | 待审阅 | — | — | 品牌世界 |
| 14 | `page.how-it-works` | `/pages/how-it-works` | `page.how-it-works/{1440,834,390}-{light,dark}-original.png` | 6 | 待审阅 | — | — | 五行说明页 |
| 15 | `page.policy` | `/pages/policy` | `page.policy/{1440,834,390}-{light,dark}-original.png` | 6 | 待审阅 | — | — | 店铺政策页 |
| 16 | `page.faq` | `/pages/faq` | `page.faq/{1440,834,390}-{light,dark}-original.png` | 6 | 待审阅 | — | — | 常见问题页 |
| 17 | `page.account-details` | `/pages/account-details` | `page.account-details/{1440,834,390}-{light,dark}-original.png` | 6 | 待审阅 | — | — | 账户资料页 |
| 18 | `page.verify` | `/pages/verify` | `page.verify/{1440,834,390}-{light,dark}-original.png` | 6 | 待审阅 | — | — | 作品查验页 |
| 19 | `page.wishlist` | `/pages/wishlist` | `page.wishlist/{1440,834,390}-{light,dark}-original.png` | 6 | 待审阅 | — | — | 收藏页 |
| 20 | `page.aftersales` | `/pages/aftersales` | `page.aftersales/{1440,834,390}-{light,dark}-original.png` | 6 | 待审阅 | — | — | 售后页 |
| 21 | `page.email-preferences` | `/pages/email-preferences` | `page.email-preferences/{1440,834,390}-{light,dark}-original.png` | 6 | 待审阅 | — | — | 邮件偏好页 |
| 22 | `page.my-pieces` | `/pages/my-pieces` | `page.my-pieces/{1440,834,390}-{light,dark}-original.png` | 6 | 待审阅 | — | — | 我的饰品页 |
| 23 | `page.payment-preview` | `/pages/payment-preview` | `page.payment-preview/{1440,834,390}-{light,dark}-original.png` | 6 | 待审阅 | — | — | 付款预览页 |
| 24 | `page.checkout` | `/pages/checkout` | `page.checkout/{1440,834,390}-{light,dark}-original.png` | 6 | 待审阅 | — | — | 结账页 |
| 25 | `page.order-lookup` | `/pages/order-lookup` | `page.order-lookup/{1440,834,390}-{light,dark}-original.png` | 6 | 待审阅 | — | — | 访客查单页 |
| 26 | `page.orders` | `/pages/orders` | `page.orders/{1440,834,390}-{light,dark}-original.png` | 6 | 待审阅 | — | — | 订单列表页 |
| 27 | `page.reading` | `/pages/reading` | `page.reading/{1440,834,390}-{light,dark}-original.png` | 6 | 待审阅 | — | — | 测算入口与表单页 |
| 28 | `404` | `/visual-missing-page` | `404/{1440,834,390}-{light,dark}-original.png` | 6 | 待审阅 | — | — | 404 错误页 |
| 29 | `reading-result` | `/pages/reading?reading=cbebec38-7e2d-47bf-bcf9-6d7eff7e5f76` | `reading-result/{1440,834,390}-{light,dark}-original.png` | 6 | 待审阅 | — | — | 测算结果页 |

---

## 四、设计差异与复验记录（步骤 2–3）

> 若审阅中发现任何视觉差异，按行登记如下；修复后须补生成受影响页面/配色/宽度组合的前后截图并经设计负责人复验签收。

| 编号 | 页面与路由 | 配色 | 宽度 | 实际截图路径 | 参考画面 / 手册条款 | 预期效果 | 修改范围与候选提交 | 复验条件与状态 |
|---|---|---|---|---|---|---|---|---|
| *（暂无，待设计负责人审阅反馈）* | — | — | — | — | — | — | — | — |

---

## 五、设计负责人书面签收栏（步骤 4）

- **签收人**：`（待设计负责人填写）`
- **签收日期**：`（待填写）`
- **书面结论**：`待审阅（264 / 264 待确认）`
- **后续条件提示**：正式 5600K 天然石商拍图到位后，须按卷 1 §12.4 另行复验深色模式下作品图像素不变。
