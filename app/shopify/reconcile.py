from datetime import UTC, datetime, timedelta

from sqlalchemy import text

from app.shopify.client import ShopifyError
from app.shopify.mirror import (
    LIST,
    mirror_customer,
    mirror_discount,
    mirror_inventory,
    mirror_product,
    pages,
)
from app.shopify.order_reconciliation import enabled as order_reconciliation_enabled
from app.shopify.order_reconciliation import recover_paid_orders
from app.shopify.outbox import advisory, alert, enqueue


def reconcile(engine, client, *, full=False, now=None):
    now = now or datetime.now(UTC)
    key = now.strftime("daily-%Y%m%d" if full else "hourly-%Y%m%d%H")
    filter_value = (
        None if full else f"updated_at:>='{(now - timedelta(hours=2)).isoformat()}'"
    )
    with engine.begin() as lock:
        advisory(lock, "shopify-reconciliation")
        finished = lock.scalar(
            text("SELECT finished_at FROM shopify_sync_runs WHERE run_key=:key"),
            {"key": key},
        )
        if finished:
            return
        with engine.begin() as connection:
            connection.execute(
                text("""
                INSERT INTO shopify_sync_runs(run_key) VALUES (:key)
                ON CONFLICT(run_key) DO UPDATE SET started_at=now(), failure=NULL
            """),
                {"key": key},
            )
        try:
            count, pending = scan(engine, client, full, filter_value)
            with engine.begin() as connection:
                if pending:
                    enqueue(connection, key, pending)
                connection.execute(
                    text("""
                    UPDATE shopify_sync_runs SET finished_at=now(),record_count=:count WHERE run_key=:key
                """),
                    {"count": count, "key": key},
                )
        except Exception as error:
            code = (
                error.code
                if isinstance(error, ShopifyError)
                else "shopify_reconciliation_failed"
            )
            with engine.begin() as connection:
                connection.execute(
                    text(
                        "UPDATE shopify_sync_runs SET failure=:code WHERE run_key=:key"
                    ),
                    {"code": code, "key": key},
                )
                alert(
                    connection,
                    "shopify_reconciliation",
                    f"Shopify reconciliation {key} stopped ({code}).",
                )
            raise


def scan(engine, client, full, filter_value):
    total = 0
    pending = []
    scan_start = datetime.now(UTC)
    for kind, handler in (
        ("products", mirror_product),
        ("customers", mirror_customer),
        ("discountNodes", mirror_discount),
    ):
        if not full and kind == "discountNodes":
            continue
        for row in pages(client, LIST[kind], {"filter": filter_value}, kind):
            resource = row["id"]
            with engine.begin() as connection:
                advisory(connection, f"shopify-sync:{resource}")
                if kind == "products":
                    total += handler(
                        connection, client, resource, images=full, collected=pending
                    )
                    if len(pending) > 2500:
                        raise ShopifyError("shopify_reconciliation_batch_limit")
                else:
                    total += handler(connection, client, resource)
    # Scan current inventory items so a missing inventory webhook is recovered on the next hour.
    with engine.connect() as connection:
        items = connection.scalars(
            text("""
            SELECT DISTINCT v.inventory_item_id FROM variants v JOIN products p ON p.id=v.product_id
            WHERE v.deleted_at IS NULL AND p.deleted_at IS NULL AND v.inventory_item_id IS NOT NULL
        """)
        ).all()
    for resource in items:
        with engine.begin() as connection:
            advisory(connection, f"shopify-sync:{resource}")
            total += mirror_inventory(connection, client, resource)
    if full:
        for table, handler in (
            ("shopify_mirror_products", mirror_product),
            ("shopify_mirror_discounts", mirror_discount),
        ):
            with engine.connect() as connection:
                missing = connection.scalars(
                    text(f"""
                        SELECT shopify_id FROM {table}
                        WHERE fetched_at<:start AND COALESCE(payload->>'deleted','false')<>'true'
                        ORDER BY shopify_id
                    """),
                    {"start": scan_start},
                ).all()
            for resource in missing:
                with engine.begin() as connection:
                    advisory(connection, f"shopify-sync:{resource}")
                    if handler is mirror_product:
                        total += handler(
                            connection, client, resource, images=True, collected=pending
                        )
                    else:
                        total += handler(connection, client, resource)
    elif order_reconciliation_enabled():
        total += recover_paid_orders(engine, client, filter_value)
    return total, pending
