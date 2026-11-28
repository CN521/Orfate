import os
from datetime import timedelta
from uuid import uuid4

from app.core.errors import ApiError
from app.orders import aftersale_media as media
from app.orders.lifecycle import managed_order
from app.shopify import refund_intents

RECORDS = """
    FROM aftersales a JOIN order_items i ON i.id=a.order_item_id
    JOIN orders o ON o.id=i.order_id
    LEFT JOIN variants v ON v.id=i.variant_id LEFT JOIN products p ON p.id=v.product_id
    LEFT JOIN shopify_mirror_products m ON m.shopify_id=p.shopify_product_id
    LEFT JOIN pieces piece ON piece.id=i.piece_id
    LEFT JOIN orders replacement ON replacement.id=a.replacement_order_id
    WHERE a.local_case AND a.deleted_at IS NULL AND o.deleted_at IS NULL
"""
SUMMARY = """
    SELECT a.id,a.aftersale_no,a.type,a.status,a.version,a.review_flag,a.created_at,
           a.refund_minor,o.order_no,o.currency,COALESCE(m.payload->>'title',p.product_code,'Piece') AS title,
           piece.piece_no
"""
BLOCKING = """
    a.local_case AND a.deleted_at IS NULL
    AND (a.status NOT IN ('complete','rejected') OR
         (a.status='complete' AND (a.type IN ('return','exchange','custom')
            OR a.disposition IS NOT NULL OR a.issue_resolution='refund')))
"""


def enabled():
    return os.environ.get("ORFATE_LOCAL_AFTERSALES_ENABLED") == "true"


def setting(key, default, minimum, maximum):
    try:
        value = int(os.environ.get(key, str(default)))
        if not minimum <= value <= maximum:
            raise ValueError
    except ValueError as error:
        raise ApiError("service_paused") from error
    return value


def event(db, case, status):
    db.execute(
        "INSERT INTO aftersale_events(case_id,state) VALUES (%s,%s) ON CONFLICT DO NOTHING",
        (case, status),
    )


def submit(db, crypto, owner, body, files, now):
    item = db.execute(
        """
        SELECT i.id,i.piece_id,o.id AS order_id,o.status,o.type,o.paid_at,o.local_checkout,
               s.shipped_at,s.delivered_at
        FROM orders o JOIN order_items i ON i.order_id=o.id
        JOIN shipments s ON s.order_id=o.id AND s.local_packing AND s.deleted_at IS NULL
        WHERE o.order_no=%s AND i.id=%s AND o.customer_id=%s
            AND o.deleted_at IS NULL AND i.deleted_at IS NULL
        FOR UPDATE OF o
        """,
        (body.order_no, body.item_id, owner),
    ).fetchone()
    if not item:
        raise ApiError("not_found")
    if (body.type == "custom") != (
        item["type"] == "custom"
    ) and body.type != "shipping_issue":
        raise ApiError("aftersale_unavailable")
    managed = managed_order(db, item["order_id"])
    if (
        not item["local_checkout"]
        or (
            managed
            and (
                not refund_intents.enabled()
                or body.type not in {"return", "shipping_issue"}
            )
        )
        or not item["paid_at"]
        or not item["shipped_at"]
        or not item["piece_id"]
        or (body.type != "shipping_issue" and item["status"] != "delivered")
        or item["status"] not in {"shipped", "in_transit", "delivered"}
    ):
        raise ApiError("aftersale_unavailable")
    days = setting("ORFATE_LOCAL_AFTERSALE_WINDOW_DAYS", 30, 1, 365)
    if (item["delivered_at"] or item["shipped_at"]) + timedelta(days=days) < now:
        raise ApiError("aftersale_window_closed")
    if body.type == "shipping_issue" and not any(
        mime == "image/jpeg" for mime, _ in files
    ):
        raise ApiError("aftersale_photo_required")
    used = db.execute(
        "SELECT 1 FROM aftersales a WHERE a.order_item_id=%s AND " + BLOCKING,
        (item["id"],),
    ).fetchone()
    if used:
        raise ApiError("aftersale_duplicate")
    no = "AS-" + uuid4().hex.upper()
    case = db.execute(
        """
        INSERT INTO aftersales(aftersale_no,order_item_id,type,reason_enc,status,local_case)
        VALUES (%s,%s,%s,%s,'submitted',true) RETURNING id
        """,
        (
            no,
            item["id"],
            body.type,
            crypto.encrypt("aftersale", "aftersales", "reason_enc", no, body.reason),
        ),
    ).fetchone()["id"]
    expires = now + timedelta(
        days=setting("ORFATE_LOCAL_AFTERSALE_EVIDENCE_DAYS", 90, 1, 730)
    )
    media.save(db, crypto, case, files, expires)
    event(db, case, "submitted")
    threshold = setting("ORFATE_LOCAL_AFTERSALE_REVIEW_THRESHOLD", 3, 1, 100)
    db.execute(
        "UPDATE aftersales SET review_flag=public.flag_aftersale_review(id,%s) WHERE id=%s",
        (threshold, case),
    )
    return {"aftersale_no": no}


