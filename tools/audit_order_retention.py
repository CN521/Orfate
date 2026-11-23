"""Read-only audit of the order facts required for historical sales reporting."""

import json
import os

import psycopg
from psycopg.rows import dict_row


def findings(db):
    db.execute("SET TRANSACTION READ ONLY")
    return db.execute(
        "SELECT order_no,missing FROM public.preflight_order_retention ORDER BY order_no"
    ).fetchall()


def main():
    target = (
        os.environ.get("ORFATE_PREFLIGHT_DATABASE_URL")
        or os.environ["ORFATE_WORKER_DATABASE_URL"]
    )
    url = target.replace("postgresql+psycopg://", "postgresql://", 1)
    with psycopg.connect(url, row_factory=dict_row) as db:
        rows = findings(db)
    print(json.dumps(rows, ensure_ascii=False))
    return int(bool(rows))


if __name__ == "__main__":
    raise SystemExit(main())
