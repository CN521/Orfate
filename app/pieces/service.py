from app.core.errors import ApiError
from app.core.random_codes import piece_code_hash
from app.core.reading_crypto import configured_crypto
from app.orders import packing
from app.pieces.cards import lookup_key


def retire_returned_piece(db, piece, card, status, staff):
    db.execute(
        "UPDATE piece_cards SET status='revoked',version=version+1,updated_at=now() WHERE id=%s",
        (card,),
    )
    db.execute(
        """
        UPDATE holdings SET ended_at=GREATEST(now(),started_at),updated_at=now(),version=version+1
        WHERE piece_id=%s AND ended_at IS NULL
        """,
        (piece,),
    )
    db.execute(
        "UPDATE pieces SET status=%s,current_card_id=NULL,updated_at=now(),version=version+1 WHERE id=%s",
        (status, piece),
    )
    db.execute(
        """
        UPDATE piece_photos SET deleted_at=now(),deleted_by=%s,updated_at=now(),version=version+1
        WHERE piece_id=%s AND shipment_id IS NULL AND deleted_at IS NULL
        """,
        (staff, piece),
    )


def customer_service(db, piece_id, body, staff):
    order = packing.order(db, body.order_no, lock=True)
    piece = db.execute(
        """
        SELECT p.id,p.version,p.status,c.id AS card_id,c.shipment_id
        FROM pieces p JOIN piece_cards c ON c.id=p.current_card_id AND c.piece_id=p.id
        JOIN shipments s ON s.id=c.shipment_id AND s.order_id=%s AND s.local_packing AND s.deleted_at IS NULL
        JOIN order_items i ON i.order_id=s.order_id AND i.piece_id=p.id AND i.deleted_at IS NULL
        WHERE p.id=%s AND p.deleted_at IS NULL AND p.status IN ('sold','held','released')
            AND c.status='active' AND c.deleted_at IS NULL AND s.shipped_at IS NOT NULL
        FOR UPDATE OF p
        """,
        (order["id"], piece_id),
    ).fetchone()
    if not piece:
        raise ApiError("not_found")
    if piece["version"] != body.version:
        raise ApiError("operation_conflict")
    if (
        body.action != "reissue"
        and db.execute(
            """
        SELECT 1 FROM aftersales a JOIN order_items i ON i.id=a.order_item_id
        WHERE i.order_id=%s AND i.piece_id=%s AND a.local_case AND a.deleted_at IS NULL
            AND a.status NOT IN ('complete','rejected')
        """,
            (order["id"], piece_id),
        ).fetchone()
    ):
        raise ApiError("aftersale_duplicate")
    issued = None
    changes = [("pieces", piece_id, "card_service", None, body.action)]
    if body.action != "repair":
        changes.append(("piece_cards", piece["card_id"], "status", "active", "revoked"))
        if body.action == "reissue":
            db.execute(
                "UPDATE piece_cards SET status='revoked',version=version+1,updated_at=now() WHERE id=%s",
                (piece["card_id"],),
            )
            issued = packing.stock_cards(db, 1, staff)[0]
            digest = piece_code_hash(lookup_key(), issued["code"])
            value = configured_crypto().encrypt(
                "piece_card", "piece_cards", "code_enc", digest.hex(), issued["code"]
            )
            card = db.execute(
                """
                INSERT INTO piece_cards(piece_id,code_hash,code_enc,status,bound_at,bound_by,shipment_id)
                VALUES (%s,%s,%s,'active',now(),%s,%s) RETURNING id
                """,
                (piece_id, digest, value, staff, piece["shipment_id"]),
            ).fetchone()["id"]
            db.execute(
                "UPDATE pieces SET current_card_id=%s,updated_at=now(),version=version+1 WHERE id=%s",
                (card, piece_id),
            )
        else:
            status = "allocated" if body.resellable else "returned"
            retire_returned_piece(db, piece_id, piece["card_id"], status, staff)
            changes.append(("pieces", piece_id, "status", piece["status"], status))
    packing.audit(
        db, staff, body.action, changes, reason=body.reason, kind="piece_card"
    )
    return issued
