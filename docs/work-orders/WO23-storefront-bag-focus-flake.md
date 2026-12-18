# 工单 WO23｜店铺购物袋慢响应焦点用例间歇失败

> 来源：WO19-r0 审核记录问题 2（PR #4 店铺 Playwright 一次 31/32 间歇失败，其他运行 32/32）。项目经理 Claude 于 2026-12-18 在项目文件 `work-orders/WO23-storefront-bag-focus-flake.md` 起草，经项目负责人转交执行人。执行人领取后把本文件作为分支第一个提交放入 `docs/work-orders/`，并在同一提交中把台账 WO23 行去掉“预留”、状态改“已下发”、填写工单位置、执行人、审核、基线。

执行人：Antigravity　审核：Claude　复核（如需）：不适用
产品验收人：cheng　下发：2026-12-18
基线：main = b89dc5f　分支：antigravity/wo23-bag-focus-flake
优先级：P2　预计规模：小到中（半天到 1 天）
范围：`frontend/storefront/` 的测试与（如确认是产品缺陷）购物袋焦点处理代码；明确不包括：后端、迁移、CI 工作流、`playwright.config.ts` 的重试次数
风险等级：标准；理由：可能改动店铺购物袋前端的焦点逻辑，影响无障碍体验
预计修改模块、共享资源、并行冲突风险：`frontend/storefront/tests/shopping-bag.spec.ts`，可能涉及 `frontend/storefront/src/` 购物袋抽屉相关文件；与 WO11（后端）、WO24（文档）无文件交集
适用规范版本：v0.4（试运行）

## DoR（下发前检查，项目经理填写）
- [x] 基线：b89dc5f，main CI 通过
- [x] 依据可访问：WO19-r0 审核记录问题 2；`frontend/storefront/tests/shopping-bag.spec.ts:94` 用例
- [x] 不涉及外部环境，使用本地预览与合成数据
- [x] 验收标准可验证（重复运行次数与通过率）
- [x] 不需要设计关卡（无表结构、权限、接口变化）
- [x] 执行人（Antigravity）与审核人（Claude）不是同一方

## 依据
- WO19-r0 审核记录问题 2
- 规范 v0.4 §6.7 AI 执行纪律；本单另行规定：不得以跳过、隔离或加重试让测试变绿

## 现状
- 用例 `slow bag updates preserve user focus across wait, tab and escape close, plus recipient and remove`（`shopping-bag.spec.ts:94` 起）在 CI 上偶发失败一次；未定位是测试时序问题还是产品焦点逻辑的竞态
- `playwright.config.ts` 未设置重试

## 设计关卡
不适用。

## 任务
| 步骤 | 要求 | 验收证据 |
| --- | --- | --- |
| 1 | 在基线上本地重复运行该用例（如 `npx playwright test tests/shopping-bag.spec.ts -g "slow bag updates" --repeat-each=50`，必要时加 CPU 限速或 `--workers` 变化），记录失败率和失败断言位置 | 命令与输出；失败截图或 trace（只用合成数据） |
| 2 | 找出根因，书面说明属于“测试等待不正确”还是“产品焦点竞态” | 根因说明（含代码位置） |
| 3 | 按根因修复：测试问题就改为等待可观察条件（不用固定 `waitForTimeout`）；产品问题就修焦点逻辑，并保持用例断言的用户体验不变 | 差异 |
| 4 | 修复后同样条件重复运行至少 100 次全部通过；完整跑店铺测试套件 | 命令与输出 |

## 测试要求
- 店铺（`frontend/storefront/`）：`npm ci`、`npm run build`、`npm run check`、`npm test`、`npm run test:browser`
- 不得通过增加重试、`test.skip`、`test.fixme`、放宽或删除断言让用例通过

## 迁移、数据与回滚
不涉及。回滚为 revert 合并提交。

## 上线与回滚
如改动店铺前端产品代码，随下一次主题发布，不单独发布；不触碰开发店已发布主题 “Horizon”。

## 不在本单范围
- 其他测试的稳定性
- CI 工作流、重试策略、GitHub 设置
- 后端与购物袋接口

## 文档更新
如根因属于产品代码，在 `docs/PROJECT_STATUS.md` 店铺部分补一句修复说明。

## 外部环境授权
无。只推送 `antigravity/wo23-bag-focus-flake`。

## 完成标准（DoD）
- 任务 1–4 完成，证据齐全；修复后 100 次重复运行全部通过
- 分支 PR 的 CI 通过（含店铺检查）
- 审核结论“通过”，按 §6.1 过渡期规则由审核人合并

## 验收方式
项目负责人无需单独验收；如改动产品代码，审核时附修复前后的行为说明。

## 回报格式
工单号、基线与最终提交、变更文件、复现命令与失败率、根因、修复说明、修复后运行结果、剩余缺口、外部环境状态（应为“未改动”）。

## 交接与受阻记录
无。

## 审核记录

