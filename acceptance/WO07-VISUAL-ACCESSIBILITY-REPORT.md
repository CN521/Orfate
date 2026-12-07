# 工单 07｜Orfate `v4.7` 视觉基准、无障碍与静态边界验收报告

> **验收日期**：2026-12-07（台北时间） ｜ **执行人**：Antigravity
> **代码与产物基线**：`CN521/Orfate` 提交 `4d2c10d02afe`（含工单 06 Shopify Inbox 原生客服组件接线），按[裁决 01](F2-DECISION-AND-SIGNOFF-PACK.md#裁决-01视觉与交互蓝本版本v47-vs-v26) 批准方案 A，以 `Orfate_店铺预览_v4.7.html` 为首期视觉与交互蓝本，同时严格保留卷 1 `v1.0.4` 36 组设计变量基线。
> **主题 CSS 校验和（`frontend/storefront/theme/assets/orfate.css`）**：`e6d795c56635b34d…`

---

## 一、总览与结论

| 验收项（卷 1 §12.4 / 卷 3 §9） | 覆盖范围 | 实测结果 | 状态 |
|---|---|---|---|
| **设计变量核对**（`design-audit.mjs`） | 3 宽度（1440 / 834 / 390）× 浅/深 × 6 配色 = 36 组合 | **1,527 / 1,527 项全过**，0 偏差 | **通过** |
| **四组合全量视觉截图**（`visual-acceptance.mjs`） | 29 个模板页 × 3 宽度（1440 / 834 / 390）× 上下文 12 配色（原色 + 五行 × 浅/深） | **264 张全页截图生成完毕**，0 处横向溢出 | **通过（待设计人工签字）** |
| **200% 等效视口零横向滚动** | 全站 34 条预览路由，720 CSS px 视口（1440px 下 200% 等效视口，DPR 2；非浏览器原生 200% 缩放） | **34 / 34 路由零溢出**（`overflows: []`） | **部分通过（等效视口已过，原生 200% 缩放仍待单独留证）** |
| **自动无障碍检查（axe-core）** | 29 模板全配色共 88 次扫描（`wcag2a`、`wcag2aa`、`wcag21a`、`wcag21aa`） | **88 / 88 次零违规**（0 critical / serious / moderate / minor） | **通过** |
| **减少动态效果**（`prefers-reduced-motion`） | 首页轮播时钟推进 7 秒 + 全模板 88 组合过渡时长检查 | 轮播不自动切换（`passed: true`）；**88 / 88 过渡数为 0** | **通过** |
| **深色模式作品图像素不变** | 商品主图 40×40 中心区域浅/深模式逐像素比对 × 3 宽度 × 6 配色 | **18 / 18 全等**（零滤镜、零色偏） | **通过** |
| **静态产物零禁用字段扫描** | `frontend/storefront/theme/assets/` 全部 26 个 JS/CSS 构建产物 | **0 命中**（不含任何命理算法/原始评分/成本/毛利/供应商标识） | **通过** |
| **Shopify Theme Check 与前端单测** | `npm run check` + `npm test` | Theme Check **0 errors / 0 warnings**；Node 单测 **4 / 4 通过** | **通过** |

---

## 二、本次顺手修复的验收工具问题

- 修正 [`frontend/storefront/tools/visual-acceptance.mjs`](../frontend/storefront/tools/visual-acceptance.mjs)：补全 `v4.7` 下通过 `page-content.liquid` 按 handle 路由的 5 个页面模板映射（`page.checkout`、`page.my-home`、`page.order-lookup`、`page.orders`、`page.reading`）及通用 `page`（`/pages/preview`），确保 `npm run acceptance:visual` 在最新 `v4.7` 代码上可一键完整重现全部 29 模板、264 张截图与 88 次 axe 扫描。

---

## 三、本地截图包与重现命令

- 本次全量 264 张截图与交互索引目录（本地未入 Git 的工作区目录）：
  - `intake/workspace/f3/visual-2026-12-07T05-45-59.534Z/index.html`
  - `intake/workspace/f3/visual-2026-12-07T05-45-59.534Z/report.json`
- 任意开发机一键重现命令：
  ```bash
  cd frontend/storefront
  node tools/design-audit.mjs theme/assets/orfate.css chrome
  npm run acceptance:visual
  npm run check && npm test
  ```

---

## 四、剩余需人工/真机补齐项（不阻塞工程）

1. **设计负责人视觉签字**：在本地打开 `intake/workspace/f3/visual-2026-12-07T05-45-59.534Z/index.html` 逐页确认 `v4.7` 12 配色 × 3 宽度截图（若审阅方无法访问本地目录，需先提供可访问的内部截图包）；待正式 5600K 天然石商拍图上传后复验一次深色模式零色偏。
2. **原生浏览器 200% 缩放与辅助技术留证**：本次 34/34 路由零溢出属于 `720 CSS px / DPR 2` 的 **200% 等效视口验证**；仍需在桌面真实浏览器开启原生 200% 缩放及屏幕阅读器走查并留证。
3. **真机内置浏览器验收（补充 04）**：待正式/开发店开启公网访问时，在 iOS / Android 真机的 Instagram 与 TikTok 内置浏览器验证 Shopify 客户账户发码登录、回跳与退出。
4. **AVX-512 严格浮点模式留档（卷 2 §4.7 建议项）**：当前开发机为 Apple Silicon（`arm64`），待接入确认支持 AVX-512 的固定 `x86_64` 节点后执行一次 `ORFATE_STRICT_FLOAT=1 python -m tools.verify_reference` 留证。
