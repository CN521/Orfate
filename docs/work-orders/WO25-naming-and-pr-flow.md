# 工单 WO25｜交接文件命名规则与现行合并流程入规范

> 来源：项目负责人 2026-12-18 21:17（UTC+8）要求统一工单命名并在决策卡选择“按这套规则执行”；WO21 完成后需要把 PR 流程与 `orfate-gh` 规则写入规范。项目经理 Claude 起草并执行（仅文档），Codex 审核。

执行人：Claude　审核：Codex　复核（如需）：不适用
产品验收人：cheng　下发：2026-12-18
基线：main = 893bbdd　分支：claude/wo25-naming-pr-flow
优先级：P2　预计规模：小（半天）
范围：`docs/DEVELOPMENT_PROCESS.md`、`AGENTS.md`、`docs/work-orders/README.md`、`docs/decisions/README.md`、`docs/handbook-index.md`、本工单；明确不包括：业务代码、CI、`tools/`、GitHub 设置
风险等级：轻量；理由：仅文档，规则内容已获项目负责人批准或已由 WO21 实施
预计修改模块、共享资源、并行冲突风险：只改上述文档；与 WO11、WO23 分支无文件交集
适用规范版本：v0.4（试运行）

## DoR（下发前检查，项目经理填写）
- [x] 基线：893bbdd，main CI 通过
- [x] 依据可访问：项目负责人决策卡选择、WO21 操作单核对记录
- [x] 不涉及外部环境，无数据
- [x] 验收标准可验证：工单校验脚本通过
- [x] 不需要设计关卡
- [x] 执行人（Claude）与审核人（Codex）不是同一方

## 依据
- 项目负责人 2026-12-18 21:17 要求与决策卡选择“按这套规则执行”
- WO21 阶段 A、B 核对记录（规则集 `main-protection`、机器账户 `orfate-bot`、`orfate-gh`）；项目负责人 18:43 决定“我推分支，Mac 端用机器账户开 PR”

## 现状
- §4.1 没有交接文件命名规则；项目文件中的文件名为英文，难以分辨类型与收发方
- §6.1 仍以过渡期规则为现行流程；AGENTS.md 没有 `orfate-gh` 规则

## 设计关卡
不适用。

## 任务
| 步骤 | 要求 | 验收证据 |
| --- | --- | --- |
| 1 | §4.1 增加交接文件命名规则与示例；写明仓库内文件名不变 | 差异 |
| 2 | §6.1 增加现行合并流程，过渡期规则标为已失效；§3、§7.2、§7.3、§11.3 中审核记录位置、合并人、状态操作人与 §6.1 一致（r1） | 差异 |
| 3 | AGENTS.md 增加 main 受保护、`orfate-gh pr create`、交接文件命名 | 差异 |
| 4 | 文末实施状态与 CHANGELOG；台账登记 WO25 | 差异；脚本通过 |
| 5 | 处理 PR #10 审核（Codex r0，需修改）两项遗留：私有仓库补归档 19:08 起的批准摘录（私有提交 `c6ba27a`）并更新公开引用；手册索引合订本行标明 HTML，并说明 PDF 哈希在私有清单 | 差异；私有仓库提交 |

## 测试要求
`python tools/check_work_orders.py --work-orders docs/work-orders --releases docs/releases` 通过；`git diff --check` 无输出。

## 迁移、数据与回滚
不涉及。回滚为 revert 合并提交。

## 上线与回滚
不涉及。

## 不在本单范围
- 修改校验脚本或仓库内工单文件名
- GitHub 设置

## 文档更新
即本单内容。

## 外部环境授权
无。只推送 `claude/wo25-naming-pr-flow`；PR 由本机会话以 orfate-bot 代开。

## 完成标准（DoD）
- 任务 1–5 完成，脚本通过；任务 5 的两项 PR #10 遗留（私有提交 `c6ba27a` 的批准摘录、合订本 HTML 标注）属验收范围
- 审核“通过”后由项目负责人批准合并

## 验收方式
项目负责人无需单独验收。

## 回报格式
工单号、基线与最终提交、变更文件、脚本输出、剩余缺口。

## 交接与受阻记录
无。

## 审核记录

> 由项目经理于 2026-12-18 合并后经归档 PR 写入；原件为项目文件 `work-orders/WO25-命名规则与合并流程/` 下的两份审核文件。

### r0（审核人 Codex，审核提交 6f51a4b，结论：需修改）

