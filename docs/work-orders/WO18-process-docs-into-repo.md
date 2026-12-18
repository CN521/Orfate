# 工单 WO18｜开发流程规范与模板入仓

> 来源：项目经理 Claude 于 2026-12-18 15:11（UTC+8）在项目文件 `work-orders/WO18-process-docs-into-repo.md` 起草，项目负责人于 15:14（UTC+8）批准 v0.4 后开工。由 WO18 迁入；r1 修订见末尾修订记录。

执行人：Claude（项目经理，仅文档）　审核：Codex　复核（如需）：不适用
产品验收人：cheng　下发：2026-12-18
基线：main = 9ddfb59　分支：claude/wo18-process-docs
优先级：P1　预计规模：中（1 天）
范围：仅公开仓库 `CN521/Orfate` 的文档文件；明确不包括：业务代码、测试代码、CI 工作流、GitHub 仓库设置、私有仓库内容
风险等级：轻量；理由：只新增和修改 Markdown，不影响运行时与 CI
预计修改模块、共享资源、并行冲突风险：`docs/`、`AGENTS.md`；与 WO11（Codex，后端）无文件交集
适用规范版本：v0.4（项目负责人批准后生效的版本）
依赖：项目负责人批准 v0.4 正文　关联裁决：本单产出 ADR-0001～0005　关联发布单：无
截止或里程碑：无
修订：r2

