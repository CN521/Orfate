# Orfate 开发指引

## 开始工作

- Orfate 是天然石手串店铺及其管理、录入和履约系统。先读 [项目状态](docs/PROJECT_STATUS.md) 与 [架构](docs/ARCHITECTURE.md)，再按任务查阅相关源码和验收记录。AWS 接力见 [测试环境交接](acceptance/AWS-staging-handoff.md)。[README](README.md) 包含模块操作说明，遇到云端状态的旧描述以更新的 F2/F3 证据为准。
- **流程以 [开发流程规范](docs/DEVELOPMENT_PROCESS.md) 为准**：角色分工、工单、分支与提交、交付回报、审核、合并、外部环境授权、发布、事故和台账都按该规范执行；本文件只保留仓库约束，两者冲突时以规范为准。工单与状态见 [工单台账](docs/work-orders/README.md)，已批准的决定见 [裁决记录](docs/decisions/README.md)。
- **角色**（[ADR-0001](docs/decisions/ADR-0001-team-roles.md)）：Claude 为项目经理与独立审核，Codex、Antigravity 与 TRAE（[ADR-0006](docs/decisions/ADR-0006-trae-joins-as-developer.md)）为开发，项目负责人负责裁决、授权、产品验收与 GitHub 审批。
- 仓库 `CN521/Orfate` 为公开仓库（[ADR-0004](docs/decisions/ADR-0004-public-repo-and-private-records.md)），手册、升级规格、授权与事故记录正文在私有仓库 `CN521/Orfate-private`。默认分支 `origin/main`，原接力分支 `origin/feat/antigravity-continue` 与之同步。每张工单一个分支 `<executor>/wo<号>-<短名>`，合并方式为合并提交（[ADR-0005](docs/decisions/ADR-0005-approval-identity-and-merge.md)）。`main` 受保护，不能直接推送；PR 由机器账户开：在项目负责人本机用 `orfate-gh pr create`（不在 PATH 时用 `~/.local/bin/orfate-gh`，须在本仓库检出内运行），不要用 `gh`（见规范 §6.1）。多名开发共用同一台电脑时，每张工单用独立 Git 工作树和独立虚拟环境，不在共用检出里改文件、装依赖或切分支（规范 §6.2）。互相传递的工单、回报、审核文件按规范 §4.1 命名，如 `WO25-回报-Codex给Claude-r0.md`。
- 开始先运行 `git status --short --branch`、`git fetch origin`，核对工单写明的基线，再看 `git log -n 5 --stat` 与 [F3](acceptance/F3-acceptance.md) 最新记录。若有本地修改、分叉或远端变更，先核对并保留已有工作；不强制重置、不覆盖他人文件、不强推。

## 技术栈与目录

| 路径 | 用途 |
|---|---|
| `app/` | Python 3.12，FastAPI/Uvicorn 三个 HTTP 入口，SQLAlchemy 2 与 Psycopg 3 访问 PostgreSQL 16，Celery/Redis 执行后台任务。 |
| `frontend/storefront/` | Shopify Liquid、JSON 模板与 locale，TypeScript/Vite 构建，Node.js 24。这里是顾客主题的实际工程。 |
| `frontend/admin/` | React 18、Ant Design 5、TypeScript/Vite。构建产物随应用镜像由管理 API 提供。 |
| `intake/` | 在本机运行的录入工具及页面，通过专用网络调用 `app/intake/` 的录入 API。 |
| `alembic/`、`tests/` | 数据库迁移与 Python 测试。角色初始化脚本在 `tools/`。 |
| `vendor/` | 封存参考算法和参数，由 `app/algorithms/` 适配。 |
| `infra/aws/`、`.github/workflows/` | CloudFormation、应用及备份镜像发布流程、GitHub Actions。 |
| `acceptance/` | F2 外部核实、F3 测试验收、F4 回退、F5 上线门槛和 AWS 交接。 |

## 开发与验收约定

- 开发优先在本地或隔离环境验证。使用现有模块、命名和接口。写操作保留事务边界、幂等键、版本检查与审计。仅当业务要求变化时改动现有调用行为。
- `vendor/` 保持封存。参考算法升级需要明确授权、更新校验证据和回归。日志、Git、主题包和聊天中避免记录凭据、访客码、付款链接或个人数据。使用 `.env.example` 查配置名称与占位值，AWS 用 Secrets Manager 与 KMS。
- 代码改动后先做类型或静态检查，再测影响范围。模块完成后再做相关回归。登录、表单、导航、保存等重复场景优先用已有 Playwright 或测试脚本。批量执行，回传简洁结果。需要判断布局、响应式、遮挡或动画时使用截图。失败后先读日志定位原因，再决定重试。保留关键业务端到端证据。
- 完整后端集成测试需要一次性 PostgreSQL 16 空库及隔离 Redis，使用 `ORFATE_TEST_POSTGRES_PORT`、`ORFATE_TEST_REDIS_PORT` 指向本机隔离实例。`ORFATE_TEST_DATABASE` 未设置时默认为 `orfate_a3_test`，并行工单建议预建 `orfate_a3_test_<wo>_<executor>`（只允许字母、数字、下划线），如 `orfate_a3_test_wo19_codex`。数据库测试夹具会初始化和迁移该库。未配置依赖时报告跳过项；在禁止迁移的任务里只运行不触库的检查。
- 涉及云资源、Shopify 应用/主题、权限、实际数据、迁移或部署时，以用户本轮明确授权的范围为准。测试店用测试身份、合成资料和测试网关。历史验收和本地通过不能作为生产发布授权。

## 常用本地命令

在仓库根执行。Windows 如使用现有虚拟环境，可把 `python` 换成 `.\.venv\Scripts\python.exe`。依赖版本见 `requirements.txt`、各前端锁文件与 CI 工作流。

```powershell
python -m ruff check app tests tools alembic infra
python -m ruff format --check app tests tools alembic infra
python -m pytest -q tests/test_aws_release.py
python -m pytest -q
python tools/check_vendor.py
python tools/check_work_orders.py --work-orders docs/work-orders --releases docs/releases
python -m tools.verify_reference
cfn-lint --regions us-east-1 us-east-2 us-west-1 us-west-2 --template infra/aws/services.json infra/aws/operations.json
```

```powershell
npm run build --prefix frontend/storefront
npm run check --prefix frontend/storefront
npm test --prefix frontend/storefront
npm run test:browser --prefix frontend/storefront -- --reporter=dot
npm run preview:local --prefix frontend/storefront
npm run build --prefix frontend/admin
npm run dev --prefix frontend/admin
```

店铺预览默认 `127.0.0.1:4178`。配置好本地身份和依赖后，可运行 `python -m uvicorn app.admin:app --host 127.0.0.1 --port 8000` 或 `python -m intake.local`（默认 `127.0.0.1:8765`）。只检查入口响应时用 `/healthz`；它只反映进程状态。需要初始化或发布时，按 [AWS 运维说明](infra/aws/README.md) 核对目标和授权。
