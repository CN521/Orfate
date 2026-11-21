FROM postgres:16 AS postgres_client
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
RUN apt-get update \
 && apt-get install -y --no-install-recommends age postgresql-client \
 && rm -rf /var/lib/apt/lists/* \
 && python -m pip install --no-cache-dir boto3==1.44.9 "psycopg[binary]==3.3.9"
WORKDIR /srv/orfate-backup
COPY --from=postgres_client /usr/lib/postgresql/16/bin/pg_dump /usr/lib/postgresql/16/bin/pg_restore /usr/local/bin/
COPY rds-ca.pem /etc/ssl/certs/orfate-rds.pem
COPY backup.py .
USER 10001
CMD ["python", "backup.py"]
