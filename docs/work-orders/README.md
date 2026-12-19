# 工单台账

本台账按 [开发流程规范](../DEVELOPMENT_PROCESS.md) 第十一节维护，状态由项目经理当日更新；已关闭行不删除，只追加结果字段。模板见 [`docs/templates/`](../templates/)。

主状态：草拟、已下发、进行中、待设计审核、待交付审核、待合并、已合并、待发布、待验收、已关闭、返工中、已取消；“受阻”为叠加标记。“标记”列取 `历史补登`、`规范前下发`、`预留`、`外部文档` 或留空，自动校验规则见规范附录 B。

历史补登说明：WO01–WO07 早于本规范，字段按仓库提交与验收记录回填，缺项记“—”。**执行人**按交付报告与工单原件中的署名填写（证据见下表）；**Git 作者**是提交记录中的作者身份，这几张工单的提交作者均为项目负责人本机 Git 身份，与执行人不是同一概念，不据此推断执行方。状态按当时的交付记录判定，未补做本规范要求的审核记录。

| 编号 | 标题 | 标记 | 工单位置 | 执行人 | 审核 | 优先级 | 状态 | 受阻标记 | 依赖 | 基线 | 最终提交 | PR | 审核结论 | 验收 | 下发日期 | 合并日期 | 发布单 | 关闭日期 | 返工次数 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| WO01 | 首期验收矩阵与现状核对 | 历史补登 | [FIRST-RELEASE-MATRIX.md](../../acceptance/FIRST-RELEASE-MATRIX.md) | Antigravity | — | — | 已关闭 | — | — | — | ee19afa | — | — | [12-07 复核](../../acceptance/PM-REVIEW-2026-12-07.md)：文档交付可接收 | — | 2026-12-06 | — | — | — |
| WO02 | 手册差异裁决与 F2 签署启动包 | 历史补登 | [F2-DECISION-AND-SIGNOFF-PACK.md](../../acceptance/F2-DECISION-AND-SIGNOFF-PACK.md) | Antigravity | — | — | 待验收 | 受阻：S-01–S-09 待签署 | WO01 | — | c128379 | — | — | 7 项裁决已批准方案 A；商业与法务待签 | — | 2026-12-06 | — | — | — |
| WO03 | 后台客户/销售/参数、自助删户与迁移 0031 | 历史补登 | [DELIVERY-REPORT-2026-12-07.md](../../acceptance/DELIVERY-REPORT-2026-12-07.md) | Antigravity | — | — | 已关闭 | — | WO02 | — | 804e315 | — | — | staging 8/8 线上实测通过 | — | 2026-12-06 | — | — | — |
| WO04 | staging 发布、三口径清零、3 超管与紧急停机 | 历史补登 | [DELIVERY-REPORT-2026-12-07.md](../../acceptance/DELIVERY-REPORT-2026-12-07.md) | Antigravity | — | — | 已关闭 | — | WO03 | — | 23eeafb | — | — | 21 项权限回读、B2 5/5 恢复 | — | 2026-12-07 | — | 2026-12-07 | — |
| WO05 | T1 同事接入与真实素材录入 | 历史补登 | [DELIVERY-REPORT-2026-12-07.md](../../acceptance/DELIVERY-REPORT-2026-12-07.md) | Antigravity | — | — | 待验收 | 受阻：T1.3 待真实素材 | — | — | 8df7a67 | — | — | T1.1/T1.2 通过，T1.3 暂缓 | — | 2026-12-07 | — | — | — |
| WO06 | Klaviyo 真实对接与 Shopify Inbox | 历史补登 | [DELIVERY-REPORT-2026-12-07.md](../../acceptance/DELIVERY-REPORT-2026-12-07.md) | Antigravity | — | — | 已关闭 | — | — | — | 9ad3c37 | — | — | E-2、E-3 闭环，E-1 staging 缩容 | — | 2026-12-07 | — | 2026-12-07 | — |
| WO07 | v4.7 视觉基准、无障碍、真机与 AVX-512 | 历史补登 | [WO07-CLOSEOUT-WORK-ORDER.md](../../acceptance/WO07-CLOSEOUT-WORK-ORDER.md) | Antigravity | — | — | 待验收 | 受阻：264 张截图待设计签收；真机验证暂缓 | — | 9ad3c37 | 4d12bde | — | — | [WO07 报告](../../acceptance/WO07-VISUAL-ACCESSIBILITY-REPORT.md) | — | 2026-12-07 | — | — | — |
| WO08 | 正式生产建栈、GitHub 治理与 F5 上线值守 | 预留 | — | — | — | — | 草拟 | 受阻：须 S-01–S-09 与前置工单关闭 | WO02、WO05、WO07 | — | — | — | — | — | — | — | — | — | — |
| WO09 | 复核合并 P0 出生资料修复与推荐规则验收分支 | 规范前下发 | [WO09](WO09-P0-and-recommendation-merge.md) | Codex | Claude | P0 | 待验收 | — | — | 308dcce | 9ddfb59 | — | 通过（[审核记录](WO09-P0-and-recommendation-merge.md#审核记录)） | 卷 5 §4.11 待浏览器与目标环境验证 | 2026-12-18 | 2026-12-18 | — | — | 0 |
| WO10 | 管理工具升级规格与现有代码差距表 | 外部文档 | [WO10 副本](../upgrade/WO10-gap-table.md) | Claude | — | P1 | 已关闭 | — | — | 308dcce | — | — | — | 项目负责人已据此批准 ADR-0002 排期 | 2026-12-18 | — | — | 2026-12-18 | 0 |
| WO11 | 追溯系统底座 | 规范前下发 | [WO11](WO11-trace-system-foundation.md) | Codex | Claude + Antigravity | P1 | 已合并 | — | — | b89dc5f | e73a945 | [#14](https://github.com/CN521/Orfate/pull/14) | 通过（r3，审核提交 5b9d429；Claude、Antigravity） | 待发布：随下一次发布 N 上线（0033），0034 另行报批 | 2026-12-18 | 2026-12-18 | — | — | 1 |
| WO12 | 可调参数登记与变更单 | 预留 | — | — | — | — | 草拟 | — | WO11 | — | — | — | — | — | — | — | — | — | — |
| WO13 | Shopify 商品编辑锁与自动恢复 | 预留 | — | — | — | — | 草拟 | — | WO11 | — | — | — | — | — | — | — | — | — | — |
| WO14 | 字段级权限节点与标签 | 预留 | — | — | — | — | 草拟 | — | WO11 | — | — | — | — | — | — | — | — | — | — |
| WO15 | 转授、逐级审批与超时上交 | 预留 | — | — | — | — | 草拟 | — | WO14 | — | — | — | — | — | — | — | — | — | — |
| WO16 | 管理工具前端外壳与组件库 | 预留 | — | — | — | — | 草拟 | 受阻：待预览阶段 ② 与 Shop v5.0.0 | — | — | — | — | — | — | — | — | — | — | — |
| WO17 | 厚土商品完整页 | 预留 | — | — | — | — | 草拟 | — | WO14、WO16 | — | — | — | — | — | — | — | — | — | — |
| WO18 | 开发流程规范与模板入仓 | | [WO18](WO18-process-docs-into-repo.md) | Claude | Codex | P1 | 已合并 | — | — | 9ddfb59 | 642da0f | — | 通过（r2，审核提交 7db14ee；r0、r1 需修改） | 无需发布；待项目负责人验收 | 2026-12-18 | 2026-12-18 | — | — | 2 |
| WO19 | 工具链版本与测试隔离、PR 模板、后台前端 CI、汇总门禁 |  | [WO19](WO19-toolchain-test-isolation-ci-gate.md) | Codex | Claude | P1 | 已合并 | — | WO18 | 5004983 | 8892b9c | [#1](https://github.com/CN521/Orfate/pull/1) | 通过（r0，审核提交 01da29d） | 无需发布；遗留项转 WO20、WO21、WO23 | 2026-12-18 | 2026-12-18 | — | — | 0 |
| WO20 | 工单校验脚本与 CI |  | [WO20](WO20-work-order-check-script.md) | Antigravity | Claude | P1 | 已合并 | — | WO19 | f821995 | 839acd8 | [#5](https://github.com/CN521/Orfate/pull/5) | 通过（r0，审核提交 23c8c27） | 无需发布；遗留项转 WO21、WO24 | 2026-12-18 | 2026-12-18 | — | — | 0 |
| WO21 | GitHub 门禁配置（项目负责人执行） | 预留 | — | — | — | — | 草拟 | — | WO19 | — | — | — | — | — | — | — | — | — | — |
| WO22 | 质量基线：覆盖率、类型检查（依赖漏洞扫描拆至 WO27） | 预留 | — | — | — | — | 草拟 | — | 试运行完成 | — | — | — | — | — | — | — | — | — | — |
| WO23 | 店铺购物袋慢响应焦点用例间歇失败 |  | [WO23](WO23-storefront-bag-focus-flake.md) | Antigravity | Claude | P2 | 已合并 | — | — | b89dc5f | c75624d | [#13](https://github.com/CN521/Orfate/pull/13) | 通过（r1，审核提交 861a021） | 随下一次主题发布上线 | 2026-12-18 | 2026-12-18 | — | — | 1 |
| WO24 | 规范 v0.4 小修订（附录 B 与下发顺序） |  | [WO24](WO24-spec-v04-minor-fixes.md) | Claude | Codex | P2 | 已合并 | — | WO20 | b89dc5f | 905904a | [#8](https://github.com/CN521/Orfate/pull/8) | 通过（r1，审核提交 b59ce8f） | 无需发布 | 2026-12-18 | 2026-12-18 | — | — | 1 |
| WO25 | 交接文件命名规则与现行合并流程入规范 |  | [WO25](WO25-naming-and-pr-flow.md) | Claude | Codex | P2 | 已合并 | — | WO21、WO24 | 893bbdd | 90010bc | [#11](https://github.com/CN521/Orfate/pull/11) | 通过（r1，审核提交 60f85ca） | 无需发布 | 2026-12-18 | 2026-12-18 | — | — | 1 |
| WO26 | TRAE 加入开发：规范、AGENTS.md、ADR-0006 |  | [WO26](WO26-trae-onboarding.md) | Claude | Antigravity | P2 | 已合并 | — | — | 01af853 | c9aebde | [#16](https://github.com/CN521/Orfate/pull/16) | 通过（r1，审核提交 129a3e0） | 无需发布 | 2026-12-18 | 2026-12-18 | — | — | 1 |
| WO27 | 依赖漏洞扫描基线（只出报告，不拦合并） |  | [WO27](WO27-dependency-audit-baseline.md) | TRAE | Claude | P2 | 已合并 | — | WO26 | c9aebde | 07e95ab | [#19](https://github.com/CN521/Orfate/pull/19) | 通过（r0，审核提交 a2f25cb） | 无需发布 | 2026-12-18 | 2026-12-19 | — | — | 0 |
| WO28 | vite 升级到 7.3.8（修复 WO27 基线中的 critical 告警） |  | [WO28](WO28-vite-upgrade.md) | TRAE | Claude | P2 | 已合并 | — | WO27 | d72d60e | b59e606 | [#21](https://github.com/CN521/Orfate/pull/21) | 通过（r0，审核提交 8b679b0） | 无需发布 | 2026-12-19 | 2026-12-19 | — | — | 0 |
| WO29 | WP0 发布 N+1：撤销不再更新 operations，启用 0034 只追加 |  | [WO29](WO29-operations-append-only.md) | Codex | Claude + Antigravity | P1 | 待交付审核 | — | WO11 | b59e606 | — | [#23](https://github.com/CN521/Orfate/pull/23)、[#24](https://github.com/CN521/Orfate/pull/24) | — | — | 2026-12-19 | — | — | — | 1 |

## 历史工单执行人证据

| 工单 | 执行人 | 证据 | Git 作者 |
| --- | --- | --- | --- |
| WO01 | Antigravity | [首期验收矩阵](../../acceptance/FIRST-RELEASE-MATRIX.md) 抬头“执行人：Antigravity” | 项目负责人本机身份（ee19afa） |
| WO02 | Antigravity | [F2 签署包](../../acceptance/F2-DECISION-AND-SIGNOFF-PACK.md) 抬头“起草人：Antigravity” | 项目负责人本机身份（c128379） |
| WO03–WO06 | Antigravity | [12-07 交付报告](../../acceptance/DELIVERY-REPORT-2026-12-07.md) 抬头“执行人：Antigravity”，报告第四节覆盖工单 01–08 | 项目负责人本机身份（804e315、23eeafb、8df7a67、4c2f038、9ad3c37） |
| WO07 | Antigravity | [WO07 尾项工单](../../acceptance/WO07-CLOSEOUT-WORK-ORDER.md) 等 WO07 工单原件“执行人：Antigravity” | 项目负责人本机身份（4d12bde 等） |

## 未编号的历史工单

规范生效前另有两张未编号工单，原地保留，不补号：

| 工单 | 发布提交 | 状态 | 证据 |
| --- | --- | --- | --- |
| [首期推荐规则验收](../../acceptance/FIRST-RELEASE-RECOMMENDATION-WORK-ORDER.md) | f7a5832 | 本地验收已关闭（69af4b6，11/11 通过） | [F3 本地验收](../../acceptance/F3-acceptance.md#本地首期推荐规则验收2026-12-07) |
| [首期推荐规则 staging 核验准备](../../acceptance/RECOMMENDATION-STAGING-WORK-ORDER.md) | 30c1c94 | staging 核验 A/B/C 已于 2026-12-07 通过，证据于 WO09 合并（dc92b88）；卷 5 §4.12 仍为部分覆盖，正式店目录与个性化排序待验收 | [F3 staging 核验](../../acceptance/F3-acceptance.md#首期推荐规则-staging-核验2026-12-07) |

## 工单文件位置

WO09 起的工单放在本目录（`WO<号>-<英文短名>.md`）。WO01–WO07 的工单原件与验收报告保留在 [`acceptance/`](../../acceptance/)，不迁移。WO10 以差距表文档交付，副本见 [`docs/upgrade/WO10-gap-table.md`](../upgrade/WO10-gap-table.md)。工单来源见各文件顶部的“来源”行。
