import os
from collections import Counter
from datetime import timedelta
from uuid import uuid4

from psycopg.types.json import Jsonb

from app.core.errors import ApiError
from app.shopify.client import SHOP
from app.shopify.draft_dispatch import enqueue
from app.shopify.drafts import LocalDraftTransport, create_draft, draft_input
from app.storefront.checkout_inputs import DRAFT_LINE_LIMIT
from app.storefront.home_inputs import AddressInput
from app.storefront.home_store import address_view

QUOTE_LIFETIME = timedelta(minutes=15)
PAYMENT_WINDOW = timedelta(hours=12)
PAYMENT_FIELDS = """
    o.order_no,o.group_no,o.status,o.payment_due_at,o.no_price_slip,
    o.subtotal_minor,o.shipping_minor,o.discount_minor,o.tax_minor,o.total_minor,o.currency,
    o.payment_url_enc,o.draft_close_reason,d.state AS draft_state,d.shop AS draft_shop
"""


def addresses(db, crypto, owner):
    if owner is None:
        return []
    rows = db.execute(
        """
        SELECT a.public_id,a.address_enc,a.is_default,p.profile_no,p.is_self,
               CASE WHEN p.is_self THEN c.display_name ELSE COALESCE(p.remark,p.subject_name) END AS profile_name
        FROM addresses a
        JOIN profiles p ON p.id=a.profile_id AND p.deleted_at IS NULL AND p.source='local'
        JOIN customers c ON c.id=p.owner_customer_id
        WHERE p.owner_customer_id=%s AND a.deleted_at IS NULL
        ORDER BY p.is_self DESC,p.id,a.is_default DESC,a.id
        """,
        (owner,),
    )
    return [
        address_view(crypto, row)
        | {
            "profile_id": row["profile_no"],
            "profile_name": row["profile_name"] or "Saved profile",
            "self": row["is_self"],
        }
        for row in rows
    ]


def resolve_address(db, crypto, owner, body):
    if body.address is not None:
        return body.address.model_dump()
    if owner is None:
        raise ApiError("login_required")
    row = db.execute(
        """
        SELECT a.public_id,a.address_enc,a.is_default FROM addresses a
        JOIN profiles p ON p.id=a.profile_id AND p.deleted_at IS NULL AND p.source='local'
        WHERE a.public_id=%s AND a.deleted_at IS NULL AND p.owner_customer_id=%s
        """,
        (body.address_id, owner),
    ).fetchone()
    if row is None:
        raise ApiError("not_found")
    saved = address_view(crypto, row)
    return AddressInput.model_validate(
        {name: saved.get(name) for name in AddressInput.model_fields}
    ).model_dump()


def snapshot(db, bag, owner, now, *, lock=False):
    if bag is None:
        raise ApiError("cart_empty")
    if lock:
        db.execute("SELECT checkout_lock_variants(%s)", (bag,))
    rows = db.execute(
        """
        SELECT i.public_id,i.quantity,i.for_profile_id,
               v.id AS variant_id,v.shopify_variant_id,v.price_minor,v.currency,v.available_quantity,
               p.product_code,COALESCE(m.payload->>'title',p.product_code) AS title,
               COALESCE(mv.payload->>'title',v.sku) AS variant_title,
               p.published AND p.deleted_at IS NULL AND v.deleted_at IS NULL
                 AND v.shopify_variant_id IS NOT NULL AND COALESCE(m.payload->>'status'='ACTIVE',false) AS listed,
               r.id AS recipient_id,r.is_self,
               CASE WHEN r.is_self THEN c.display_name ELSE COALESCE(r.remark,r.subject_name) END AS recipient
        FROM cart_items i JOIN variants v ON v.id=i.variant_id JOIN products p ON p.id=v.product_id
        LEFT JOIN shopify_mirror_products m ON m.shopify_id=p.shopify_product_id
        LEFT JOIN shopify_mirror_variants mv ON mv.shopify_id=v.shopify_variant_id
        LEFT JOIN profiles r ON r.id=i.for_profile_id AND r.owner_customer_id=%s AND r.deleted_at IS NULL AND r.source='local'
        LEFT JOIN customers c ON c.id=r.owner_customer_id
        WHERE i.cart_id=%s AND i.deleted_at IS NULL ORDER BY i.id
        """,
        (owner, bag),
    ).fetchall()
    if not rows:
        raise ApiError("cart_empty")
    if sum(row["quantity"] for row in rows) > DRAFT_LINE_LIMIT:
        raise ApiError("checkout_line_limit", {"limit": DRAFT_LINE_LIMIT})
    wanted = Counter()
    for row in rows:
        wanted[row["variant_id"]] += row["quantity"]
    reserved = {
        row["variant_id"]: row["held"]
        for row in db.execute(
            """
            SELECT r.variant_id,sum(r.quantity) AS held FROM checkout_reservations r
            JOIN orders o ON o.id=r.order_id
            WHERE r.variant_id=ANY(%s) AND (r.expires_at>%s OR EXISTS (
                SELECT 1 FROM shopify_checkout_drafts d WHERE d.order_id=o.id
            ))
              AND o.status='pending_payment' AND o.deleted_at IS NULL
            GROUP BY r.variant_id
            """,
            (list(wanted), now),
        )
    }
    unavailable = [
        str(row["public_id"])
        for row in rows
        if not row["listed"]
        or (row["available_quantity"] or 0) - reserved.get(row["variant_id"], 0)
        < wanted[row["variant_id"]]
    ]
    if unavailable:
        raise ApiError("out_of_stock", {"lines": unavailable})
    unknown = [
        str(row["public_id"])
        for row in rows
        if row["for_profile_id"] is not None and row["recipient_id"] is None
    ]
    if unknown:
        raise ApiError("recipient_unavailable", {"lines": unknown})
    if any(row["currency"] != "USD" or row["price_minor"] < 0 for row in rows):
        raise ApiError("service_paused")
    return rows, wanted


