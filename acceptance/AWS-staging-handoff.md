# Orfate AWS 测试环境交接

交接日期为 2026-12-04（台北时间）。唯一同步分支为 `CN521/Orfate` 的 `origin/feat/antigravity-continue`。接手先 `git fetch origin`、`git pull --ff-only`，查阅最近 5 条提交及 [F2 记录](F2-verification.md)、[F3 记录](F3-acceptance.md)。部署和推送按轮班制执行。

## 当前环境

- AWS `us-east-1` 的 `orfate-test-network`、`orfate-test-tailscale`、`orfate-test-foundation-prerequisites`、`orfate-test-foundation-v3` 和 `orfate-test-application-key` 已就绪。RDS 已迁移至 `0029`，测试自动备份保留 1 天。Redis、内外 ALB、ACM 和 Tailscale 私网通路已验证。
- `orfate-test-services` 已创建 32 个资源。交班时状态为 `UPDATE_ROLLBACK_COMPLETE`，`ActivateServices=false`。前台、后台、录入、Worker、Beat 的期望、运行和等待任务数均为 `0`。用于定位问题的一次性 Worker 诊断任务已停止，退出码为 0。基础设施仍保留并按用量计费。
- 六份 ECS 运行配置保存于 AWS Secrets Manager `orfate/test/ecs/`。Storefront 和 Worker 的 Shopify 凭据已写入和回读核验，配对的是 `Orfate Dev` 应用和开发店 `orfate-dev-bpug5ck1.myshopify.com`。相关 Shopify App Proxy、DNS 和正式环境配置尚未切换。
- 服务栈使用 `a8c967d` 构建的测试应用镜像，摘要为 `sha256:0b1f324c611d54d1230305785c9ced03fe9ccbffeac8982e8a5f99c33b1ab106`。备份镜像摘要为 `sha256:9452c24dca1f5dbcefa13e508dd658c43025b43b20b6e9b3d1db010f4ffdee70`。镜像在 `orfate-test-foundation-v3` 输出的 ECR。现阶段修复只涉及任务定义和 AWS 凭据配置，无需重新构建镜像。

## 本轮发现和已完成的修复

1. 用户批准后执行了 `activate-staging-5-tasks`。首次启动时三个 ALB 目标一度均健康。Windows 经 Tailscale 证实后台根路径返回有前端资产引用的 HTML（200），录入 `/healthz` 返回 `{"status":"ok"}`。公网根路径返回 404，未签名的 `/proxy/v1/ping` 返回 403。
2. 后台 `/admin/v1/auth/session` 返回 500。用当前应用镜像复现出 Psycopg 无法解析 `postgresql+psycopg://`。AWS 已将测试后台的 `ORFATE_ADMIN_DATABASE_URL` 前缀改为 `postgresql://`，保留其余字段、密码和 `verify-full` 参数，并核对了 Secrets Manager 回读。已请求替换后台任务，随后整栈回滚。修正后的会话接口待下次启动复测。Alembic 的 `ORFATE_DATABASE_URL` 仍使用 `postgresql+psycopg://`。
3. Worker 因 ECS 健康检查不通过被替换，CloudFormation 更新无法稳定完成。一次性同配置诊断显示 0.5 vCPU 下加载 Celery 应用用了约 7.45 秒，Redis TLS 认证与 Celery ping 均通过。原 ECS 容器健康检查总超时仅 4 秒，甚至不足以完成导入。仓库的 `infra/aws/services.json` 已把 Worker 检查总超时改为 20 秒，保留现有指定 Worker 的 Celery ping。已通过四个美国区域的 `cfn-lint`、Ruff 检查和格式检查、6 项 AWS 发布专项测试。
4. 已取消卡住的更新并确认整栈回滚完成。修复模板已传入本次 CloudShell 的 `/tmp/orfate-worker-health.aPVhPzRq`，压缩成紧凑 JSON 后的 SHA-256 为 `5e2621b2bbcb46edc8788c03ac42f0b816b989d5cba1e7eccdec0b0fcda6751c`。CloudShell 会话如果已结束，直接从同步后的仓库重新取模板。**修复版尚未提交 CloudFormation 变更集或部署。**

## 接手后的顺序

1. 确认 AWS 仍为 `UPDATE_ROLLBACK_COMPLETE` 且五个服务均为零任务。用修复后的 `infra/aws/services.json` 生成新的 `UPDATE` 变更集，传入 `ActivateServices=true`，沿用其他参数和当前应用镜像摘要。预期五个服务恢复一个任务，Worker 任务定义创建新修订。审阅变更集后执行与用户已确认的测试启动范围一致的更新。
2. 等待 `UPDATE_COMPLETE`。确认五个 ECS 服务各 1 个运行任务、0 等待，Worker 与 Beat 的容器健康状态正常，三个 ALB 目标组均健康。已批准的五任务 Fargate 计算费用估算为约 USD 0.123/小时，日志、流量与抵扣另计。
3. 经 Tailscale 以测试主机名直连私网 ALB，验证后台首页 200，未登录的 `/admin/v1/auth/session` 应返回 401，录入 `/healthz` 应返回 200。公网直连 ALB 验证未签名代理请求返回 403，根路径仍返回 404。以上可使用 `curl --connect-to` 保持正确的 TLS 主机名。随后安排测试后台管理员和 MFA，以及正常测试域名解析，让产品经理用浏览器访问。Shopify App Proxy 切换及 Webhook 实际联调另行验证。
4. 完成后补写 F2/F3，按交接规则推送同一分支。当前没有并行修改。
