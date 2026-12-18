import os
from datetime import timedelta
from uuid import uuid4

from psycopg.types.json import Jsonb

from app.core.errors import ApiError
from app.core.logging import audit_value
from app.core.random_codes import format_code, generate_code, piece_code_hash
from app.core.reading_crypto import configured_crypto
from app.core.trace import append_event
from app.orders.lifecycle import managed_order
from app.pieces.cards import lookup_key, scanned_card, verify_link
from app.pieces.photos import RETAINED_PHOTOS
from app.shopify import fulfillment_intents
from app.shopify.fulfillment import LocalFulfillmentTransport


def audit(db, staff, step, changes, *, reason="shipment packing", kind="packing"):
    operation = uuid4().hex
    db.execute(
        "INSERT INTO operations(operation_no,actor_type,actor_id,type,status) VALUES (%s,'staff',%s,%s,'active')",
        (operation, staff, kind + "." + step),
    )
    objects = []
    for table, item, field, before, after in changes:
        row = db.execute(
            """INSERT INTO change_history(occurred_at,actor_type,actor_id,table_name,record_id,
                                       field_name,old_value,new_value,reason,operation_no)
            VALUES (now(),'staff',%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
            (
                staff,
                table,
                item,
                field,
                Jsonb(audit_value(before, field)),
                Jsonb(audit_value(after, field)),
                audit_value(reason),
                operation,
            ),
        ).fetchone()
        objects.append(
            (table, item, field, row["id"] if isinstance(row, dict) else row[0])
        )
    append_event(
        db, "staff", staff, kind + "." + step, operation_no=operation, objects=objects
    )


def order(db, no, *, lock=False):
    row = db.execute(
        """
        SELECT * FROM orders WHERE order_no=%s AND type='normal' AND local_checkout AND deleted_at IS NULL
        """
        + (" FOR UPDATE" if lock else ""),
        (no,),
    ).fetchone()
    if row is None:
        raise ApiError("not_found")
    return row


def shipment(db, order_id):
    return db.execute(
        "SELECT * FROM shipments WHERE order_id=%s AND local_packing AND deleted_at IS NULL",
        (order_id,),
    ).fetchone()


def begin(db, current, staff):
    if current["paid_cancel_pending"] or fulfillment_intents.outstanding(
        db, current["id"]
    ):
        raise ApiError("packing_order_unavailable")
    staged = shipment(db, current["id"])
    if staged:
        return staged
    if current["status"] != "paid" or not current["shopify_order_id"]:
        raise ApiError("packing_order_unavailable")
    staged = db.execute(
        "INSERT INTO shipments(order_id,local_packing) VALUES (%s,true) RETURNING *",
        (current["id"],),
    ).fetchone()
    audit(
        db,
        staff,
        "begin",
        [("shipments", staged["id"], "order_id", None, current["id"])],
    )
    return staged


def active_shipment(db, current):
    staged = shipment(db, current["id"])
    if (
        current["status"] != "paid"
        or current["paid_cancel_pending"]
        or fulfillment_intents.outstanding(db, current["id"])
        or not staged
        or staged["shipped_at"] is not None
    ):
        raise ApiError("packing_order_unavailable")
    return staged


def pick(db, current, number, staff):
    staged = active_shipment(db, current)
    piece = db.execute(
        """
        SELECT p.id,p.status,p.current_card_id,b.variant_id
        FROM pieces p JOIN product_batches b ON b.id=p.product_batch_id
        WHERE p.piece_no=%s AND p.deleted_at IS NULL AND b.deleted_at IS NULL
          AND b.product_id=p.product_id
        FOR UPDATE OF p
        """,
        (number,),
    ).fetchone()
    if not piece:
        raise ApiError("packing_piece_mismatch")
    previous = db.execute(
        "SELECT shipment_id FROM shipment_picks WHERE piece_id=%s", (piece["id"],)
    ).fetchone()
    if previous is not None and previous["shipment_id"] == staged["id"]:
        return
    if previous or piece["status"] != "allocated" or piece["current_card_id"]:
        raise ApiError("packing_piece_unavailable")

    line = db.execute(
        """
        SELECT i.id FROM order_items i LEFT JOIN shipment_picks x ON x.order_item_id=i.id
        WHERE i.order_id=%s AND i.variant_id=%s AND i.deleted_at IS NULL AND i.piece_id IS NULL
          AND NOT EXISTS (
              SELECT 1 FROM aftersales a JOIN order_items original ON original.id=a.order_item_id
              WHERE a.replacement_order_id=i.order_id AND a.local_case AND original.piece_id=%s
          )
          AND x.order_item_id IS NULL ORDER BY i.id LIMIT 1
        """,
        (current["id"], piece["variant_id"], piece["id"]),
    ).fetchone()
    if not line:
        raise ApiError("packing_piece_mismatch")
    db.execute(
        "INSERT INTO shipment_picks(order_item_id,shipment_id,piece_id,picked_by) VALUES (%s,%s,%s,%s)",
        (line["id"], staged["id"], piece["id"], staff),
    )
    audit(
        db,
        staff,
        "pick",
        [("shipments", staged["id"], "picked_piece_id", None, piece["id"])],
    )


def stock_cards(db, count, staff):
    key = lookup_key()
    link = verify_link()
    issued = []
    for _ in range(count * 3):
        code = format_code(generate_code(12))
        digest = piece_code_hash(key, code)
        entry = db.execute(
            """
            INSERT INTO issued_piece_codes(code_hash,issued_by)
            SELECT %s,%s WHERE NOT EXISTS (SELECT 1 FROM piece_cards WHERE code_hash=%s)
            ON CONFLICT DO NOTHING RETURNING issued_at
            """,
            (digest, staff, digest),
        ).fetchone()
        if entry:
            issued.append({"code": code, "qr": f"{link}#code={code}"})
        if len(issued) == count:
            return issued
    raise ApiError("service_paused")


def picked_piece(db, staged, number):
    piece = db.execute(
        """
        SELECT p.id,p.status,p.current_card_id FROM pieces p
        JOIN shipment_picks x ON x.piece_id=p.id
        WHERE x.shipment_id=%s AND p.piece_no=%s AND p.deleted_at IS NULL
        FOR UPDATE OF p
        """,
        (staged["id"], number),
    ).fetchone()
    if not piece:
        raise ApiError("packing_piece_mismatch")
    return piece


def pending_photos(db, piece):
    return db.execute(
        "SELECT ph.id "
        + RETAINED_PHOTOS
        + " AND ph.piece_id=%s AND ph.shipment_id IS NULL ORDER BY ph.id",
        (piece,),
    ).fetchall()


def bind(db, current, number, raw_code, staff):
    staged = active_shipment(db, current)
    piece = picked_piece(db, staged, number)
    code = scanned_card(raw_code)
    digest = piece_code_hash(lookup_key(), code)
    if piece["current_card_id"]:
        previous = db.execute(
            """
            SELECT 1 FROM piece_cards WHERE id=%s AND shipment_id=%s AND code_hash=%s
              AND status='active' AND deleted_at IS NULL
            """,
            (piece["current_card_id"], staged["id"], digest),
        ).fetchone()
        if previous and piece["status"] == "card_bound":
            return
        raise ApiError("packing_piece_unavailable")
    if piece["status"] != "allocated":
        raise ApiError("packing_piece_unavailable")
    if not pending_photos(db, piece["id"]):
        raise ApiError("packing_photo_required")
    if (
        db.execute(
            "SELECT 1 FROM issued_piece_codes WHERE code_hash=%s", (digest,)
        ).fetchone()
        is None
    ):
        raise ApiError("packing_card_unissued")
    encrypted = configured_crypto().encrypt(
        "piece_card", "piece_cards", "code_enc", digest.hex(), code
    )
    row = db.execute(
        """
        INSERT INTO piece_cards(piece_id,code_hash,code_enc,status,bound_at,bound_by,shipment_id)
        VALUES (%s,%s,%s,'active',now(),%s,%s) ON CONFLICT (code_hash) DO NOTHING RETURNING id
        """,
        (piece["id"], digest, encrypted, staff, staged["id"]),
    ).fetchone()
    if row is None:
        raise ApiError("packing_card_used")
    db.execute(
        "UPDATE pieces SET status='card_bound',current_card_id=%s,version=version+1,updated_at=now() WHERE id=%s",
        (row["id"], piece["id"]),
    )
    audit(
        db,
        staff,
        "bind",
        [("pieces", piece["id"], "status", "allocated", "card_bound")],
    )


def remove_pick(db, current, number, staff):
    staged = active_shipment(db, current)
    piece = picked_piece(db, staged, number)
    changes = [("shipments", staged["id"], "picked_piece_id", piece["id"], None)]
    if piece["status"] == "card_bound":
        revoked = db.execute(
            """
            UPDATE piece_cards SET status='revoked',version=version+1,updated_at=now()
            WHERE id=%s AND shipment_id=%s AND status='active' AND deleted_at IS NULL
            """,
            (piece["current_card_id"], staged["id"]),
        ).rowcount
        if revoked != 1:
            raise ApiError("packing_piece_unavailable")
        db.execute(
            "UPDATE pieces SET status='allocated',current_card_id=NULL,version=version+1,updated_at=now() WHERE id=%s",
            (piece["id"],),
        )
        changes.append(("pieces", piece["id"], "status", "card_bound", "allocated"))
    db.execute(
        "DELETE FROM shipment_picks WHERE piece_id=%s AND shipment_id=%s",
        (piece["id"], staged["id"]),
    )
    audit(db, staff, "remove", changes)


def evidence_deadline(now, reference):
    if not reference:
        return None
    try:
        days = int(os.environ.get("ORFATE_LOCAL_PACKING_EVIDENCE_DAYS", "120"))
        if not 1 <= days <= 3650:
            raise ValueError
    except ValueError as error:
        raise ApiError("service_paused") from error
    return now + timedelta(days=days)


def dispatch_selection(db, current, staged):
    units = db.execute(
        """
        SELECT i.id,p.id AS piece_id,p.status,c.id AS card_id,v.shopify_variant_id AS variant,
            (SELECT count(*) FROM order_items numbered WHERE numbered.order_id=i.order_id AND numbered.id<=i.id) AS unit
        FROM order_items i JOIN shipment_picks x ON x.order_item_id=i.id AND x.shipment_id=%s
        JOIN variants v ON v.id=i.variant_id
        JOIN pieces p ON p.id=x.piece_id AND p.deleted_at IS NULL
        JOIN product_batches b ON b.id=p.product_batch_id AND b.variant_id=i.variant_id AND b.deleted_at IS NULL
        LEFT JOIN piece_cards c ON c.id=p.current_card_id AND c.piece_id=p.id
            AND c.shipment_id=x.shipment_id AND c.status='active' AND c.deleted_at IS NULL
        WHERE i.order_id=%s AND i.deleted_at IS NULL AND i.piece_id IS NULL
        ORDER BY p.id FOR UPDATE OF p,i
        """,
        (staged["id"], current["id"]),
    ).fetchall()
    expected = db.execute(
        "SELECT count(*) FROM order_items WHERE order_id=%s AND deleted_at IS NULL",
        (current["id"],),
    ).fetchone()["count"]
    if (
        not units
        or len(units) != expected
        or any(
            unit["status"] != "card_bound" or unit["card_id"] is None for unit in units
        )
    ):
        raise ApiError("packing_incomplete")
    photos = []
    for unit in units:
        ready = pending_photos(db, unit["piece_id"])
        if not ready:
            raise ApiError("packing_photo_required")
        photos.extend(photo["id"] for photo in ready)
    return units, photos


def ship(db, current, staff, carrier, tracking, evidence, now):
    staged = shipment(db, current["id"])
    if staged and staged["shipped_at"]:
        if (staged["carrier"], staged["tracking_no"]) == (carrier, tracking):
            return
        raise ApiError("packing_order_unavailable")
    queued = fulfillment_intents.record(db, current["id"])
    if queued:
        request = queued["request"]
        if (request["carrier"], request["tracking"], request["evidence"]) == (
            carrier,
            tracking,
            evidence,
        ):
            return
        raise ApiError("packing_order_unavailable")
    staged = active_shipment(db, current)
    units, photos = dispatch_selection(db, current, staged)

    deadline = evidence_deadline(now, evidence)
    managed = managed_order(db, current["id"])
    if managed:
        fulfillment_intents.enqueue(
            db,
            current,
            staged["id"],
            staff,
            managed["shop"],
            {
                "carrier": carrier,
                "tracking": tracking,
                "evidence": evidence,
                "photos": photos,
                "items": units,
            },
        )
        return

    try:
        fulfillment = LocalFulfillmentTransport().create(
            staged["id"],
            current["shopify_order_id"],
            [unit["id"] for unit in units],
            carrier,
            tracking,
        )
    except ValueError as error:
        raise ApiError("service_paused") from error
    if not fulfillment:
        raise ApiError("service_paused")
    finish_dispatch(
        db,
        current,
        staged,
        units,
        photos,
        staff,
        carrier,
        tracking,
        evidence,
        deadline,
        fulfillment,
        now,
    )


def finish_dispatch(
    db,
    current,
    staged,
    units,
    photos,
    staff,
    carrier,
    tracking,
    evidence,
    deadline,
    fulfillment,
    now,
):
    with db.cursor() as write:
        write.executemany(
            "UPDATE order_items SET piece_id=%s,updated_at=%s,version=version+1 WHERE id=%s",
            [(unit["piece_id"], now, unit["id"]) for unit in units],
        )
    db.execute(
        "UPDATE piece_photos SET shipment_id=%s,updated_at=%s,version=version+1 WHERE id=ANY(%s)",
        (staged["id"], now, photos),
    )
    db.execute(
        "UPDATE pieces SET status='sold',updated_at=%s,version=version+1 WHERE id=ANY(%s)",
        (now, [unit["piece_id"] for unit in units]),
    )
    db.execute(
        """
        UPDATE shipments SET carrier=%s,tracking_no=%s,shipped_at=%s,shopify_fulfillment_id=%s,
          packing_evidence_ref=%s,packing_evidence_expires_at=%s,updated_at=%s,version=version+1 WHERE id=%s
        """,
        (carrier, tracking, now, fulfillment, evidence, deadline, now, staged["id"]),
    )
    db.execute(
        """
        UPDATE orders SET status='shipped',status_times=COALESCE(status_times,'{}')||jsonb_build_object('shipped',%s::timestamptz),
          updated_at=%s,version=version+1 WHERE id=%s
        """,
        (now, now, current["id"]),
    )
    db.execute("DELETE FROM shipment_picks WHERE shipment_id=%s", (staged["id"],))
    audit(
        db,
        staff,
        "ship",
        [
            ("orders", current["id"], "status", "paid", "shipped"),
            ("shipments", staged["id"], "shopify_fulfillment_id", None, fulfillment),
            ("shipments", staged["id"], "carrier", None, carrier),
            ("shipments", staged["id"], "tracking_no", None, tracking),
            *(
                ("pieces", unit["piece_id"], "status", "card_bound", "sold")
                for unit in units
            ),
        ],
    )
