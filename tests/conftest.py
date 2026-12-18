import os
import re
from pathlib import Path

import psycopg
import pytest
from alembic.config import Config

from alembic import command

ROOT = Path(__file__).resolve().parents[1]
DATABASE = os.environ.get("ORFATE_TEST_DATABASE", "orfate_a3_test")
if not re.fullmatch(r"[A-Za-z0-9_]+", DATABASE):
    raise ValueError(
        "ORFATE_TEST_DATABASE must contain only letters, digits, and underscores"
    )


@pytest.fixture(scope="session")
def database():
    port = os.environ.get("ORFATE_TEST_POSTGRES_PORT")
    if not port:
        pytest.skip("A3 integration test requires a disposable PostgreSQL instance")
    dsn = f"host=127.0.0.1 port={int(port)} dbname={DATABASE}"
    with psycopg.connect(dsn, user="postgres", autocommit=True) as connection:
        table_count = connection.execute(
            "SELECT count(*) FROM pg_tables WHERE schemaname = 'public'"
        ).fetchone()[0]
        assert table_count == 0, (
            "A3 integration tests require a previously unused database"
        )
        bootstrap = ROOT / "tools" / "bootstrap_db_roles.sql"
        connection.execute(bootstrap.read_text(encoding="utf-8"))
        connection.execute(bootstrap.read_text(encoding="utf-8"))
        url = f"postgresql+psycopg://role_migrate@127.0.0.1:{int(port)}/{DATABASE}"
        with pytest.MonkeyPatch.context() as patch:
            patch.setenv("ORFATE_DATABASE_URL", url)
            config = Config(ROOT / "alembic.ini")
            command.upgrade(config, "head")
            command.upgrade(config, "head")
        yield dsn
