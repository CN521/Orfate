STOCK_TOTALS = """
    SELECT b.material_id,
           COALESCE(sum(s.quantity) FILTER (WHERE s.location='production'),0) AS production,
           COALESCE(sum(s.quantity) FILTER (WHERE s.location='sample'),0) AS sample
    FROM material_batches b JOIN material_stock s ON s.batch_id=b.id
    WHERE b.deleted_at IS NULL AND s.deleted_at IS NULL GROUP BY b.material_id
"""


def low_stock(connection):
    return connection.execute(
        """
        SELECT m.id, c.name AS component, m.unit, m.warning_quantity,
               COALESCE(s.production,0) AS production
        FROM materials m JOIN components c ON c.id=m.component_id
        LEFT JOIN ("""
        + STOCK_TOTALS
        + """) s ON s.material_id=m.id
        WHERE m.deleted_at IS NULL AND c.deleted_at IS NULL AND NOT c.disabled
          AND COALESCE(s.production,0)<m.warning_quantity
        ORDER BY c.name,m.id
        """
    ).fetchall()


def spot_check_due(connection):
    return connection.execute("""
        SELECT b.id, m.id AS material_id, c.name AS component
        FROM material_batches b JOIN materials m ON m.id=b.material_id
        JOIN components c ON c.id=m.component_id
        LEFT JOIN material_batch_color_links l ON l.material_batch_id=b.id
        JOIN settings s ON s.setting_key='color.spot_check_reminder_days' AND s.deleted_at IS NULL
        WHERE b.deleted_at IS NULL AND m.deleted_at IS NULL AND c.deleted_at IS NULL AND NOT c.disabled
          AND COALESCE(b.spot_check_baseline,l.samples_xyz) IS NOT NULL
          AND (CASE WHEN jsonb_typeof(s.value)='number'
               THEN COALESCE(b.spot_checked_at,b.created_at) <=
                    now() - (s.value #>> '{}')::numeric * interval '1 day'
               ELSE false END)
        ORDER BY COALESCE(b.spot_checked_at,b.created_at), b.id LIMIT 100
    """).fetchall()
