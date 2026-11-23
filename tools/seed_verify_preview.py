"""Prepare a synthetic piece, card and private JPEG in a local preview database."""

import base64
import hashlib
import hmac
import os
from io import BytesIO
from pathlib import Path
from uuid import uuid4

import psycopg
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from PIL import Image
from psycopg.conninfo import conninfo_to_dict
from psycopg.types.json import Jsonb

from app.core.random_codes import format_code, generate_code, piece_code_hash

PIECE_NUMBER = "DEMO-00000001"


def synthetic_piece(
    connection, directory, key, *, piece_number=PIECE_NUMBER, held=False
):
    ref = uuid4().hex
    gid = f"gid://shopify/Product/{ref}"
    connection.execute(
        "INSERT INTO shopify_mirror_products(shopify_id,payload,fetched_at) VALUES (%s,%s,now())",
        (
            gid,
            Jsonb(
                {
                    "title": "Preview Stone Piece",
                    "status": "ACTIVE",
                    "handle": "stone-study",
                }
            ),
        ),
    )
    product = connection.execute(
        """
        INSERT INTO products(product_code,shopify_product_id,attributeless,published)
        VALUES (%s,%s,true,false) RETURNING id
        """,
        (f"VERIFY-{ref}", gid),
    ).fetchone()[0]
    batch = connection.execute(
        """
        INSERT INTO product_batches(batch_no,product_id,quantity,stocked_at)
        VALUES (%s,%s,1,now()) RETURNING id
        """,
        (ref, product),
    ).fetchone()[0]
    piece = connection.execute(
        """
        INSERT INTO pieces(piece_no,product_id,product_batch_id,status)
        VALUES (%s,%s,%s,%s) RETURNING id
        """,
        (piece_number, product, batch, "held" if held else "sold"),
    ).fetchone()[0]
    order = connection.execute(
        """
        INSERT INTO orders(order_no,group_no,type,status,subtotal_minor,shipping_minor,
                           discount_minor,tax_minor,total_minor,currency)
        VALUES (%s,%s,'normal','shipped',0,0,0,0,0,'USD') RETURNING id
        """,
        (ref, ref),
    ).fetchone()[0]
    connection.execute(
        "INSERT INTO order_items(order_id,piece_id,is_gift) VALUES (%s,%s,false)",
        (order, piece),
    )
    shipment = connection.execute(
        "INSERT INTO shipments(order_id,shipped_at) VALUES (%s,now()) RETURNING id",
        (order,),
    ).fetchone()[0]

    if held:
        owner = connection.execute(
            "INSERT INTO customers(orfate_customer_id,status) VALUES (%s,'active') RETURNING id",
            (ref,),
        ).fetchone()[0]
        connection.execute(
            "INSERT INTO holdings(piece_id,owner_customer_id,source,started_at) VALUES (%s,%s,'claim',now())",
            (piece, owner),
        )

    code = format_code(generate_code(12))
    nonce = os.urandom(12)
    cipher = AESGCM(hmac.digest(key, b"orfate:synthetic-card:v1", "sha256"))
    encrypted = nonce + cipher.encrypt(nonce, code.encode(), ref.encode())
    card = connection.execute(
        """
        INSERT INTO piece_cards(piece_id,code_hash,code_enc,status,bound_at,shipment_id)
        VALUES (%s,%s,%s,'active',now(),%s) RETURNING id
        """,
        (piece, piece_code_hash(key, code), encrypted, shipment),
    ).fetchone()[0]
    connection.execute(
        "UPDATE pieces SET current_card_id=%s WHERE id=%s", (card, piece)
    )
    data = BytesIO()
    Image.new("RGB", (320, 400), "#bdb0a0").save(data, format="JPEG")
    content = data.getvalue()
    object_path = f"intake/piece-photos/{uuid4()}/{uuid4()}.jpg"
    file = Path(directory) / object_path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(content)
    media = connection.execute(
        """
        INSERT INTO media_files(object_path,type,record_type,record_id,visibility,checksum)
        VALUES (%s,'piece_photo','piece',%s,'private',%s) RETURNING id
        """,
        (object_path, piece, hashlib.sha256(content).hexdigest()),
    ).fetchone()[0]
    connection.execute(
        "INSERT INTO piece_photos(piece_id,shipment_id,file_id,taken_at) VALUES (%s,%s,%s,now())",
        (piece, shipment, media),
    )
    return {
        "piece_no": piece_number,
        "code": code,
        "piece": piece,
        "card": card,
        "shipment": shipment,
        "order": order,
        "media": media,
        "photo_bytes": content,
    }


def seed(dsn, directory, key):
    fields = conninfo_to_dict(dsn)
    local = {"127.0.0.1", "localhost", "::1"}
    if (
        fields.get("host") not in local
        or fields.get("hostaddr", fields.get("host")) not in local
    ):
        raise ValueError("Use a local preview database")
    with psycopg.connect(dsn) as connection:
        connection.execute(
            "SELECT pg_advisory_xact_lock(hashtext('orfate.verify.preview'))"
        )
        number = next_preview_number(connection)
        return synthetic_piece(connection, directory, key, piece_number=number)


def next_preview_number(connection):
    latest = connection.execute(
        "SELECT COALESCE(max(piece_no),'DEMO-00000000') FROM pieces WHERE piece_no ~ '^DEMO-[0-9]{8}$'"
    ).fetchone()[0]
    return f"DEMO-{int(latest[5:]) + 1:08d}"


if __name__ == "__main__":
    fixture = seed(
        os.environ["ORFATE_PREVIEW_CATALOG_DATABASE_URL"],
        os.environ["ORFATE_INTAKE_STAGING_DIR"],
        base64.b64decode(os.environ["ORFATE_LOCAL_PIECE_LOOKUP_KEY"], validate=True),
    )
    print(f"Preview piece number: {fixture['piece_no']}")
    print(f"Preview card code: {fixture['code']}")
