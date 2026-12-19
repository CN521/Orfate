# 工单 WO27｜依赖漏洞扫描基线（只出报告，不拦合并）

> 来源：WO22（质量基线）拆分，项目负责人 2026-12-18 23:09（UTC+8）决策卡选择“两件一起做”同意先做此部分，作为 TRAE 第一张工单。项目经理 Claude 起草。执行人领取后把本文件作为分支第一个提交放入 `docs/work-orders/WO27-dependency-audit-baseline.md`，同一提交把台账 WO27 行去掉“预留”、状态改“已下发”、填写工单位置、执行人、审核、基线。

执行人：TRAE　审核：Claude　复核（如需）：不适用
产品验收人：cheng　下发：2026-12-18
基线：**WO26 合并后的 main（不早于 `c9aebde`）**（台账已有 WO27 预留行；开工时以 `git fetch` 后的 `origin/main` 为准，回报写明提交号）　分支：`trae/wo27-dependency-audit`
优先级：P2　预计规模：小（半天到一天）
范围：`.github/workflows/ci.yml`（新增一个**不进入 `gate`** 的报告型 job）、`docs/quality/dependency-audit-baseline.md`（新建）、`docs/work-orders/WO27-dependency-audit-baseline.md`、`docs/work-orders/README.md`（WO27 行）；明确不包括：升级或替换任何依赖、改业务代码、改 `gate` 的 `needs`、改 GitHub 设置
风险等级：标准；理由：改 CI 工作流，但新增 job 不阻断合并
预计修改模块、共享资源、并行冲突风险：只动 CI 与新文档；与 WO11（PR #14）无文件交集
适用规范版本：v0.4（试运行）

## DoR（下发前检查，项目经理填写）
- [x] 依据可访问：`requirements.txt`、`frontend/admin/package-lock.json`、`frontend/storefront/package-lock.json`、`.github/workflows/ci.yml`
- [x] 不涉及外部环境（只用 GitHub Actions 的公开漏洞库），无数据
- [x] 验收标准可验证
- [x] 不需要设计关卡
- [x] 执行人（TRAE）与审核人（Claude）不是同一方

## 依据
- 规范 v0.4 附录 C 与 WO22 预留项“依赖漏洞”
- WO19 已固定 Python 3.12 / Node 24 工具链与 `gate` 汇总检查

## 现状
CI 不检查依赖漏洞；仓库没有依赖漏洞基线。

## 设计关卡
不适用。

## 任务
| 步骤 | 要求 | 验收证据 |
| --- | --- | --- |
| 1 | 在 `ci.yml` 新增 job `dependency-audit`：Python 3.12 下运行 `pip-audit -r requirements.txt`；Node 24 下分别在 `frontend/admin`、`frontend/storefront` 运行 `npm audit --omit=dev` 与完整 `npm audit`（两次，区分运行时依赖与开发依赖）。工具版本固定（如 `pip-audit==<具体版本>`）。输出 JSON 与可读文本，用 `actions/upload-artifact` 上传 | 差异；PR 上该 job 的运行链接与产物名 |
| 2 | 该 job **发现漏洞也不得失败**（命令用 `|| true` 或 `continue-on-error: true`，二选一并说明理由），且**不加入 `gate` 的 `needs`**。工具本身运行出错（如网络失败）要在 job 日志里清楚可见 | 差异；`gate` 行未改 |
| 3 | 新建 `docs/quality/dependency-audit-baseline.md`：日期、基线提交、三个清单各自的漏洞数（按严重级别）、每条漏洞的包名、当前版本、修复版本、是运行时还是开发依赖、建议（升级 / 暂缓 / 不受影响及理由）。不在本单升级任何依赖 | 文件 |
| 4 | 本地复现：在自己的工作树和独立虚拟环境里跑同样的命令，结果与 CI 产物一致（数量对得上） | 回报中的命令与输出摘要 |

## 测试要求
- `python3.12 tools/check_work_orders.py --work-orders docs/work-orders --releases docs/releases` 通过
- `git diff --check` 无输出
- PR CI：原有 `gate` 绿；新 job 正常跑完并上传产物

## 迁移、数据与回滚
不涉及。回滚为 revert 合并提交。

## 上线与回滚
不涉及运行时。

## 不在本单范围
- 升级、锁定或替换任何依赖（列入基线报告的建议，后续另开工单）
- 让漏洞扫描成为必过检查（等基线清零后由项目负责人决定）
- 覆盖率、类型检查（WO22）

## 文档更新
`docs/quality/dependency-audit-baseline.md`。

## 外部环境授权
无。只推送 `trae/wo27-dependency-audit`，用 `~/.local/bin/orfate-gh pr create` 开 PR（在本仓库工作树内运行）。不触发 `release.yml`，不改 GitHub 设置。

## 执行环境提醒
- 先建独立工作树：`git -C ~/work/Orfate/Orfate fetch origin && git -C ~/work/Orfate/Orfate worktree add ~/work/Orfate/wt-trae-wo27 -b trae/wo27-dependency-audit origin/main`
- 在该工作树设 `git config user.name "TRAE"`、`git config user.email "trae@local.invalid"`
- Python 用 `python3.12` 建自己的虚拟环境（不要用共用工作树的 `.venv`，也不要用默认的 3.15）；Node 本机是 26，CI 是 24，回报写明实际版本
- `npm audit` 需要 `node_modules` 时先在自己的工作树里 `npm ci`

## 完成标准（DoD）
- 任务 1–4 完成，CI 原有检查全绿，新 job 产物可下载
- 基线报告数据与 CI 产物一致
- 审核通过，项目负责人批准合并

## 验收方式
项目负责人无需单独验收；审核通过即可合并。

## 回报格式
文件名 `WO27-回报-TRAE给Claude-r0.md`。工单号、基线与最终提交、PR 链接、变更文件、实际运行的命令与结果（含工具版本）、新 job 运行链接、偏离工单之处、剩余缺口、外部环境状态（应为“未改动”）、`git config user.name/user.email` 核对结果。

## 交接与受阻记录
无。

## 审核记录

> 由项目经理于 2026-12-19 合并后经归档 PR 写入。审核原件存放在私有仓库 `Orfate-private/work-order-originals/WO27-依赖漏洞扫描基线/`（文件名按规范 §4.1），这里只登记结论和要点。PR [#19](https://github.com/CN521/Orfate/pull/19) 由 orfate-bot 开启，项目负责人于 2026-12-19 10:10（UTC+8）批准并合并，合并提交 `07e95ab`。

| 轮次 | 审核人 | 审核提交 | 结论 | 要点 |
| --- | --- | --- | --- | --- |
| r0 | Claude | `a2f25cb` | 通过 | 范围限于 4 个文件，未升级依赖，`gate.needs` 未改；新 job 只报告不拦合并；审核环境独立复跑 pip-audit 与 npm audit，数量与基线报告一致；提交身份为 TRAE。建议 3 条（不影响合并）：基线报告 `vite` 一句误写为 `^7`（实为精确锁定 7.3.6），留待 vite 升级工单更正；JSON 校验未识别 npm 输出的 `error` 字段；台账领取状态应为“进行中”，系项目经理领取说明不完整，本次归档直接改为“已合并” |

本单通过并合并后，TRAE 满足 ADR-0006 的起步条件（完成一张标准风险工单并通过审核）。

## 修订记录
| 修订号 | 日期 | 修订人 | 变更内容 | 原因 |
| --- | --- | --- | --- | --- |
| r0 | 2026-12-18 | Claude | 首次下发 | — |