> 由项目经理于 2026-12-18 合并后经归档 PR 写入；原件为项目文件 `work-orders/WO23-购物袋测试偶发失败/` 下的两份审核文件。本单按 WO25 后的现行流程执行：PR #13 由 orfate-bot 开启，项目负责人于 2026-12-18 22:23（UTC+8）批准并合并（合并提交 `c75624d`），验收标准中“由审核人合并”一句以现行流程为准。

### r0（审核人 Claude，审核提交 3fe9268，结论：需修改）

- 审核人：Claude　执行人：Antigravity　时间：2026-12-18 21:15（UTC+8）
- 审核提交：`3fe9268`（基线 `b89dc5f`，首提交 `b0b5e34`），分支 `antigravity/wo23-bag-focus-flake`，PR #7
- 方式：读完整累积 diff（6 个文件）、交付回报、`shopping-bag.ts` 的 `open()` 与触发器监听；核对 CI Run 50269897356 结果

### 结论：需修改（1 项，改动小）

根因分析成立：历史失败现场停在 `shopping-bag.spec.ts:142` 且页面跳到了 `/cart`，与“动态模块加载完成前点击购物袋链接走原生跳转”完全吻合；新增的“延迟 chunk”用例能稳定复现并验证修复。测试侧改为等待可观察的 `GET /cart` 响应，没有加重试、跳过或放宽断言，符合工单。100 次重复与全量店铺测试通过。

### 问题

| # | 级别 | 位置 | 问题 | 要求 |
| --- | --- | --- | --- | --- |
| 1 | 需修改 | `frontend/storefront/src/main.ts` 新增的 `.catch` | 模块加载失败时，只有当时已暂存的那一次点击会跳到 `/cart`。之后 `bagInitialized` 仍为 false，监听器继续 `preventDefault()` 并暂存触发器，但再也没有人处理，**购物袋入口从此点了没反应**。修复前，加载失败时链接至少还能正常跳转 | 加载失败时置一个标志（如 `bagFailed = true`），监听器见到该标志直接放行原生跳转；补一个用例：拦截 chunk 返回 500，先后两次激活入口都应跳到 `/cart` |
| 2 | 流程 | PR #7 | PR 作者是 CN521，按现行规则负责人无法批准 | 修复后关闭 PR #7，用 `orfate-gh pr create` 以 orfate-bot 重新开 PR；分支名不变 |

### 其他
- 合并前需先把最新 main 合并进分支（main 已前进到 `893bbdd`），CI 通过后由负责人批准合并。

### r1（审核人 Claude，审核提交 861a021，结论：通过）

- 审核人：Claude　执行人：Antigravity　时间：2026-12-18 22:25（UTC+8）
- 审核提交：`861a021`（基线 `b89dc5f`；合入 main `7f90f6f` 的合并提交 `2f22117`），分支 `antigravity/wo23-bag-focus-flake`，[PR #13](https://github.com/CN521/Orfate/pull/13)
- 方式：读相对 `origin/main@7f90f6f` 的完整累积 diff（6 个文件）和 r0→r1 增量；核对 PR #13 作者、PR #7 状态与 CI

### 结论：通过

### r0 问题逐项核对

| # | r0 问题 | 核对结果 |
| --- | --- | --- |
| 1 | 模块加载失败后购物袋入口失效 | 已销项。`main.ts` 新增 `bagFailed`，`.catch` 里置位并标记 `data-bag-ready="failed"`，监听器见到该标志直接放行原生跳转；暂存的那次点击照常跳 `/cart`。新用例覆盖两种情况：加载中点击、随后加载失败（跳 `/cart`）；页面上加载已失败后再点击（跳 `/cart`）。第二种正是 r0 指出的“点了没反应”场景 |
| 2 | PR 需由 orfate-bot 重开 | 已销项。PR #13 作者 `orfate-bot`，head `861a021`，base `main`；PR #7 已关闭 |

### 其他核对
- 分支已合入最新 main `7f90f6f`，与 main 无冲突；台账 WO24、WO25 行保留完好。
- PR #13 CI 全绿（changes、admin、checks、storefront、image、gate），店铺 34 通过 / 4 跳过（跳过项为既有条件跳过）。
- `git diff --check` 通过；未改后端、CI 工作流、`vendor/`、发布脚本，未操作开发店主题与 AWS。

### 归档时一并处理（不影响本次合并）
- 台账 WO23 行在归档 PR 中更新为已合并、返工次数 1。
- 工单文件“验收标准”里“按 §6.1 过渡期规则由审核人合并”已被 WO25 现行流程取代，归档时在审核记录里注明按现行流程（负责人批准合并）执行。

### 下一步
请项目负责人在 PR #13 页面批准并合并。

## 修订记录
| 修订号 | 日期 | 修订人 | 变更内容 | 原因 |
| --- | --- | --- | --- | --- |
| r0 | 2026-12-18 | Claude | 首次下发 | — |
| r1 | 2026-12-18 | Antigravity | 修复动态模块加载失败后入口失效（增加 `bagFailed` 标志放行原生跳转）、补充 500 失败两次激活回归用例，合入最新 main（`7f90f6f`）并改由 `orfate-gh` 重开 PR | WO23-r0 审核（Claude）问题 1、2 |