def totals_for(rows):
    try:
        shipping = int(os.environ.get("ORFATE_LOCAL_CHECKOUT_SHIPPING_MINOR", "800"))
        tax_bps = int(os.environ.get("ORFATE_LOCAL_CHECKOUT_TAX_BPS", "0"))
        if not 0 <= shipping <= 10**9 or not 0 <= tax_bps <= 10_000:
            raise ValueError
    except ValueError as error:
        raise ApiError("service_paused") from error
    subtotal = sum(row["quantity"] * row["price_minor"] for row in rows)
    tax = ((subtotal + shipping) * tax_bps + 5000) // 10_000
    return {
        "subtotal_minor": subtotal,
        "shipping_minor": shipping,
        "discount_minor": 0,
        "tax_minor": tax,
        "total_minor": subtotal + shipping + tax,
        "currency": "USD",
    }


def is_gift(row):
    return row["recipient_id"] is not None and not row["is_self"]


def summary(rows):
    return [
        {
            "id": str(row["public_id"]),
            "quantity": row["quantity"],
            "title": row["title"],
            "variant_title": row["variant_title"],
            "price_minor": row["price_minor"],
            "recipient": row["recipient"]
            if is_gift(row)
            else "Me"
            if row["is_self"]
            else None,
            "is_gift": is_gift(row),
        }
        for row in rows
    ]


def fingerprint(crypto, rows, totals):
    local = [
        [str(row["public_id"]), row["variant_id"], row["recipient_id"], row["quantity"]]
        for row in rows
    ]
    return crypto.digest("checkout_snapshot", [local, summary(rows), totals])


def make_quote(db, crypto, scope, bag, owner, body, now):
    delivery = resolve_address(db, crypto, owner, body)
    rows, _wanted = snapshot(db, bag, owner, now)
    totals = totals_for(rows)
    public_id = uuid4()
    details = {"email": body.email, "address": delivery}
    encrypted = crypto.encrypt(
        "checkout", "checkout_quotes", "details_enc", public_id, details
    )
    expires = now + QUOTE_LIFETIME
    db.execute(
        "DELETE FROM checkout_quotes WHERE scope=%s AND order_id IS NULL AND expires_at<=%s",
        (scope, now),
    )
    db.execute(
        """
        INSERT INTO checkout_quotes(id,scope,cart_id,fingerprint,details_enc,expires_at)
        VALUES (%s,%s,%s,%s,%s,%s)
        """,
        (public_id, scope, bag, fingerprint(crypto, rows, totals), encrypted, expires),
    )
    return {
        "quote_id": str(public_id),
        "expires_at": expires.isoformat(),
        "items": summary(rows),
        "totals": totals,
        "address": delivery,
        "no_price_slip": any(is_gift(row) for row in rows),
    }


def order_result(row, crypto, now, *, preview=False):
    if row is None:
        raise ApiError("not_found")
    if row["draft_shop"] and preview:
        raise ApiError("not_found")
    managed = bool(row["draft_shop"])
    pending = row["status"] == "pending_payment"
    open_window = pending and row["payment_due_at"] > now
    if not managed and not open_window:
        raise ApiError("payment_link_expired")
    result = {
        "order_no": row["order_no"],
        "group_no": row["group_no"],
        "status": row["status"],
        "payment_due_at": row["payment_due_at"].isoformat(),
        "payment_url": None,
        "no_price_slip": row["no_price_slip"],
        "totals": {
            key: row[key]
            for key in (
                "subtotal_minor",
                "shipping_minor",
                "discount_minor",
                "tax_minor",
                "total_minor",
                "currency",
            )
        },
    }
    if managed:
        if not pending:
            state = (
                "paid"
                if row["status"] in {"paid", "shipped", "in_transit", "delivered"}
                else "closed"
            )
        elif row["draft_state"] in {"review", "close_review"}:
            state = "review"
        elif row["draft_close_reason"] or not open_window:
            state = "closing"
        else:
            state = "ready" if row["draft_state"] == "ready" else "preparing"
        result["payment_state"] = state
        if state != "ready":
            return result
        result["payment_host"] = (
            os.environ.get("ORFATE_SHOPIFY_INVOICE_HOST") or row["draft_shop"]
        )
    result["payment_url"] = crypto.decrypt(
        "checkout", "orders", "payment_url_enc", row["order_no"], row["payment_url_enc"]
    )
    return result


