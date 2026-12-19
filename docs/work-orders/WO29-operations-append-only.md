# 工单 WO29｜WP0 发布 N+1：撤销不再更新 operations，启用 0034 只追加

> 来源：《增量部署指令 v1.0.1》◇1 第 2 条（WP0 收口）；卷 4 v1.1.1 ◇3.4（`operations` 列为只追加）、◇13.6；WO11 设计审核 r0、0033 阶段审核 r1 中定的“分两次发布”（发布 N = 0033 + 过渡写法，发布 N+1 = 去掉更新 + 0034）。发布 N 已于 2026-12-19 15:02（UTC+8）上测试环境（运行 50457554716，`d72d60e`）。项目负责人 2026-12-19 15:30（UTC+8）对“起草发布 N+1 工单，建议派 Codex”回复“起草吧”。项目经理 Claude 起草。执行人领取后，把本文件作为分支第一个提交放入 `docs/work-orders/WO29-operations-append-only.md`，同一提交在台账末尾新增 WO29 行（状态“进行中”，执行人 Codex，审核 Claude，优先级 P1，依赖 WO11，基线，下发日期 2026-12-19，返工 0）。交付时状态改为“待交付审核”。

执行人：Codex　审核：Claude　复核（如需）：Antigravity（迁移与权限，高风险）
产品验收人：cheng　下发：2026-12-19
基线：WO28 合并后的 `origin/main`（开工时 `git fetch` 后为准，回报写明提交号）　分支：`codex/wo29-operations-append-only`
优先级：P1　预计规模：小到中（1 天）
范围：`app/core/service.py` 撤销路径；`alembic/versions/0034_operations_append_only.py`（以草稿 `codex/wo11-0034-operations-guard` `0d71312` 为起点）；相关测试；`docs/work-orders/` 工单与台账行；`docs/ARCHITECTURE.md` 或 F3 中描述撤销写法的段落（如有）。明确不包括：快照清理、`operations` 字段改动、其他追溯表、发布操作本身
风险等级：**高**；理由：改数据库权限与触发器，迁移不可简单回退（0034 的 downgrade 主动报错）
预计修改模块、共享资源、并行冲突风险：撤销服务与迁移目录；目前没有其他工单改这两处
适用规范版本：v0.4（试运行）；技术手册 V1.1.1

## DoR（下发前检查，项目经理填写）
- [x] 依据可访问：卷 4 v1.1.1 ◇3.4、◇13.3、◇13.6（Mac `~/work/Orfate/Orfate系统建设技术交接包V1.1.1/`）；WO11 审核记录（项目文件 `work-orders/WO11-追溯系统底座/`）
- [x] 前置条件已满足：发布 N（0033 + 过渡写法）已在测试环境运行；测试环境目前没有更老的镜像（12-19 发布已整体替换为 `d72d60e`）
- [x] 设计已定：WO11 审核 r0 / r1 定了 N+1 的做法（见下文“现状”）
- [x] 不涉及生产
- [x] 执行人与审核人不是同一方；高风险，另请 Antigravity 复核

## 依据
- 卷 4 ◇3.4：所有应用账号对 `change_history`、`stock_movements`、`points_ledger`、`access_log`、`trace_events`、`operations` 只有插入权限；表上另设触发器拒绝更新与删除。
- 卷 4 ◇13.6：建设中迁移 0034 的只追加触发器按此报批。
- 项目负责人 2026-12-18 17:28 裁决：操作快照 30 天后**不删除**，30 天只是撤销期限。所以本单不需要为“清理快照”留更新权限。

## 现状

基于 main `d72d60e`：
- 撤销时 `app/core/service.py` 先追加 `operation_reversals`，再执行 `update(operations).values(status="undone", version+1, updated_at, external_impacts=…)`（约 676–689 行），并写一条 `change_history`（`operations.status active→undone`）。这是给旧镜像读状态用的过渡写法。
- 同一路径还对 `operations` 行加了 `SELECT … FOR UPDATE`（约 541–549 行，注释写明是过渡期保留）。**注意：PostgreSQL 的 `SELECT … FOR UPDATE` 需要表的 UPDATE 权限**，0034 收回权限以后这句会直接报权限错误，所以必须一起去掉，只保留现有的 advisory lock。
- 状态以 `operation_effective` 视图为准（0033 建）；`governance_routes.py` 已经读这个视图。
- 0034 草稿：建 `operations_append_only` 触发器（BEFORE UPDATE / DELETE / TRUNCATE，调用 `reject_ledger_change()`），并从 PUBLIC 和 5 个业务角色收回 UPDATE、DELETE、TRUNCATE；downgrade 主动报错。

## 设计关卡
不需要新设计；若执行中发现与上面不同的写入点或读取点，停下来回报。

