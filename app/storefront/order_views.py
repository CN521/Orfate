import os

from app.core.errors import ApiError
from app.core.reading_crypto import configured_crypto
from app.orders import aftersales, holdings
from app.orders.lifecycle import managed_order
from app.pieces.photos import RETAINED_PHOTOS
from app.shopify import fulfillment_intents, refund_intents

SHIPPED_PHOTOS = """
    AND EXISTS (
        SELECT 1 FROM shipments s WHERE s.id=ph.shipment_id AND s.order_id=i.order_id
            AND s.deleted_at IS NULL AND s.shipped_at IS NOT NULL
    )
    AND ph.piece_id=i.piece_id
"""


def claim_local_orders(db, identity, owner, now, *, crypto=None):
    # The local preview can simulate a verified identity with a reserved test email.
    # A customer-supplied lookup email is never proof of ownership.
    email = os.environ.get("ORFATE_LOCAL_VERIFIED_ORDER_EMAIL", "").strip().casefold()
    if (
        os.environ.get("ORFATE_LOCAL_ORDERS_ENABLED") != "true"
        or identity != os.environ.get("ORFATE_LOCAL_VERIFIED_ORDER_CUSTOMER_ID")
        or not email.endswith(".test")
    ):
        return
    crypto = crypto or configured_crypto()
    db.execute(
        """
        UPDATE orders SET customer_id=%s,updated_at=%s,version=version+1
        WHERE checkout_email_hash=%s AND customer_id IS NULL AND local_checkout AND deleted_at IS NULL
        """,
        (owner, now, crypto.digest("checkout_email", email)),
    )


def owned_order(db, owner, no, *, lock=False):
    row = db.execute(
        "SELECT * FROM orders WHERE order_no=%s AND customer_id=%s AND deleted_at IS NULL"
        + (" FOR UPDATE" if lock else ""),
        (no, owner),
    ).fetchone()
    if row is None:
        raise ApiError("not_found")
    return row


def iso(value):
    return value.isoformat() if value else None


def order_summary(row):
    return {
        "order_no": row["order_no"],
        "status": row["status"],
        "type": row["type"],
        "created_at": iso(row["created_at"]),
        "paid_at": iso(row["paid_at"]),
        "cancelled_at": iso(row["cancelled_at"]),
        "cancellation_reason": row["cancellation_reason"],
        "refund_at": iso(row["refund_at"]),
        "refund_minor": row["refund_minor"],
        "totals": {
            name: row[name]
            for name in (
                "subtotal_minor",
                "discount_minor",
                "shipping_minor",
                "tax_minor",
                "total_minor",
                "currency",
            )
        },
    }


