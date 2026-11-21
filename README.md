# Orfate System

本仓库从阶段 A1 开始，按技术手册卷 4 §1.2 拆分应用目录。当前镜像运行空服务，用于验证构建和健康检查。

## 本地验证

```powershell
python -m pip install -r requirements.txt pytest==9.2.0 httpx==0.28.1 ruff==0.17.6
python -m ruff check app tests tools
python -m ruff format --check app tests tools
python -m pytest -q
python tools/check_vendor.py
docker build -t orfate-a1:local .
docker run --rm -p 127.0.0.1:8000:8000 orfate-a1:local
```

访问 `http://127.0.0.1:8000/healthz`，预期返回 `{"status":"ok"}`。

## GitHub 与 AWS

云平台为 AWS，部署国家为美国。GitHub 私有远端建立后，启用主分支审阅，将 CI 设为必需检查，并指定具有仓库写权限的 `vendor/` CODEOWNERS 审批人。

现有 CI 覆盖代码检查、单元测试、参考代码校验、凭证扫描、镜像构建和容器健康检查。AWS 部署接入后，按卷 6 §2.1 串联测试部署、人工批准、生产前系统快照、生产部署和冒烟检查。
