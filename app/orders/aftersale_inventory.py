from uuid import uuid4

from psycopg.types.json import Jsonb

from app.core.errors import ApiError
from app.pieces.service import retire_returned_piece


def movement(db, case, reason, delta, location, *, variant=None, material=None):
    db.execute(
        """
        INSERT INTO stock_movements(variant_id,material_batch_id,quantity_delta,reason,location,reference_type,reference_id)
        VALUES (%s,%s,%s,%s,%s,'aftersale',%s)
        """,
        (variant, material, delta, reason, location, case),
    )


def returned_piece(db, row):
    found = db.execute(
        """
        SELECT p.id,p.status,c.id AS card_id FROM pieces p
        JOIN piece_cards c ON c.id=p.current_card_id AND c.piece_id=p.id AND c.status='active' AND c.deleted_at IS NULL
        JOIN shipments s ON s.id=c.shipment_id AND s.order_id=%s AND s.deleted_at IS NULL
        WHERE p.id=%s AND p.status IN ('sold','held','released') AND p.deleted_at IS NULL
        FOR UPDATE OF p
        """,
        (row["order_id"], row["piece_id"]),
    ).fetchone()
    if not found:
        raise ApiError("aftersale_unavailable")
    return found


def recover(db, row, batches):
    for batch in sorted(batches, key=lambda value: value.batch_id):
        locked = db.execute(
            """
            SELECT b.id FROM material_batches b JOIN materials m ON m.id=b.material_id AND m.deleted_at IS NULL
            WHERE b.id=%s AND b.deleted_at IS NULL FOR UPDATE OF b
            """,
            (batch.batch_id,),
        ).fetchone()
        if not locked:
            raise ApiError("aftersale_material_unavailable")
        if not db.execute(
            """
            INSERT INTO material_stock(batch_id,location,quantity) VALUES (%s,'production',%s)
            ON CONFLICT(batch_id,location) DO UPDATE SET quantity=material_stock.quantity+EXCLUDED.quantity,
                updated_at=now(),version=material_stock.version+1 WHERE material_stock.deleted_at IS NULL
            """,
            (batch.batch_id, batch.quantity),
        ).rowcount:
            raise ApiError("aftersale_material_unavailable")
        movement(
            db,
            row["id"],
            "aftersale_recovery",
            batch.quantity,
            "production",
            material=batch.batch_id,
        )


def dispose(db, row, staff, disposition, batches):
    piece = returned_piece(db, row)
    restock = disposition in {"resellable", "repaired_resellable"}
    if not row["variant_id"]:
        raise ApiError("aftersale_unavailable")
    if restock:
        changed = db.execute(
            """
            UPDATE variants SET available_quantity=available_quantity+1,updated_at=now(),version=version+1
            WHERE id=%s AND deleted_at IS NULL AND available_quantity IS NOT NULL
            """,
            (row["variant_id"],),
        ).rowcount
        if not changed:
            raise ApiError("aftersale_unavailable")
    elif disposition == "dismantle":
        recover(db, row, batches)
    movement(
        db,
        row["id"],
        "aftersale_" + disposition,
        1 if restock else -1,
        "sellable" if restock else "returned",
        variant=row["variant_id"],
    )
    state = "allocated" if restock else "retired"
    retire_returned_piece(db, piece["id"], piece["card_id"], state, staff)
    return [
        ("pieces", piece["id"], "status", piece["status"], state),
        ("piece_cards", piece["card_id"], "status", "active", "revoked"),
    ]


def replacement(db, crypto, row, now):
    variant = row["variant_id"]
    units = db.execute(
        "SELECT available_quantity FROM variants WHERE id=%s AND deleted_at IS NULL FOR UPDATE",
        (variant,),
    ).fetchone()
    if not units or units["available_quantity"] is None:
        raise ApiError("out_of_stock")
    reserved = db.execute(
        """
        SELECT COALESCE(sum(r.quantity),0) AS held FROM checkout_reservations r
        JOIN orders o ON o.id=r.order_id AND o.status='pending_payment' AND o.deleted_at IS NULL
        WHERE r.variant_id=%s AND (r.expires_at>%s OR EXISTS (
            SELECT 1 FROM shopify_checkout_drafts d WHERE d.order_id=o.id
        ))
        """,
        (variant, now),
    ).fetchone()["held"]
    if (
        units["available_quantity"] <= reserved
        or not db.execute(
            """
        SELECT 1 FROM pieces p JOIN product_batches b ON b.id=p.product_batch_id
        WHERE b.variant_id=%s AND b.deleted_at IS NULL AND p.deleted_at IS NULL AND p.status='allocated'
            AND p.id<>%s AND NOT EXISTS(SELECT 1 FROM shipment_picks x WHERE x.piece_id=p.id)
        """,
            (variant, row["piece_id"]),
        ).fetchone()
    ):
        raise ApiError("out_of_stock")
    no = "OF-" + uuid4().hex.upper()
    fields = {}
    for key in ("checkout_email_enc", "shipping_address_enc"):
        old = row[key]
        if old:
            fields[key] = crypto.encrypt(
                "checkout",
                "orders",
                key,
                no,
                crypto.decrypt("checkout", "orders", key, row["order_no"], old),
            )
    if "shipping_address_enc" not in fields:
        raise ApiError("aftersale_unavailable")
    order = db.execute(
        """
        INSERT INTO orders(order_no,group_no,customer_id,type,status,local_checkout,status_times,
            subtotal_minor,shipping_minor,discount_minor,tax_minor,total_minor,currency,paid_at,
            checkout_email_hash,checkout_email_enc,shipping_address_enc)
        VALUES (%s,%s,%s,'normal','paid',true,%s,0,0,0,0,0,%s,%s,%s,%s,%s) RETURNING id
        """,
        (
            no,
            row["group_no"],
            row["customer_id"],
            Jsonb({"paid": now.isoformat()}),
            row["currency"],
            now,
            row["checkout_email_hash"],
            fields.get("checkout_email_enc"),
            fields["shipping_address_enc"],
        ),
    ).fetchone()["id"]
    db.execute(
        "UPDATE orders SET shopify_order_id=%s WHERE id=%s",
        (f"gid://shopify/Order/{10**18 + order}", order),
    )
    db.execute(
        """
        INSERT INTO order_items(order_id,variant_id,is_gift,for_profile_id,unit_price_minor,paid_minor)
        SELECT %s,variant_id,is_gift,for_profile_id,0,0 FROM order_items WHERE id=%s
        """,
        (order, row["item_id"]),
    )
    db.execute(
        """
        UPDATE orders SET no_price_slip=EXISTS(SELECT 1 FROM order_items WHERE order_id=%s AND is_gift)
        WHERE id=%s
        """,
        (order, order),
    )
    db.execute(
        "UPDATE variants SET available_quantity=available_quantity-1,updated_at=now(),version=version+1 WHERE id=%s",
        (variant,),
    )
    movement(db, row["id"], "aftersale_replacement", -1, "sellable", variant=variant)
    return order
