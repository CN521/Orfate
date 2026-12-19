# 工单 WO28｜vite 升级到 7.3.8（修复 WO27 基线中的 critical 告警）

> 来源：WO27 依赖漏洞扫描基线（`docs/quality/dependency-audit-baseline.md`）与 WO27-r0 审核建议 1。项目负责人 2026-12-19 10:10（UTC+8）在项目聊天中对“下一张小单给 TRAE 做 vite 升级”回复“ok”。项目经理 Claude 起草。执行人领取后把本文件作为分支第一个提交放入 `docs/work-orders/WO28-vite-upgrade.md`，同一提交在台账末尾新增 WO28 行（状态“进行中”，填工单位置、执行人 TRAE、审核 Claude、优先级 P2、依赖 WO27、基线、下发日期 2026-12-19、返工 0）。交付时把状态改为“待交付审核”。

执行人：TRAE　审核：Claude　复核（如需）：不适用
产品验收人：cheng　下发：2026-12-19
基线：**WO27 归档后的 main**（开工时以 `git fetch` 后的 `origin/main` 为准，不早于 `07e95ab`，回报写明提交号）　分支：`trae/wo28-vite-upgrade`
优先级：P2　预计规模：小（半天）
范围：`frontend/admin/package.json`、`frontend/admin/package-lock.json`、`frontend/storefront/package.json`、`frontend/storefront/package-lock.json`、`docs/quality/dependency-audit-baseline.md`、`docs/work-orders/WO28-vite-upgrade.md`、`docs/work-orders/README.md`（WO28 行）；明确不包括：其他任何依赖的升级、`glob`/`minimatch`/`@shopify/theme-check-*`（上游无修复）、业务代码、CI 工作流、GitHub 设置
风险等级：标准；理由：改前端构建工具版本，影响两个前端的构建产物，但不改源码
预计修改模块、共享资源、并行冲突风险：只动两个前端的依赖清单与锁文件；目前无并行工单改这些文件
适用规范版本：v0.4（试运行）

## DoR（下发前检查，项目经理填写）
- [x] 依据可访问：`docs/quality/dependency-audit-baseline.md`、两个 `package.json` 与锁文件、`.github/workflows/ci.yml`、`.github/workflows/storefront-ci.yml`
- [x] 修复版本存在：npm 上 `vite` 有 7.3.7、7.3.8；`npm audit` 给出的修复版本为 7.3.8（非大版本升级）
- [x] 不涉及外部环境与数据
- [x] 验收标准可验证
- [x] 不需要设计关卡
- [x] 执行人（TRAE）与审核人（Claude）不是同一方

## 依据
- WO27 基线：admin、storefront 完整依赖树中 `vite` 7.3.6 有 1 条 critical（GHSA-p4f5-76q4-ffq7）等 6 条公告，修复版本 7.3.8；运行时依赖（`--omit=dev`）无漏洞
- WO27-r0 审核建议 1：基线报告误写 `vite` 在 `^7` 范围内，实为两处精确锁定 `"vite": "7.3.6"`

## 现状
两个前端 `package.json` 均精确锁定 `"vite": "7.3.6"`。`vite` 只用于构建和本地开发服务器（admin 的 `npm run dev` 监听 localhost），不随产物上线。

## 设计关卡
不适用。

## 任务
| 步骤 | 要求 | 验收证据 |
| --- | --- | --- |
| 1 | 两个前端把 `vite` 从 `7.3.6` 改为精确的 `7.3.8`（保持精确锁定写法，不改成 `^`）。用 Node 24 的 npm 更新锁文件（例如 `npm install vite@7.3.8 --save-exact`），**锁文件只允许出现 vite 及其因此必需的传递依赖变化**；若出现无关包变化，回退后改用更窄的方式，或在回报里逐个说明原因 | 差异；锁文件变动包清单 |
| 2 | 两个前端各自跑 CI 同样的命令：admin `npm ci && npm run build`；storefront `npm ci && npm run build && npm run check && npm test && npm run test:browser` | 回报中的命令与结果；PR 上 `admin`、`storefront` 两个 job 绿 |
| 3 | 两个前端重跑 `npm audit --omit=dev` 与完整 `npm audit`，确认 `vite` 告警消失；storefront 剩余 `glob`、`minimatch`、`@shopify/theme-check-*` 共 4 条 moderate 属预期 | 回报中的数量；PR 上 `dependency-audit` 产物 |
| 4 | 更新 `docs/quality/dependency-audit-baseline.md`：加一节“更新记录（WO28）”写明日期、提交、升级后各清单数量；把 `vite` 建议栏“在现有 `^7` 范围内”改为“两处精确锁定 7.3.6，需改 `package.json` 与锁文件（WO28 已执行）”；原 2026-12-18 的基线数字保留不删 | 文件差异 |