日期时间：2026-12-18 21:28（UTC+8）
审核人：Codex　执行人：Claude
PR：[#11](https://github.com/CN521/Orfate/pull/11)；分支 `claude/wo25-naming-pr-flow`
基线 `893bbdd30abd1d8e6d46706f0d9611dd892bc9e4`；审核 Head `6f51a4b6dd3133e542620b5e11840e53feeca4ad`；累积 diff `893bbdd..6f51a4b`，含 `fb8e15d` 与 PR #10 遗留修订。风险等级：轻量。

#### 结论

**需修改。** PR #10 两项遗留已销项，命名规则及 §6.1 新流程基本正确。规范中现行合并主体和审核顺序的其他通用条款仍与 §6.1 冲突，须统一；WO25 的 DoD 也尚未纳入任务 5。仅审核，不合并。

#### 验证证据

| 项目 | 结果 | 实际核查 |
| --- | --- | --- |
| 范围 | 通过 | 6 个 Markdown 文件，未修改业务、测试、工具、CI 或 GitHub 设置 |
| 交接命名 | 通过 | §4.1 五类文件、收发方与修订号、审核/裁决结论后缀及实例明确；仓库英文工单文件名保持不变；实际本记录按该规则命名 |
| 现行门禁 | 通过（§6.1 本节） | 只读核查 ruleset 29892330 active、默认分支、无 bypass、禁止删除和强推、仅 merge、required approvals=1、dismiss stale=true、gate required 且 strict=true；PR #11 作者 orfate-bot，本机仓库中运行 `~/.local/bin/orfate-gh api user --jq .login` 得 orfate-bot，SSH push URL 正确。API 显示 require_last_push_approval=false，和 WO21 原计划该选项的描述不一致，另由负责人核对 WO21 设置；§6.1 当前记载的一人审批与旧批准失效本身属实 |
| PR #10 遗留 1 | 通过 | 只读读取私有仓库提交 `c6ba27a` 对应批准摘录，19:08、19:10、21:17 及 18:43 的时刻与决策文本匹配；公开引用已更新 |
| PR #10 遗留 2 | 通过 | 合订本明确 HTML，所有公开 SHA-256 值未改，与上一轮 8/8 手册实证一致；PDF 哈希指向私有 manifest |
| 校验脚本 | 通过 | 候选独立归档副本上运行 `python3 tools/check_work_orders.py --work-orders docs/work-orders --releases docs/releases`，输出 `Verified 25 ledger entries and 7 work order files.` |
| 静态检查 | 通过 | `git diff --check 893bbdd..6f51a4b` 无提示；Gitleaks 累积 2 个提交零泄露 |
| PR CI | 通过 | PR #11 的审核 Head 下 checks、changes、admin、image、gate 成功；storefront 正确跳过 |
| 外部环境 | 通过 | 只读核查，未修改设置、分支或私有文件，无发布行为 |

#### 问题清单

| # | 严重度 | 位置 | 交付要求 |
| --- | --- | --- | --- |
| 1 | 需修改 | `docs/DEVELOPMENT_PROCESS.md:168–170,367–373,473,481,620–622` | §6.1 新流程要求独立审核记录保存在分支外，负责人在审核及 gate 通过后以 CN521 审批和合并；现行通用流程仍要求“先写入 PR 审核”、执行人合并，§7.2 与 §11.3 也把合并交给执行人并把 PR 审批列为技术审核完成前提。实际执行者共同使用机器账户，不能按旧流程自批。请一致地引用 §6.1：技术审核记录在分支外绑定 Head SHA，负责人批准合并是后续门禁，推进状态的操作人与证据同步调整；保留历史过渡规则为备查。§6.1 首条 PR 责任描述补充 Claude 由本机机器账户代开。不得改 GitHub 设置。 |
| 2 | 需修改（低） | `docs/work-orders/WO25-naming-and-pr-flow.md` 完成标准（DoD） | r0 补充的任务 5 已完成，但 DoD 仍仅写任务 1–4。请改为 1–5，并明确两项归档遗留的证据属验收范围。 |

#### 遗留事项

PR #10 两项遗留已经完成，无需再次改动私有批准记录或手册哈希。WO21 原操作单所列最近一次推送审批选项，由项目负责人后续核对，不在 WO25 的 GitHub 设置范围。规范修订待负责人批准；本审核记录保存在分支外，未合并、未提交 PR 评论。

### r1（审核人 Codex，审核提交 60f85ca，结论：通过）

日期时间：2026-12-18 21:37（UTC+8）
审核人：Codex　执行人：Claude
PR：[#11](https://github.com/CN521/Orfate/pull/11)；分支 `claude/wo25-naming-pr-flow`
基线 `893bbdd30abd1d8e6d46706f0d9611dd892bc9e4`；上一轮审核 `6f51a4b`；本轮审核 Head `60f85cafbd4a05f632ea0a09aacfc6f523064b75`。
累积 diff `893bbdd..60f85ca`；整改 diff `6f51a4b..60f85ca`；风险等级：轻量。

#### 一、结论

**通过。** r0 问题 1、2 均已完成整改，累积变更符合 WO25 任务 1–5。当前 Head 的 CI 门禁通过，待项目负责人按 §6.1 审批并合并。

#### 二、r0 问题逐项复审

| 序号 | 原问题 | 复审证据 | 结论 |
| --- | --- | --- | --- |
| 1 | 通用审核、合并、状态操作人与 §6.1 现行流程冲突 | `docs/DEVELOPMENT_PROCESS.md:168–170` 分支外独立审核、绑定 Head SHA、负责人在 gate 通过后批准并合并；`:367–373` 机器账户开 PR，Claude 由本机会话代开，负责人审批，合并后独立归档 PR；`:473,481–487` 合并职责与技术审核、PR 审批的顺序已对齐；`:620–622` 待合并与已合并的操作人及证据已同步；`:382` 合并后 main 失败由执行人处理，项目经理代码由复核开发处理。过渡期规则明确失效、保留备查 | 通过 |
| 2 | DoD 未纳入任务 5 | `docs/work-orders/WO25-naming-and-pr-flow.md` 完成标准明确任务 1–5，私有提交 `c6ba27a` 批准摘录与合订本 HTML 标注均纳入验收；修订记录登记 r1 | 通过 |

#### 三、累积范围与验证证据

| 项目 | 结果 | 核查证据 |
| --- | --- | --- |
| 范围 | 通过 | 累积 4 个提交，仅 6 个 Markdown 文件；r1 两个提交 `562ce79`、`60f85ca` 仅修改规范及 WO25 工单。无业务、CI、工具或设置变更 |
| 交接命名 | 通过 | §4.1、AGENTS.md 的中文交接命名、发出/接收方、修订号及结论后缀一致，仓内英文工单名保留 |
| GitHub 门禁 | 通过 | 本轮重新只读核对规则集 29892330：active、默认分支、无 bypass、不得强推、仅 merge、1 人审批、旧批准失效、严格 gate；PR 作者 orfate-bot |
| PR #10 遗留事项 | 通过 | r0 已实证核对私有提交 `c6ba27a` 批准摘录、手册哈希与 HTML 标注；本轮对应两个公开索引无新增修改，既有两项整改保留 |
| 工单校验 | 通过 | 从 `60f85ca` 独立 git archive 提取后执行 `python3 tools/check_work_orders.py --work-orders docs/work-orders --releases docs/releases`，输出 `Verified 25 ledger entries and 7 work order files.` |
| 静态检查 | 通过 | `git diff --check 893bbdd..60f85ca` 无输出；`gitleaks git Orfate --redact --log-opts='893bbdd..60f85ca' --no-banner` 扫描 4 个提交，0 泄露 |
| PR CI | 通过 | [运行 50305727411](https://github.com/CN521/Orfate/actions/runs/50305727411)，checks、changes、admin、image、gate 均成功；storefront 按文档变更范围跳过。复审结束时 PR Head、base 均与上述审核提交和基线一致，PR 仍为 OPEN |

#### 四、遗留及后续

- 本单无新增需返工的问题。WO21 原操作单中的 `require_last_push_approval` 选项实际仍为 false，由项目负责人另行核对，沿用 r0 审核记录的独立待办。
- CI 有 actions/checkout@v4 的 Node.js 20 弃用提示，当前检查成功；不属于 WO25 文档整改范围。
- 项目负责人可按现行流程核对最终 Head SHA、CI 并完成 GitHub Approve 与合并。合并后由项目经理核对 main CI、通过归档 PR 回写审核记录及台账（含 r1 返工次数）。
- 本轮仅审核，记录存放于项目工单目录、Git 仓库之外；未合并、未提交 PR 评论、未修改 GitHub 设置或任何外部运行环境。

### 合并

项目负责人于 2026-12-18 21:41（UTC+8）在 GitHub 批准并合并 [PR #11](https://github.com/CN521/Orfate/pull/11)（作者 orfate-bot），合并提交 `90010bc`（父提交 893bbdd、60f85ca）。

## 修订记录
| 修订号 | 日期 | 修订人 | 变更内容 | 原因 |
| --- | --- | --- | --- | --- |
| r0 | 2026-12-18 | Claude | 首次下发 | — |
| r0 补充 | 2026-12-18 | Claude | 并入 PR #10 审核遗留两项（任务 5） | PR #10 在审核结论“需修改”时已合并，遗留项在此补齐 |
| r1 | 2026-12-18 | Claude | 通用条款与 §6.1 统一；§6.1 首条写明 PR 由机器账户开；DoD 改为任务 1–5 | WO25-r0 审核（Codex）问题 1、2 |