## 任务
| 步骤 | 要求 | 验收证据 |
| --- | --- | --- |
| 1 | 去掉撤销路径中对 `operations` 的 UPDATE，以及与它配套的 `change_history` 写入；`external_impacts` 的补充只写进 `operation_reversals.external_impacts`（0033 已有该列）和追溯事件，不再回写原行 | 差异；说明外部影响现在从哪里读 |
| 2 | 去掉对 `operations` 的 `SELECT … FOR UPDATE`，并发保护只靠现有的 advisory lock（`operation:{id}`、`batch_no`）；保留“同一操作并发撤销只成功一次”的行为 | 并发撤销测试 |
| 3 | 全仓搜索所有读取 `operations.status`、`operations.external_impacts` 的地方（后台“最近操作”、撤销预览、治理页、导出、任务），凡需要“当前状态”的改为读 `operation_effective` 或等价视图；列出搜索命令与结果 | 搜索结果清单；差异 |
| 4 | 把草稿 0034 合入本分支（可 cherry-pick `0d71312`），核对：收回的角色覆盖所有业务角色（与 0001、0006 等迁移里授过权的角色对照）；迁移所有者 `role_migrate` 也被触发器拦住；`reject_ledger_change()` 在 0033 及之前已存在 | 迁移文件；角色对照表 |
| 5 | 测试：① 在 0034 后的库上做单条与整批撤销，状态正确、外部影响正确；② 5 个业务角色对 `operations` 执行 UPDATE、DELETE、TRUNCATE、`SELECT … FOR UPDATE` 都被拒；③ 并发撤销同一操作只成功一次；④ 撤销后“最近操作”和撤销预览显示正确；⑤ 全量 pytest 与算法用例通过 | 测试名与结果 |
| 6 | 发布说明：写一段放进回报，说明本次发布的顺序（迁移 0034 先执行，再换镜像）为什么安全——迁移执行时线上跑的是 `d72d60e`，旧镜像还在执行 UPDATE / FOR UPDATE。**请分析这段窗口期**：迁移完成到新镜像接管之间，旧镜像如果收到撤销请求会怎样（预计报错并回滚，不会写坏数据）；如果你认为需要先停写（例如发布时打开紧急停止或先发一次只去掉 UPDATE 的版本），在回报里给出建议，由项目经理报批 | 回报中的发布说明 |

## 测试要求
- `pytest` 全量通过（一次性 PostgreSQL 16 + Redis），引擎 311 条、产品构成 27 项通过
- `python3.12 tools/check_work_orders.py --work-orders docs/work-orders --releases docs/releases` 通过
- `ruff check`、`ruff format --check` 通过
- PR CI `gate` 绿

## 迁移、数据与回滚
- 0034 只加触发器与收回权限，不改数据。
- downgrade 保持主动报错。若发布后要退回，做法是“回滚镜像不回滚迁移”：新旧代码都不更新 `operations` 才安全，而旧镜像 `d72d60e` 会更新，所以**本单合并后不能再回滚到 `d72d60e` 镜像**。这一点写进发布说明。

## 上线与回滚
本单不发布。合并后，项目经理另写发布操作单（测试环境），报项目负责人批准后执行。生产环境尚未建立，不涉及。

## 不在本单范围
- 快照清理（项目负责人已裁决不清理）
- 卷 4 措辞问题（项目经理转 MA）
- WO11 其余后续项（未知账户登录失败计数、HMAC 写法统一、撤销界面）——归 WP4
- 触发发布工作流、操作 AWS

## 文档更新
如 `docs/ARCHITECTURE.md`、`acceptance/F3-acceptance.md` 或 `docs/PROJECT_STATUS.md` 里有“撤销时更新 operations 状态”的描述，同步改掉。

## 外部环境授权
无。只推送 `codex/wo29-operations-append-only`，用 `~/.local/bin/orfate-gh pr create` 开 PR。不触发 `release.yml`，不碰 AWS、Shopify、GitHub 设置。

## 执行环境提醒
- 独立工作树：`git -C ~/work/Orfate/Orfate fetch origin && git -C ~/work/Orfate/Orfate worktree add ~/work/Orfate/wt-codex-wo29 -b codex/wo29-operations-append-only origin/main`
- 该工作树设 `git config user.name "Codex"`、`git config user.email "codex@users.noreply.github.com"`
- 草稿分支 `codex/wo11-0034-operations-guard` 合入后不要删除，等本单合并后由 cheng 统一清理

## 完成标准（DoD）
- 任务 1–6 完成；测试全过；CI 全绿
- 代码里不再有对 `operations` 的 UPDATE、DELETE 或 `FOR UPDATE`
- Claude 审核通过，Antigravity 复核通过，项目负责人批准合并

## 验收方式
合并后随下一次测试环境发布验收：撤销一条操作、确认状态与外部影响正确，并用只读账号确认 `operations` 无法被更新。

## 回报格式
文件名 `WO29-回报-Codex给Claude-r0.md`。写明：工单号、基线与最终提交、PR 链接、变更文件、任务 1–6 逐项结果与证据、任务 3 的搜索命令与结果、任务 4 的角色对照表、测试命令与结果、发布说明（任务 6）、偏离之处、剩余缺口、外部环境状态（应为“未改动”）、`git config user.name/user.email` 核对结果。

## 交接与受阻记录
无。

## 审核记录
（合并后由项目经理经归档 PR 写入）

## 修订记录
| 修订号 | 日期 | 修订人 | 变更内容 | 原因 |
| --- | --- | --- | --- | --- |
| r0 | 2026-12-19 | Claude | 首次下发 | — |
| r1 | 2026-12-19 | Claude | N+1a／N+1b 拆分，补预检和专项断言 | 两份独立审核裁定 |

## r1 裁决（2026-12-19）

按 Claude 与 Antigravity 审核汇总，拆为 N+1a（PR #23，0033 兼容只追加写法）及 N+1b（PR #24，0034、权限与预检），先经批准合并、发布并验证 N+1a，再批准合并及发布 N+1b。两次发布均另行报批，现有发布脚本不改。
