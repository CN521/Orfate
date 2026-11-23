import base64
import secrets
from importlib import import_module
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import psycopg
import pytest
import test_reading_workflow as workflow
from psycopg.types.json import Jsonb

from app.core.random_codes import format_code, generate_code, piece_code_hash
from app.storefront.verification import decode_photo_grant, encrypt_photo_grant
from tools.seed_verify_preview import synthetic_piece

readings = workflow.readings


@pytest.fixture
def verification(database, readings, monkeypatch, tmp_path):
    key = secrets.token_bytes(32)
    monkeypatch.setenv("ORFATE_STOREFRONT_VERIFY_ENABLED", "true")
    monkeypatch.setenv("ORFATE_LOCAL_PIECE_LOOKUP_KEY", base64.b64encode(key).decode())
    monkeypatch.setenv("ORFATE_INTAKE_STAGING_DIR", str(tmp_path))
    monkeypatch.delenv("ORFATE_INTAKE_MEDIA_BUCKET", raising=False)
    monkeypatch.delenv("ORFATE_STOREFRONT_READINGS_ENABLED", raising=False)

    def make(number=None, *, held=False):
        number = number or f"TEST-{uuid4().int % 10**13:013d}"
        with psycopg.connect(database, user="postgres") as db:
            return synthetic_piece(db, tmp_path, key, piece_number=number, held=held)

    return key, make, readings


def ticket_from(result):
    return parse_qs(urlsplit(result["piece_photo"]).query)["ticket"][0]


def test_verification_reads_only_current_card_photos_and_ownership(
    verification, database
):
    key, make, call = verification
    unclaimed, held = make(), make(held=True)
    cover = "https://cdn.shopify.com/s/files/fixture/verify-cover.jpg"
    with psycopg.connect(database, user="postgres") as db:
        gid = db.execute(
            "SELECT pr.shopify_product_id FROM products pr JOIN pieces p ON p.product_id=pr.id WHERE p.id=%s",
            (unclaimed["piece"],),
        ).fetchone()[0]
        db.execute(
            "INSERT INTO shopify_mirror_images(shopify_id,payload,fetched_at) VALUES (%s,%s,now())",
            (uuid4().hex, Jsonb({"product_id": gid, "source_url": cover})),
        )

    def submit(piece, code=None):
        return call(
            "/verify",
            values={
                "piece_no": piece["piece_no"],
                "random_code": code or piece["code"],
            },
        )

    first = submit(
        unclaimed, unclaimed["code"].lower().replace("-", " ").replace("0", "o")
    )
    assert first.status_code == 200, first.json()
    result = first.json()
    assert set(result) == {"title", "product_image", "piece_photo", "status"}
    assert result["status"] == "claimable"
    assert result["title"] == "Preview Stone Piece"
    assert result["product_image"] == cover
    assert unclaimed["code"] not in first.text and "object_path" not in first.text
    assert submit(held).json()["status"] == "already_held"

    token = ticket_from(result)
    photo = call("/verify/photo", ticket=token)
    assert photo.content == unclaimed["photo_bytes"]
    assert photo.headers["content-type"] == "image/jpeg"
    assert photo.headers["cache-control"] == "private, no-store"
    invalid = ("A" if token[0] != "A" else "B") + token[1:]
    assert call("/verify/photo", ticket=invalid).status_code == 404

    new_code = format_code(generate_code(12))
    with psycopg.connect(database, user="postgres") as db:
        version = db.execute(
            "SELECT version FROM pieces WHERE id=%s", (unclaimed["piece"],)
        ).fetchone()[0]
        assert version == 1
        assert (
            db.execute(
                "SELECT 1 FROM holdings WHERE piece_id=%s", (unclaimed["piece"],)
            ).fetchone()
            is None
        )
        # The replacement shipment has no photo; the older shipment still has its original image.
        shipment = db.execute(
            "INSERT INTO shipments(order_id,shipped_at) VALUES (%s,now()) RETURNING id",
            (unclaimed["order"],),
        ).fetchone()[0]
        db.execute(
            "UPDATE piece_cards SET status='revoked' WHERE id=%s", (unclaimed["card"],)
        )
        card = db.execute(
            """
            INSERT INTO piece_cards(piece_id,code_hash,code_enc,status,bound_at,shipment_id)
            VALUES (%s,%s,%s,'active',now(),%s) RETURNING id
            """,
            (
                unclaimed["piece"],
                piece_code_hash(key, new_code),
                secrets.token_bytes(48),
                shipment,
            ),
        ).fetchone()[0]
        db.execute(
            "UPDATE pieces SET current_card_id=%s WHERE id=%s",
            (card, unclaimed["piece"]),
        )
    assert call("/verify/photo", ticket=token).status_code == 404
    assert submit(unclaimed).json()["error"]["code"] == "verify_failed"
    assert submit(unclaimed, new_code).json()["piece_photo"] is None
    with (
        psycopg.connect(database, user="role_storefront", autocommit=True) as db,
        pytest.raises(psycopg.errors.InsufficientPrivilege),
    ):
        db.execute("SELECT code_enc FROM piece_cards").fetchall()


def test_verification_lock_is_generic_and_ip_window_is_shared(
    verification, database, monkeypatch
):
    _, make, call = verification
    sample = make()
    monkeypatch.setenv("ORFATE_VERIFY_ALERT_MIN_ATTEMPTS", "3")
    monkeypatch.setenv("ORFATE_VERIFY_ALERT_FAILURE_PERCENT", "100")
    wrong = "0000-0000-0000" if sample["code"] != "0000-0000-0000" else "EVH0-5PBN-EEQ2"

    def check(number, code, customer=""):
        return call(
            "/verify",
            values={"piece_no": number, "random_code": code},
            customer=customer,
        )

    missing = check("ABSENT-00000001", wrong)
    mismatch = check(sample["piece_no"], wrong)
    assert missing.status_code == mismatch.status_code == 404
    assert missing.json() == mismatch.json()

    verification_module = import_module("app.storefront.verification")
    with monkeypatch.context() as invalid_checksum:

        def impossible(*_args):
            pytest.fail("An invalid checksum should never look up a card")

        invalid_checksum.setattr(verification_module, "active_card", impossible)
        bad = sample["code"][:-1] + ("A" if sample["code"][-1] != "A" else "B")
        assert check(sample["piece_no"], bad).json() == mismatch.json()

    for _ in range(3):
        assert (
            check(sample["piece_no"].replace("-", " – ").lower(), wrong).json()
            == mismatch.json()
        )
    assert (
        check(sample["piece_no"], sample["code"], customer="234").json()
        == mismatch.json()
    )
    for index in range(3):
        assert check(f"ABSENT-{index + 2:08d}", wrong).status_code == 404
    assert check("ABSENT-00000099", wrong, customer="901").status_code == 429
    with psycopg.connect(database, user="postgres") as db:
        alerts = db.execute(
            "SELECT count(*) FROM alerts WHERE type='storefront_verification_failures' AND status='open'"
        ).fetchone()[0]
        assert alerts == 1


def test_verification_photo_tickets_expire_and_are_key_scoped():
    from app.core.errors import ApiError

    key = secrets.token_bytes(32)
    token = encrypt_photo_grant(key, 17, 56, 91, 1_000)
    assert decode_photo_grant(key, token, 1_899) == (17, 56, 91)
    for key_to_check, time_to_check in [(key, 1_900), (secrets.token_bytes(32), 1_000)]:
        with pytest.raises(ApiError) as error:
            decode_photo_grant(key_to_check, token, time_to_check)
        assert error.value.code == "not_found"
