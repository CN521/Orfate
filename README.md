# Orfate System

本仓库按技术手册卷 4 §1.2 拆分应用目录。阶段 A2 的五类进程使用同一个镜像，通过启动命令区分。

## 本地验证

```powershell
python -m pip install -r requirements.txt pytest==9.2.0 httpx==0.28.1 ruff==0.17.6
python -m ruff check app tests tools
python -m ruff format --check app tests tools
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

## GitHub 与 AWS

云平台为 AWS，部署国家为美国。GitHub 私有远端建立后，启用主分支审阅，将 CI 设为必需检查，并指定具有仓库写权限的 `vendor/` CODEOWNERS 审批人。

现有 CI 覆盖代码检查、单元测试、参考代码校验、凭证扫描、镜像构建和容器健康检查。AWS 部署接入后，按卷 6 §2.1 串联测试部署、人工批准、生产前系统快照、生产部署和冒烟检查。
