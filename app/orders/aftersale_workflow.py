from psycopg import sql
from psycopg.types.json import Jsonb

from app.core.errors import ApiError
from app.orders import aftersale_inventory as inventory
from app.orders import aftersales, packing
from app.orders.aftersale_inputs import Recovered
from app.orders.lifecycle import managed_order
from app.shopify import refund_intents
from app.shopify.aftersale import LocalAfterSaleTransport

ALLOWED = {
    "approve": {"submitted"},
    "reject": {"submitted"},
    "label": {"approved"},
    "receive": {"awaiting_return"},
    "inspect": {"received"},
    "dispose": {"inspected"},
    "complete": {"disposed", "replacement_pending"},
    "resolve_shipping": {"approved"},
}


def refundable(db, row):
    net = row["paid_minor"]
    if net is None:
        raise ApiError("aftersale_unavailable")
    cohort = db.execute(
        """
        SELECT COALESCE(sum(paid_minor),0) AS subtotal,
          COALESCE(sum(paid_minor) FILTER(WHERE id<%s),0) AS prior
        FROM order_items WHERE order_id=%s AND deleted_at IS NULL
        """,
        (row["item_id"], row["order_id"]),
    ).fetchone()
    subtotal, prior = int(cohort["subtotal"]), int(cohort["prior"])
    tax = (
        row["tax_minor"] * (prior + net) // subtotal
        - row["tax_minor"] * prior // subtotal
        if subtotal
        else 0
    )
    amount = net + tax
    if amount < 0 or amount > row["total_minor"] - row["order_refund"]:
        raise ApiError("aftersale_unavailable")
    return amount


def refund(db, row, staff, now, managed):
    amount = refundable(db, row)
    limit = aftersales.setting(
        "ORFATE_LOCAL_AFTERSALE_REFUND_REVIEW_MINOR", 20000, 0, 10**9
    )
    if amount > limit and row["reviewed_by"] == staff:
        raise ApiError("aftersale_second_review")
    if not amount:
        return {}
    if managed:
        if not refund_intents.enabled():
            raise ApiError("service_paused")
        item = db.execute(
            """
            SELECT v.shopify_variant_id,(SELECT count(*) FROM order_items p WHERE p.order_id=i.order_id AND p.id<=i.id) AS unit_no
            FROM order_items i JOIN variants v ON v.id=i.variant_id WHERE i.id=%s AND i.deleted_at IS NULL
        """,
            (row["item_id"],),
        ).fetchone()
        if not item or not item["shopify_variant_id"]:
            raise ApiError("aftersale_unavailable")
        try:
            refund_intents.enqueue_intent(
                db,
                row["order_id"],
                row["aftersale_no"],
                amount,
                shop=managed["shop"],
                line_id=row["shopify_line_id"],
                purpose="aftersale",
                case_id=row["id"],
                staff_id=staff,
                unit_no=item["unit_no"],
                variant_gid=item["shopify_variant_id"],
            )
        except ValueError as error:
            raise ApiError("aftersale_unavailable") from error
        return {"status": "refund_pending"}
    item = row["shopify_line_id"] or f"gid://shopify/LineItem/{row['item_id']}"
    try:
        reference = LocalAfterSaleTransport().refund(
            row["aftersale_no"],
            row["shopify_order_id"],
            item,
            row["currency"],
            amount,
        )
    except ValueError as error:
        raise ApiError("service_paused") from error
    if not reference:
        raise ApiError("service_paused")
    db.execute(
        """
        UPDATE orders SET refund_minor=refund_minor+%s,refund_reference=%s,refund_at=%s,
            version=version+1,updated_at=%s WHERE id=%s
        """,
        (amount, reference, now, now, row["order_id"]),
    )
    return {"refund_minor": amount, "resolution_ref": reference}


def track(body):
    if not body.carrier or not body.tracking:
        raise ApiError("validation_failed", {"fields": ["carrier", "tracking"]})
    return {"outbound_carrier": body.carrier, "outbound_tracking": body.tracking}


