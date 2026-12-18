# 工单 WO09｜复核合并 P0 出生资料修复与推荐规则验收分支

> 来源：项目文件 `work-orders/` 中的工单原件，由 WO18 于 2026-12-18 迁入；正文未改动。

**执行人**：Codex（开发）。**审核**：Claude（项目经理）。**下发**：2026-12-18。**基线**：`origin/main` = `308dcce`。
**范围**：仅本地隔离环境与 GitHub 分支合并。不操作 AWS、Shopify 开发店或生产环境。

## 背景

- 交接文档 P0：后台「完整出生资料」接口在授权并重验后仍返回 HTTP 500。原因是店铺写入用内部 `profiles.id` 绑定密文，后台读取用 `profile_no` 解密。
- Claude 已在分支 `claude/fix-admin-birth-decrypt`（提交 `a34fd3d`，基线 `69af4b6`）做了最小修复并补回归测试。按独立审核原则，由 Codex 复核、合并。
- 推荐规则 staging 证据在两条未合并的文档分支上：`docs/recommendation-staging-verification`（`30c1c94`，工单文件）与 `docs/recommendation-staging-evidence`（`6f6fdf3`，3 个提交：staging 回读、状态更新、开发店排序核验）。两者互不包含，已确认均可无冲突合并到当前 `main`。

## 任务

| 步骤 | 要求 | 验收证据 |
|---|---|---|
| 1. 复核 P0 修复 | 审阅 `a34fd3d` 的两处改动：`app/admin/customer_routes.py`（读取改用 `b.profile_id` 解密）与新增 `tests/test_admin_customer_birth.py`。确认修复不影响店铺侧 `decrypt_birth` 及其他出生资料读取；检查是否还有其他地方用业务编号解密密文（`grep -rn "crypto.decrypt\|\.decrypt(" app`）。 | 审核意见（通过／需修改及原因）。若有其他同类问题，列出文件与行号并在本分支一并修复、补测试。 |
| 2. 复跑验证 | 在一次性 PostgreSQL 16 空库 `orfate_a3_test` 与隔离 Redis 上运行：先在修复前代码上单跑新测试，确认失败原因为 `InvalidTag`；再在分支上运行 `ruff check`、`ruff format --check`、全量 `pytest`。 | 命令与结果摘要（预期全量 220 passed）。 |
| 3. 合并 P0 | 将 `claude/fix-admin-birth-decrypt` 合并到 `main`（变基或合并提交均可，不改写已有提交作者信息），推送后确认 `Orfate CI` 通过。不触发 `Orfate AWS release`。 | 合并后的 `main` 提交号与 CI 运行链接。 |
| 4. 合并推荐规则文档 | 依次合并 `docs/recommendation-staging-verification` 与 `docs/recommendation-staging-evidence`。核对合并后 `docs/PROJECT_STATUS.md` 与 `acceptance/FIRST-RELEASE-MATRIX.md` 统计一致（已通过 3、部分覆盖 46、待验证 4、待签署 9、二期 7）。 | 合并提交号；统计核对结果。 |
| 5. 回写验收 | 在 `acceptance/F3-acceptance.md` 新增「后台完整出生资料读取修复（2026-12-18）」：候选提交、环境、复跑命令、预期与实际、覆盖范围（权限三项拒绝、重验无效与重复使用拒绝、错归属与已删除 404、审计、告警、`no-store`、日志无明文）。在首期验收矩阵对应的客户与档案行补证据链接，不改其状态等级，除非行内剩余条件已全部满足。`git diff --check` 通过。 | 文档提交号与链接。 |
| 6. 同步接力分支 | 合并完成后，经用户同意再决定是否把 `feat/antigravity-continue` 快进到新的 `main`。未获同意时保持不动并在回报中说明。 | 回报中写明处理结果。 |

## 约束

- 使用可区分执行者的 Git 身份（例如 `Codex`），每次提交写清楚范围。
- 不强推、不改写他人提交、不删除远端分支；已合并分支是否删除留给用户决定。
- 日志、提交和回报中不得出现明文出生资料、密钥或访问凭据。

## 回报格式

工单号、基线与最终提交、变更文件、执行的命令与实际结果、证据位置、仍存在的缺口、外部环境状态（应为“未改动”）、下一步建议。