## DoR（下发前检查，项目经理填写）
- [x] 基线提交已核对（9ddfb59，CI 绿色）
- [x] 依据文档可访问：v0.4 正文、落地审核报告、WO09/WO11 工单文件
- [x] 依赖：项目负责人批准 v0.4 正文——2026-12-18 15:14（UTC+8）项目对话回复“ok”，见 [批准记录](../decisions/README.md#批准记录)
- [x] 环境、授权：不涉及外部环境
- [x] 验收标准可验证
- [x] 不需要设计关卡（无表结构、权限、接口变化）
- [x] 执行人（Claude）与审核人（Codex）不是同一方；Codex 不可用时由 Antigravity 审核

## 依据
- Orfate 开发流程规范 v0.4（项目文件 `process/Orfate-开发流程规范-v0.4.md`）
- 落地审核报告：https://claude.ai/artifact/F1uRroAkecQanxaSYaN8tW（第四节文档与模板清单）
- 项目负责人 2026-12-18 的裁决：角色分工；先上线、升级底层并行；仓库公开；审批身份方案 A；私有仓库存放手册、授权和事故记录

## 现状
- 仓库没有 `docs/DEVELOPMENT_PROCESS.md`、`docs/templates/`、`docs/work-orders/`、`docs/decisions/`、`docs/authorizations/`、`docs/incidents/`、`docs/releases/`
- 历史工单在 `acceptance/*WORK-ORDER.md` 与 `acceptance/WO07-*`；WO09、WO11 只在项目文件夹 `work-orders/`
- `AGENTS.md` 在 308dcce 写入了角色与分支约定，流程内容与规范有重复

## 设计关卡
不适用：只有文档。

## 任务
| 步骤 | 要求 | 验收证据 |
| --- | --- | --- |
| 1 | 新增 `docs/DEVELOPMENT_PROCESS.md`，内容为批准后的 v0.4 正文，状态改为“已批准，试运行中”，填写批准日期 | 文件与批准版本逐字一致（diff 仅状态行） |
| 2 | 新增 `docs/templates/` 下 8 个模板：WO、DELIVERY、REVIEW-RECORD、DECISION-CARD、ADR、RELEASE-ORDER、AUTHORIZATION、LEDGER-README，标题与字段取自规范第 4.2、5、7.3、8.2、9.1 节 | 每个模板的段落标题与规范一致 |
| 3 | 新增台账 `docs/work-orders/README.md`，补登 WO01–WO18 全部编号（含已关闭、预留的 WO08、WO12–WO17、外部文档形式的 WO10），历史工单写原文件位置 | 编号连续无缺号；每行有状态 |
| 4 | 把 WO09、WO11、WO18 工单迁入 `docs/work-orders/`，正文逐字保留，补“来源”行；历史 `acceptance/*WORK-ORDER.md` 原地保留不移动 | 三个文件存在；acceptance 目录无删除 |
| 5 | 新增 `docs/decisions/` 首批 ADR：0001 角色分工；0002 先上线、升级底层并行；0003 管理工具为商品唯一修改途径（升级规格 ◇2.6）；0004 主仓库公开与私有仓库分工；0005 审批身份方案 A | 每份 ADR 写明批准人、日期、原话出处 |
| 6 | 新增脱敏索引 `docs/authorizations/README.md`、`docs/incidents/README.md`、`docs/releases/README.md`，只含说明与空表头，正文指向私有仓库 | 文件中无账号、域名、资源名 |
| 7 | 新增 `docs/upgrade/WO10-gap-table.md`，为 WO10 差距表的脱敏副本 | 无账号、密钥、个人信息 |
| 8 | 精简 `AGENTS.md`：保留仓库约束（`vendor/` 封存、合成数据、禁止操作生产与已发布主题、手动发布），流程部分改为引用 `docs/DEVELOPMENT_PROCESS.md` | AGENTS.md 中无与规范冲突的条款 |
| 9 | 跑 CI 涉及文档的检查（gitleaks） | CI 链接，绿色 |

## 测试要求
不涉及代码。提交前本地运行 `git diff --check`，并确认 gitleaks 在 CI 中通过。

## 迁移、数据与回滚
不涉及。回滚方式为 revert 本单合并提交。

## 上线与回滚
不涉及运行时，合并后不需要发布单。

## 不在本单范围
- `tools/check_work_orders.py` 与任何 CI 改动（WO20）
- `.python-version`、`.nvmrc`、测试库名、PR 模板、后台前端 CI（WO19）
- 分支保护、机器账户、合并方式、secret scanning（WO21，外部操作，由项目负责人执行）
- 私有仓库 `Orfate-private` 的创建与内容
- 修改历史验收记录中已有的 P0/P1 措辞

## 文档更新
即本单全部内容；`docs/PROJECT_STATUS.md` 增一行说明流程规范已入仓。

## 外部环境授权
无。只推送 `claude/wo18-process-docs` 分支；合并方式按当时生效的规则执行（WO21 完成前为审核通过后由审核人合并）。

## 完成标准（DoD）
- 任务 1–9 全部完成，证据齐全
- Codex 审核结论为“通过”
- 合并后 main CI 绿色
- 台账中 WO18 状态更新为“已合并”

## 验收方式
项目经理核对台账与文件结构；项目负责人确认 ADR 原话与裁决一致。

## 回报格式
按规范第五节交付回报模板。

## 交接与受阻记录
（空）

## 审核记录

### r0
审核人：Codex　审核提交：198118c　基线：9ddfb59　结论：需修改
已通过的独立检查：八份模板齐全；WO 与 DELIVERY 模板正文与规范一致；WO09 迁入正文与原件一致；Gitleaks 扫描零泄露；无业务代码及 CI 工作流变更。
返工要求 10 项，见修订记录 r1。

### r1
审核人：Codex　审核提交：155309f　基线：9ddfb59　结论：需修改
已通过：标准模板、台账结构、推荐规则验收状态、ADR-0003 修订；Gitleaks 零泄露。
返工要求 5 项，见修订记录 r2。

### r2

> 按 §6.1 过渡期规则第 6 条，由项目经理于 2026-12-18 合并后归档；原始结论由项目负责人在项目对话中转达（2026-12-18 15:44，UTC+8）。

审核人：Codex　执行人：Claude　审核范围：9ddfb59..7db14ee（累积 diff）　审核提交：7db14ee
结论：通过（最终独立复审）
项目负责人批准合并：是（同一转达消息）
合并：Codex 以 `git merge --no-ff` 生成合并提交 `642da0f`（父提交 9ddfb59、7db14ee），合并树与 7db14ee 一致
main CI：`Orfate CI` Run `50249788462` 在 642da0f 上 checks、image 两项通过
Gitleaks：0 泄露
遗留项：私有仓库创建与批准原件归档、WO19–WO22 按台账计划推进；`docs/PROJECT_STATUS.md` 中“WO18 当前为 r2 返工”一句由下一张文档相关工单更正

## 修订记录
| 修订号 | 日期 | 修订人 | 变更内容 | 原因 |
| --- | --- | --- | --- | --- |
| r0 | 2026-12-18 | Claude | 首次下发 | — |
| r1 | 2026-12-18 | Claude | 按 Codex r0 审核的 10 项要求返工：批准证据、过渡期规则、公开/私有存放表、ADR-0003 永久解除、历史台账更正、推荐规则 staging 状态、WO09 审核记录、校验规则、来源证据、版本状态与行尾换行例外 | Codex 审核 198118c 结论“需修改” |
| r2 | 2026-12-18 | Claude | 按 Codex r1 复审的 5 项要求返工：过渡期审核记录移到分支外并在合并后归档；§9.1 发布单脱敏；“规范前下发”兼容校验；WO01–WO07 执行人按交付证据恢复并区分 Git 作者；清理文末候选版声明；批准原件标注未归档 | Codex 审核 155309f 结论“需修改” |
