FROM node:24-alpine AS admin_ui
WORKDIR /frontend
COPY frontend/admin/package.json frontend/admin/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/admin ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv/orfate
COPY requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt
COPY app ./app
COPY alembic.ini ./
COPY alembic ./alembic
COPY infra/aws/rds-ca.pem /etc/ssl/certs/orfate-rds.pem
COPY vendor ./vendor
COPY --from=admin_ui /frontend/dist ./frontend/admin/dist
USER 10001
EXPOSE 8000
HEALTHCHECK CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=3).close()"]
CMD ["python", "-m", "uvicorn", "app.storefront:app", "--host", "0.0.0.0", "--port", "8000"]