def quote_for_update(db, scope, public_id):
    row = db.execute(
        "SELECT * FROM checkout_quotes WHERE id=%s AND scope=%s FOR UPDATE",
        (public_id, scope),
    ).fetchone()
    if row is None:
        raise ApiError("quote_expired")
    return row


def payment_result(
    db, crypto, scope, lookup, now, *, quote_id=False, owner=None, preview=False
):
    field = "q.id" if quote_id else "o.order_no"
    row = db.execute(
        "SELECT "
        + PAYMENT_FIELDS
        + """
        FROM orders o JOIN checkout_quotes q ON q.order_id=o.id
        LEFT JOIN shopify_checkout_drafts d ON d.order_id=o.id
        WHERE (q.scope=%s OR o.customer_id=%s) AND o.deleted_at IS NULL AND """
        + field
        + "=%s",
        (scope, owner, lookup),
    ).fetchone()
    return order_result(row, crypto, now, preview=preview)


def place_order(db, crypto, scope, bag, owner, identity, quote_id, now):
    quote = quote_for_update(db, scope, quote_id)
    if quote["order_id"]:
        return {"applied": True}
    if quote["expires_at"] <= now:
        raise ApiError("quote_expired")
    if quote["cart_id"] != bag:
        raise ApiError("quote_changed")
    try:
        rows, wanted = snapshot(db, bag, owner, now, lock=True)
    except ApiError as error:
        if error.code == "cart_empty":
            raise ApiError("quote_changed") from error
        raise
    totals = totals_for(rows)
    if quote["fingerprint"] != fingerprint(crypto, rows, totals):
        raise ApiError("quote_changed")
    details = crypto.decrypt(
        "checkout", "checkout_quotes", "details_enc", quote_id, quote["details_enc"]
    )
    order_no = "OF-" + uuid4().hex.upper()
    group_no = "OFG-" + uuid4().hex.upper()
    due = now + PAYMENT_WINDOW
    units = [row for row in rows for _ in range(row["quantity"])]
    payload = draft_input(identity, order_no, group_no, units, details, totals, due)
    shop = None
    if os.environ.get("ORFATE_SHOPIFY_DRAFT_CHECKOUT_ENABLED") == "true":
        shop = os.environ.get("ORFATE_SHOPIFY_SHOP_DOMAIN", "")
        if not SHOP.fullmatch(shop):
            raise ApiError("service_paused")
    draft = None if shop else create_draft(LocalDraftTransport(), payload)
    order = db.execute(
        """
        INSERT INTO orders(
          order_no,group_no,customer_id,type,status,status_times,subtotal_minor,shipping_minor,
          discount_minor,tax_minor,total_minor,currency,shopify_draft_order_id,payment_due_at,
          checkout_email_hash,checkout_email_enc,shipping_address_enc,no_price_slip,payment_url_enc,local_checkout
        ) VALUES (%s,%s,%s,'normal','pending_payment',%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,true)
        RETURNING id
        """,
        (
            order_no,
            group_no,
            owner,
            Jsonb({"pending_payment": now.isoformat()}),
            totals["subtotal_minor"],
            totals["shipping_minor"],
            totals["discount_minor"],
            totals["tax_minor"],
            totals["total_minor"],
            totals["currency"],
            draft["id"] if draft else None,
            due,
            crypto.digest("checkout_email", details["email"].casefold()),
            crypto.encrypt(
                "checkout", "orders", "checkout_email_enc", order_no, details["email"]
            ),
            crypto.encrypt(
                "checkout",
                "orders",
                "shipping_address_enc",
                order_no,
                details["address"],
            ),
            any(is_gift(row) for row in rows),
            crypto.encrypt(
                "checkout", "orders", "payment_url_enc", order_no, draft["invoiceUrl"]
            )
            if draft
            else None,
        ),
    ).fetchone()["id"]
    with db.cursor() as cursor:
        cursor.executemany(
            """
            INSERT INTO order_items(order_id,variant_id,for_profile_id,is_gift,unit_price_minor)
            VALUES (%s,%s,%s,%s,%s)
            """,
            [
                (
                    order,
                    row["variant_id"],
                    row["recipient_id"],
                    is_gift(row),
                    row["price_minor"],
                )
                for row in units
            ],
        )
        cursor.executemany(
            "INSERT INTO checkout_reservations(order_id,variant_id,quantity,expires_at) VALUES (%s,%s,%s,%s)",
            [(order, variant, count, due) for variant, count in wanted.items()],
        )
    db.execute(
        "UPDATE checkout_quotes SET order_id=%s,details_enc=NULL WHERE id=%s",
        (order, quote_id),
    )
    if shop:
        enqueue(db, crypto, order, payload, shop=shop)
    db.execute(
        """
        UPDATE cart_items SET deleted_at=%s,updated_at=%s,version=version+1
        WHERE cart_id=%s AND deleted_at IS NULL
        """,
        (now, now, bag),
    )
    return {"applied": True}