## 测试要求
- 上表步骤 2 的命令全部通过
- `python3.12 tools/check_work_orders.py --work-orders docs/work-orders --releases docs/releases` 通过
- `git diff --check` 无输出
- PR CI：`gate` 绿；`dependency-audit` 产物中 admin 完整树 0、storefront 完整树只剩 4 条 moderate

## 迁移、数据与回滚
不涉及数据。回滚为 revert 合并提交。

## 上线与回滚
本单不发布。新版 `vite` 会随下一次正式发布构建的前端产物生效；发布本身另行报批。

## 不在本单范围
- 其他依赖升级（包括 `npm audit fix` 的整体修复，**不要运行 `npm audit fix`**）
- `glob`、`minimatch`、`@shopify/theme-check-*`（上游无修复，继续暂缓）
- 把 `dependency-audit` 改为必过检查
- WO27 审核建议 2（JSON 中 `error` 字段识别），另行安排

## 文档更新
`docs/quality/dependency-audit-baseline.md`（任务 4）。

## 外部环境授权
无。只推送 `trae/wo28-vite-upgrade`，用 `~/.local/bin/orfate-gh pr create` 开 PR（在本仓库工作树内运行）。不触发 `release.yml`，不改 GitHub 设置。

## 执行环境提醒
- 独立工作树：`git -C ~/work/Orfate/Orfate fetch origin && git -C ~/work/Orfate/Orfate worktree add ~/work/Orfate/wt-trae-wo28 -b trae/wo28-vite-upgrade origin/main`
- 该工作树设 `git config user.name "TRAE"`、`git config user.email "trae@local.invalid"`
- **锁文件请用 Node 24 生成**（与 `.nvmrc`、CI 一致；本机默认 Node 26 的 npm 可能改写锁文件格式或无关字段）。若本机无法切换到 Node 24，先停下回报，不要用 Node 26 提交锁文件
- storefront 浏览器测试用本机已装的 Playwright
- WO27 的工作树 `~/work/Orfate/wt-trae-wo27` 已无用，可用 `git worktree remove` 清理（可选，回报里说明）

## 完成标准（DoD）
- 任务 1–4 完成，CI 全绿，`vite` critical 告警消失
- 锁文件变化仅限 vite 相关
- 审核通过，项目负责人批准合并

## 验收方式
项目负责人无需单独验收；审核通过即可合并。

## 回报格式
文件名 `WO28-回报-TRAE给Claude-r0.md`。工单号、基线与最终提交、PR 链接、变更文件、锁文件变动包清单（包名、旧版本→新版本）、实际运行的命令与结果（含 Node/npm 版本）、升级前后 audit 数量、偏离工单之处、剩余缺口、外部环境状态（应为“未改动”）、`git config user.name/user.email` 核对结果。

## 交接与受阻记录
无。

## 审核记录

> 由项目经理于 2026-12-19 合并后经归档 PR 写入。审核原件存放在私有仓库 `Orfate-private/work-order-originals/WO28-vite升级/`（文件名按规范 §4.1），这里只登记结论和要点。PR [#21](https://github.com/CN521/Orfate/pull/21) 由 orfate-bot 开启，项目负责人于 2026-12-19 15:30（UTC+8）批准并合并，合并提交 `b59e606`。

| 轮次 | 审核人 | 审核提交 | 结论 | 要点 |
| --- | --- | --- | --- | --- |
| r0 | Claude | `8b679b0` | 通过 | 两处 vite 精确改为 7.3.8，锁文件只动 vite（integrity 与 registry 一致，7.3.6/7.3.8 依赖声明相同）；审核环境复跑 audit：admin 完整树 0，storefront 只剩 4 条上游无修复的 moderate；基线报告已加更新记录并更正 `^7` 措辞。偏离裁定：执行人在本机用 Homebrew 安装 keg-only `node@24` 生成锁文件，接受、不回退；此后在项目负责人本机安装、卸载或升级软件须先经其同意。项目负责人 2026-12-19 15:13 决定本机默认 Node 保持 26，Orfate 前端工作使用 node@24 |

## 修订记录
| 修订号 | 日期 | 修订人 | 变更内容 | 原因 |
| --- | --- | --- | --- | --- |
| r0 | 2026-12-19 | Claude | 首次下发 | — |