def process(db, crypto, row, staff, body, now):
    if row["version"] != body.version:
        raise ApiError("operation_conflict")
    action = body.action
    current = row["status"]
    repair = row["type"] == "repair"
    managed = managed_order(db, row["order_id"])
    if current not in ALLOWED[action] and not (
        repair and action == "complete" and current == "inspected"
    ):
        raise ApiError("aftersale_transition_invalid")
    fields = {}
    changes = []
    if action == "approve":
        fields = {"status": "approved", "reviewed_by": staff}
    elif action == "reject":
        if not body.note:
            raise ApiError("reason_required")
        fields = {"status": "rejected"}
    elif action == "label":
        if bool(body.carrier) != bool(body.tracking):
            raise ApiError("validation_failed", {"fields": ["carrier", "tracking"]})
        fields = {
            "status": "awaiting_return",
            "return_carrier": body.carrier or "Local return",
            "return_tracking": body.tracking
            or "LOCAL-RETURN-" + row["aftersale_no"][-12:],
        }
    elif action == "receive":
        fields = {"status": "received"}
    elif action == "inspect":
        if not body.note:
            raise ApiError("reason_required")
        fields = {
            "status": "inspected",
            "inspection_result": Jsonb({"repaired": body.repaired}),
            "inspection_note_enc": crypto.encrypt(
                "aftersale",
                "aftersales",
                "inspection_note_enc",
                row["aftersale_no"],
                body.note,
            ),
        }
    elif action == "dispose":
        disposition = body.disposition
        if (
            repair
            or not disposition
            or (
                disposition == "repaired_resellable"
                and not (row["inspection_result"] or {}).get("repaired")
            )
            or ((disposition == "dismantle") != bool(body.recovered))
            or len({line.batch_id for line in body.recovered}) != len(body.recovered)
        ):
            raise ApiError("aftersale_disposition_invalid")
        fields = {"status": "disposed", "disposition": disposition}
        if managed:
            inventory.returned_piece(db, row)
            fields["deferred_recovery"] = Jsonb(
                [batch.model_dump(mode="json") for batch in body.recovered]
            )
        else:
            changes = inventory.dispose(db, row, staff, disposition, body.recovered)
    elif action == "resolve_shipping":
        if (
            row["type"] != "shipping_issue"
            or not body.shipping_resolution
            or not body.note
        ):
            raise ApiError("aftersale_transition_invalid")
        fields = {"status": "complete", "issue_resolution": body.shipping_resolution}
        if body.shipping_resolution == "refund":
            fields.update(refund(db, row, staff, now, managed))
            if fields["status"] != "refund_pending":
                changes = inventory.dispose(db, row, staff, "writeoff", [])
            fields["disposition"] = "writeoff"
    elif repair:
        inventory.returned_piece(db, row)
        fields = {"status": "complete", **track(body)}
    elif row["type"] == "exchange":
        if current == "disposed":
            fields = {
                "status": "replacement_pending",
                "replacement_order_id": inventory.replacement(db, crypto, row, now),
            }
        else:
            shipment = db.execute(
                """
                SELECT s.carrier,s.tracking_no FROM shipments s JOIN orders o ON o.id=s.order_id
                WHERE o.order_no=%s AND o.deleted_at IS NULL AND s.local_packing AND s.deleted_at IS NULL
                    AND s.shipped_at IS NOT NULL
                """,
                (row["replacement_order_no"],),
            ).fetchone()
            if not shipment:
                raise ApiError("aftersale_replacement_pending")
            fields = {
                "status": "complete",
                "outbound_carrier": shipment["carrier"],
                "outbound_tracking": shipment["tracking_no"],
            }
    else:
        fields = {"status": "complete", **refund(db, row, staff, now, managed)}
        if managed and fields["status"] == "complete":
            batches = [
                Recovered.model_validate(value)
                for value in (row["deferred_recovery"] or [])
            ]
            changes = inventory.dispose(db, row, staff, row["disposition"], batches)
            fields["deferred_recovery"] = None
    if action in {"reject", "resolve_shipping"}:
        fields["decision_note_enc"] = crypto.encrypt(
            "aftersale",
            "aftersales",
            "decision_note_enc",
            row["aftersale_no"],
            body.note,
        )
    db.execute(
        sql.SQL(
            "UPDATE aftersales SET {},version=version+1,updated_at=%s WHERE id=%s"
        ).format(
            sql.SQL(",").join(
                sql.SQL("{}=%s").format(sql.Identifier(key)) for key in fields
            )
        ),
        (*fields.values(), now, row["id"]),
    )
    aftersales.event(db, row["id"], fields["status"])
    changes.insert(0, ("aftersales", row["id"], "status", current, fields["status"]))
    for field in ("refund_minor", "disposition", "replacement_order_id"):
        if field in fields:
            changes.append(("aftersales", row["id"], field, None, fields[field]))
    packing.audit(
        db, staff, action, changes, reason="after-sales decision", kind="aftersales"
    )
