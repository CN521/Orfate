# 工单 WO26｜TRAE 加入开发：规范、AGENTS.md、ADR-0006

> 来源：项目负责人 2026-12-18 22:45（UTC+8）要求加入 TRAE 为开发；TRAE 入组确认合格后，项目负责人 23:09 在决策卡选择“两件一起做”。项目经理 Claude 起草并执行（仅文档），Antigravity 审核（为 Codex 节省额度）。

执行人：Claude　审核：Antigravity　复核（如需）：不适用
产品验收人：cheng　下发：2026-12-18
基线：main = 01af853　分支：claude/wo26-trae-onboarding
优先级：P2　预计规模：小（半天）
范围：`docs/DEVELOPMENT_PROCESS.md`、`AGENTS.md`、`docs/templates/WO-template.md`、`docs/decisions/ADR-0006-trae-joins-as-developer.md`、`docs/decisions/README.md`、`docs/work-orders/README.md`、本工单；明确不包括：业务代码、CI、`tools/`、GitHub 设置
风险等级：轻量；理由：仅文档，内容已获项目负责人批准
预计修改模块、共享资源、并行冲突风险：只改上述文档；与 WO11（PR #14）无文件交集，台账行不同
适用规范版本：v0.4（试运行）

## DoR（下发前检查，项目经理填写）
- [x] 基线：01af853，main CI 通过
- [x] 依据可访问：项目负责人原话与决策卡选择；TRAE 入组确认（项目文件 `onboarding/入组-回报-TRAE给Claude-r0.md`，Mac 上 `工单/TRAE入组/`）
- [x] 不涉及外部环境，无数据
- [x] 验收标准可验证：工单校验脚本通过
- [x] 不需要设计关卡
- [x] 执行人（Claude）与审核人（Antigravity）不是同一方

## 依据
- 项目负责人 2026-12-18 22:45 要求、23:09 决策卡选择“两件一起做”
- TRAE 入组确认：工具可用性与 `orfate-gh` 实测输出

## 现状
- 规范、AGENTS.md、模板只列 Codex、Antigravity 两名开发；高风险第二复核人只能在二者间互选
- 多名开发在同一台电脑上共用一个检出，存在互相覆盖未提交改动的风险
- WO22 同时包含覆盖率、依赖漏洞、类型检查，TRAE 的第一张工单要先拆出依赖漏洞扫描

## 设计关卡
不适用。

## 任务
| 步骤 | 要求 | 验收证据 |
| --- | --- | --- |
| 1 | 新增 ADR-0006（TRAE 加入、身份、独立工作树、起步限制），裁决索引与批准记录补 22:45、23:09 两条 | 差异 |
| 2 | 规范 §1 角色表、§1.1 机器账户与高风险复核人、§4.1 收发方、§6.1 `orfate-gh` 用法（含完整路径）、§6.2 作者身份与独立工作树；CHANGELOG | 差异 |
| 3 | AGENTS.md 角色、`orfate-gh` 完整路径、独立工作树；工单模板执行人加 TRAE | 差异 |
| 4 | 台账：登记 WO26；WO22 标题去掉依赖漏洞；新增 WO27（依赖漏洞扫描基线）预留行 | 差异；脚本通过 |
| 5 | 批准记录与 §6.1 登记项目负责人 23:18 对归档 PR 的长期授权（下发后追加） | 差异 |

## 测试要求
`python tools/check_work_orders.py --work-orders docs/work-orders --releases docs/releases` 通过；`git diff --check` 无输出。

## 迁移、数据与回滚
不涉及。回滚为 revert 合并提交。

## 上线与回滚
不涉及。

## 不在本单范围
- WO27 工单正文（由项目经理在项目文件下发，TRAE 领取时入仓）
- GitHub 设置、机器账户权限

## 文档更新
即本单内容。

## 外部环境授权
无。只推送 `claude/wo26-trae-onboarding`；PR 由本机会话以 orfate-bot 代开。

## 完成标准（DoD）
- 任务 1–5 完成，脚本通过，CI 绿
- 审核通过，项目负责人批准合并

## 验收方式
项目负责人无需单独验收；审核通过即可合并。

## 回报格式
工单号、基线与最终提交、变更文件、检查命令与结果、偏离、剩余缺口、外部环境状态。

## 交接与受阻记录
无。

## 审核记录

> 由项目经理于 2026-12-18 合并后经归档 PR 写入。审核原件存放在私有仓库 `Orfate-private/work-order-originals/WO26-TRAE加入开发/`（文件名按规范 §4.1），这里只登记各轮结论和要点。PR [#16](https://github.com/CN521/Orfate/pull/16) 由 orfate-bot 开启，项目负责人于 2026-12-18 23:35（UTC+8）批准并合并，合并提交 `c9aebde`。

| 轮次 | 审核人 | 审核提交 | 结论 | 要点 |
| --- | --- | --- | --- | --- |
| r0 | Antigravity | `135cf55` | 需修改 | §6.1 分支执行人枚举漏 `trae`；附录 A 仍写“两人互为替补”。建议：WO26 的 DoD 改为任务 1–5 并补修订记录；§1.1 起步限制措辞与 ADR-0006 对齐。工单脚本与 `git diff --check` 通过 |
| r1 | Antigravity | `129a3e0` | 通过 | 只复审 r1 增量（2 个文档文件，+6/−5）；r0 两处需修改与两条建议均已落实，工单脚本与 `git diff --check` 通过 |

## 修订记录
| 修订号 | 日期 | 修订人 | 变更内容 | 原因 |
| --- | --- | --- | --- | --- |
| r0 | 2026-12-18 | Claude | 首次下发 | — |
| r1 | 2026-12-18 | Claude | 追加任务 5（归档 PR 长期授权登记）；按审核补 §6.1 分支执行人枚举加 `trae`、附录 A 替补改为三人、§1.1 起步限制措辞与 ADR-0006 一致、DoD 改为任务 1–5 | WO26-r0 审核（Antigravity）问题 1–4 |