def order_detail(db, crypto, row, owner, now):
    managed = managed_order(db, row["id"])
    managed_enabled = bool(managed and refund_intents.enabled())
    items = db.execute(
        """
        SELECT i.id AS item_id,i.piece_id,COALESCE(m.payload->>'title',p.product_code,'Piece') AS title,
               COALESCE(mv.payload->>'title',v.sku) AS variant_title,i.is_gift,i.unit_price_minor,
               i.paid_minor,CASE WHEN r.is_self THEN 'Me' ELSE COALESCE(r.remark,r.subject_name) END AS recipient,
               ARRAY(SELECT ph.id """
        + RETAINED_PHOTOS
        + SHIPPED_PHOTOS
        + """
                     ORDER BY ph.taken_at DESC,ph.id DESC LIMIT 12) AS photo_ids
        FROM order_items i LEFT JOIN variants v ON v.id=i.variant_id
        LEFT JOIN products p ON p.id=v.product_id
        LEFT JOIN shopify_mirror_products m ON m.shopify_id=p.shopify_product_id
        LEFT JOIN shopify_mirror_variants mv ON mv.shopify_id=v.shopify_variant_id
        LEFT JOIN profiles r ON r.id=i.for_profile_id AND r.owner_customer_id=%s AND r.deleted_at IS NULL
        WHERE i.order_id=%s AND i.deleted_at IS NULL ORDER BY i.id
        """,
        (owner, row["id"]),
    ).fetchall()
    if (
        row["local_checkout"]
        and (not managed or managed_enabled)
        and row["paid_at"]
        and aftersales.enabled()
        and row["status"] in {"shipped", "in_transit", "delivered"}
    ):
        existing = db.execute(
            """
            SELECT DISTINCT ON (a.order_item_id) a.order_item_id,a.aftersale_no
            FROM aftersales a JOIN order_items i ON i.id=a.order_item_id
            WHERE i.order_id=%s AND
            """
            + aftersales.BLOCKING
            + " ORDER BY a.order_item_id,a.id DESC",
            (row["id"],),
        ).fetchall()
        references = {case["order_item_id"]: case["aftersale_no"] for case in existing}
        for item in items:
            if reference := references.get(item["item_id"]):
                item["aftersale_no"] = reference
            elif item["piece_id"]:
                item["can_request_aftersale"] = True
    for item in items:
        item.pop("piece_id")
    if holdings.enabled() and row["status"] == "delivered":
        eligible = {
            item["id"]: item
            for item in db.execute(
                """
                SELECT i.id,c.piece_no,NOT EXISTS (
                    SELECT 1 FROM holdings h WHERE h.piece_id=c.piece_id AND h.ended_at IS NULL
                ) AS can_add_holding
                FROM order_items i CROSS JOIN LATERAL public.buyer_order_card(%s,i.order_id,i.id) c
                WHERE i.order_id=%s
                """,
                (owner, row["id"]),
            ).fetchall()
        }
        for item in items:
            if value := eligible.get(item["item_id"]):
                item.update(
                    piece_no=value["piece_no"], can_add_holding=value["can_add_holding"]
                )
    shipments = db.execute(
        """
        SELECT carrier,tracking_no,shipped_at,delivered_at,delivery_confirmation_method FROM shipments
        WHERE order_id=%s AND deleted_at IS NULL AND shipped_at IS NOT NULL ORDER BY id
        """,
        (row["id"],),
    ).fetchall()
    related = db.execute(
        "SELECT order_no,status FROM orders WHERE group_no=%s AND customer_id=%s AND id<>%s AND deleted_at IS NULL ORDER BY id",
        (row["group_no"], owner, row["id"]),
    ).fetchall()
    holding = None
    if (
        row["local_checkout"]
        and row["status"] in {"paid", "shipped", "in_transit"}
        and any(not item["is_gift"] for item in items)
    ):
        holding = {"include_when_delivered": row["holding_answer"]}
    pending = row["status"] == "pending_payment"
    payment_url = None
    due = row["payment_due_at"]
    if (
        pending
        and not row["draft_close_reason"]
        and due
        and due > now
        and row["payment_url_enc"]
    ):
        payment_url = crypto.decrypt(
            "checkout",
            "orders",
            "payment_url_enc",
            row["order_no"],
            row["payment_url_enc"],
        )
    return (
        order_summary(row)
        | (
            {}
            if not managed
            else {
                "payment_host": os.environ.get("ORFATE_SHOPIFY_INVOICE_HOST")
                or managed["shop"],
                "aftersale_types": (
                    ["return", "shipping_issue"]
                    if row["status"] == "delivered"
                    else ["shipping_issue"]
                )
                if managed_enabled
                else [],
                "cancellation_pending": bool(
                    row["paid_cancel_pending"]
                    or (pending and row["draft_close_reason"])
                ),
                "cancellation_review": bool(
                    row["paid_cancel_pending"]
                    and (refund_intents.record(db, row["id"], "paid-cancel") or {}).get(
                        "state"
                    )
                    == "review"
                ),
            }
        )
        | {
            "group_no": row["group_no"],
            "status_times": row["status_times"] or {},
            "no_price_slip": row["no_price_slip"],
            "payment_due_at": iso(due),
            "payment_url": payment_url,
            "can_cancel": row["local_checkout"]
            and row["type"] == "normal"
            and (
                (pending and not row["draft_close_reason"])
                or (
                    row["status"] == "paid"
                    and not row["paid_cancel_pending"]
                    and not fulfillment_intents.outstanding(db, row["id"])
                    and not shipments
                    and (not managed or (managed_enabled and not row["refund_minor"]))
                )
            ),
            "holding": holding,
            "items": items,
            "shipments": [
                item
                | {
                    "shipped_at": iso(item["shipped_at"]),
                    "delivered_at": iso(item["delivered_at"]),
                }
                for item in shipments
            ],
            "related_orders": related,
        }
    )


def order_photo(db, order_id, photo_id):
    return db.execute(
        "SELECT m.object_path,m.checksum "
        + RETAINED_PHOTOS
        + """
        AND ph.id=%s AND EXISTS (
            SELECT 1 FROM order_items i WHERE i.order_id=%s AND i.deleted_at IS NULL
        """
        + SHIPPED_PHOTOS
        + ")",
        (photo_id, order_id),
    ).fetchone()


def order_card(db, customer, order, item):
    target = (customer, order, item)
    query = "SELECT * FROM public.buyer_order_card(%s,%s,%s)"
    card = db.execute(query, target).fetchone()
    if not card:
        raise ApiError("not_found")
    holdings.lock_piece(db, card["piece_id"])
    current = db.execute(query, target).fetchone()
    if not current:
        raise ApiError("not_found")
    return current