def list_cases(db, *, owner=None, before=None, status=None):
    rows = db.execute(
        SUMMARY
        + RECORDS
        + """
        AND (%s::bigint IS NULL OR o.customer_id=%s) AND (%s::bigint IS NULL OR a.id<%s)
        AND (%s::text IS NULL OR a.status=%s) ORDER BY a.id DESC LIMIT 26
        """,
        (owner, owner, before, before, status, status),
    ).fetchall()
    return {
        "items": [summarize(row, staff=owner is None) for row in rows[:25]],
        "before": rows[24]["id"] if len(rows) > 25 else None,
    }


def summarize(row, *, staff):
    summary = {
        field: row[field]
        for field in (
            "aftersale_no",
            "type",
            "status",
            "version",
            "order_no",
            "title",
            "piece_no",
            "refund_minor",
            "currency",
        )
    } | {"created_at": row["created_at"].isoformat()}
    return summary | {"review_flag": row["review_flag"]} if staff else summary


def record(db, no, *, owner=None, lock=False):
    row = db.execute(
        SUMMARY
        + """
        , a.reason_enc,a.decision_note_enc,a.inspection_note_enc,a.inspection_result,a.disposition,a.return_carrier,a.return_tracking,
        a.outbound_carrier,a.outbound_tracking,a.resolution_ref,a.reviewed_by,a.issue_resolution,a.deferred_recovery,
        o.id AS order_id,o.customer_id,o.shopify_order_id,o.total_minor,o.tax_minor,
        o.subtotal_minor,o.refund_minor AS order_refund,o.group_no,o.shipping_address_enc,
        o.checkout_email_hash,o.checkout_email_enc,i.id AS item_id,i.piece_id,
        i.variant_id,i.shopify_line_id,i.paid_minor,
        replacement.order_no AS replacement_order_no, replacement.status AS replacement_status
        """
        + RECORDS
        + " AND a.aftersale_no=%s AND (%s::bigint IS NULL OR o.customer_id=%s)"
        + (" FOR UPDATE OF o,a" if lock else ""),
        (no, owner, owner),
    ).fetchone()
    if not row:
        raise ApiError("not_found")
    return row


def view(db, crypto, row, actor, scope, now):
    timeline = db.execute(
        "SELECT state,created_at FROM aftersale_events WHERE case_id=%s ORDER BY id",
        (row["id"],),
    ).fetchall()
    result = summarize(row, staff=scope == "staff") | {
        field: row[field]
        for field in (
            "disposition",
            "return_carrier",
            "return_tracking",
            "outbound_carrier",
            "outbound_tracking",
            "replacement_order_no",
            "replacement_status",
            "issue_resolution",
        )
    }
    result.update(
        reason=crypto.decrypt(
            "aftersale",
            "aftersales",
            "reason_enc",
            row["aftersale_no"],
            row["reason_enc"],
        ),
        events=[
            {"status": item["state"], "at": item["created_at"].isoformat()}
            for item in timeline
        ],
        evidence=media.grants(db, crypto, row["id"], actor, scope, now),
    )
    if scope == "staff":
        result["inspection"] = row["inspection_result"]
        if row["inspection_note_enc"]:
            result["inspection"] = result["inspection"] | {
                "note": crypto.decrypt(
                    "aftersale",
                    "aftersales",
                    "inspection_note_enc",
                    row["aftersale_no"],
                    row["inspection_note_enc"],
                )
            }
        result["customer_cases"] = db.execute(
            """
            SELECT count(*) AS total FROM aftersales a JOIN order_items i ON i.id=a.order_item_id
            JOIN orders o ON o.id=i.order_id WHERE o.customer_id=%s AND a.local_case AND a.deleted_at IS NULL
                AND a.created_at>=now()-interval '90 days'
            """,
            (row["customer_id"],),
        ).fetchone()["total"]
    if row["decision_note_enc"]:
        result["decision_note"] = crypto.decrypt(
            "aftersale",
            "aftersales",
            "decision_note_enc",
            row["aftersale_no"],
            row["decision_note_enc"],
        )
    return result
