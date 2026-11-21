# Orfate System

本仓库按技术手册卷 4 §1.2 拆分应用目录。阶段 A2 的五类进程使用同一个镜像，通过启动命令区分。

## 本地验证

```powershell
python -m pip install -r requirements.txt pytest==9.2.0 httpx==0.28.1 ruff==0.17.6
python -m ruff check app tests tools alembic
python -m ruff format --check app tests tools alembic
python -m pytest -q
python tools/check_vendor.py
docker build -t orfate:local .
docker run --rm -p 127.0.0.1:8000:8000 orfate:local
```

访问 `http://127.0.0.1:8000/healthz`，预期返回 `{"status":"ok"}`。

## 进程与配置

| 进程 | 启动命令 | 部署入口 |
|---|---|---|
| 店铺 API | `python -m uvicorn app.storefront:app --host 0.0.0.0 --port 8000` | 由部署层按手册限制 |
| 管理 API | `python -m uvicorn app.admin:app --host 0.0.0.0 --port 8000` | 专用网络 |
| 录入 API | `python -m uvicorn app.intake:app --host 0.0.0.0 --port 8000` | 专用网络 |
| Worker | `python -m celery -A app.tasks worker --loglevel=INFO` | 无入站端口 |
| Beat | `python -m celery -A app.tasks beat --loglevel=INFO --schedule=/tmp/orfate-beat` | 无入站端口，部署时固定一个实例 |

三类 API 的 `/healthz` 仅报告进程是否响应。用 Docker 启动 worker、beat 时使用 `--no-healthcheck` 覆盖镜像的 HTTP 检查，并在部署层检查进程状态。

Worker 和 beat 从环境变量读取 `ORFATE_CELERY_BROKER_URL`。本地地址示例见 `.env.example`。AWS 部署时由运行环境通过服务身份从受管密钥服务注入所需连接配置，镜像中不存放凭证。

## 数据库迁移

按卷 4 §3.2–3.4，初始迁移创建 78 张表，覆盖两期功能。首次准备新库时，由有建角色权限的数据库负责人在目标库执行 `psql -v ON_ERROR_STOP=1 -f tools/bootstrap_db_roles.sql`。六个角色的认证由部署环境配置。随后以 `role_migrate` 通过 `ORFATE_DATABASE_URL` 设置连接，执行 `python -m alembic upgrade head`。迁移包含角色授权，后续新增表由各自迁移明确授权。

只追加表的触发器拒绝更新、删除与清空。色号测量值冻结，软删除或恢复须带版本更新。店铺账号对 `settings` 整表无读取权限，通过 `promo_rules.public_settings` 读取公开配置。订单收件地址、增值服务填表及可能含个人数据的 Shopify 镜像以密文保存。审计快照等 JSON 字段由后续服务层按手册写入和脱敏。

CI 使用临时 PostgreSQL 16 实例执行迁移和权限测试。要运行同一组本地集成测试，给 `ORFATE_TEST_POSTGRES_PORT` 设置本机一次性 PostgreSQL 实例的端口，并预建空库 `orfate_a3_test`。测试用本地 `postgres` 用户初始化角色，并以独立角色实际连接校验权限。

## GitHub 与 AWS

云平台为 AWS，部署国家为美国。GitHub 私有远端建立后，启用主分支审阅，将 CI 设为必需检查，并指定具有仓库写权限的 `vendor/` CODEOWNERS 审批人。

现有 CI 覆盖代码检查、单元测试、参考代码校验、凭证扫描、镜像构建和容器健康检查。AWS 部署接入后，按卷 6 §2.1 串联测试部署、人工批准、生产前系统快照、生产部署和冒烟检查。
