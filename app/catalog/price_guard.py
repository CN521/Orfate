from decimal import Decimal

from sqlalchemy import text


def number_setting(value, default, maximum):
    if type(value) in (float, int) and 0 <= value <= maximum:
        return Decimal(str(value))
    return Decimal(default)


def cost_limits(connection, ids):
    floor = number_setting(
        connection.scalar(
            text("""
            SELECT value FROM settings WHERE setting_key='catalog.minimum_margin_pct' AND deleted_at IS NULL
        """)
        ),
        0,
        100,
    )
    batches = connection.execute(
        text("""
        SELECT b.variant_id AS id,
          max(b.production_cost_minor) FILTER (WHERE b.currency=v.currency AND b.production_cost_minor>=0) AS highest,
          count(*) <> count(*) FILTER (WHERE b.currency=v.currency AND b.production_cost_minor>=0) AS incomplete
        FROM product_batches b JOIN variants v ON v.id=b.variant_id
        WHERE b.variant_id=ANY(:ids) AND b.deleted_at IS NULL AND b.quantity>0 GROUP BY b.variant_id
    """),
        {"ids": ids},
    ).mappings()
    return {row["id"]: (row["highest"], row["incomplete"]) for row in batches}, floor


def below_floor(price, cost, floor):
    return cost is not None and (price - cost) * 100 < floor * price
