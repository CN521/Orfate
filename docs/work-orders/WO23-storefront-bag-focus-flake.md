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
（按 §6.1 过渡期规则，审核记录写在分支外，合并后由项目经理归档）

## 修订记录
| 修订号 | 日期 | 修订人 | 变更内容 | 原因 |
| --- | --- | --- | --- | --- |
| r0 | 2026-12-18 | Claude | 首次下发 | — |
| r1 | 2026-12-18 | Antigravity | 修复动态模块加载失败后入口失效（增加 `bagFailed` 标志放行原生跳转）、补充 500 失败两次激活回归用例，合入最新 main（`7f90f6f`）并改由 `orfate-gh` 重开 PR | WO23-r0 审核（Claude）问题 1、2 |
