import base64
import hmac
import os
import secrets
import time
from urllib.parse import urlencode
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.conninfo import conninfo_to_dict

from app.storefront import app

BIRTH = {
    "year": 1990,
    "month": 6,
    "day": 12,
    "time_precision": "exact",
    "hour": 12,
    "minute": 10,
    "place_id": "us-new-york",
    "gender": "female",
}
SHOP = "orfate-fixture.myshopify.com"
SECRET = b"test-reading-fixture"


class Engine:
    def run(self, function, *args):
        return function(*args)


@pytest.fixture
def readings(database, monkeypatch):
    redis_port = os.environ.get("ORFATE_TEST_REDIS_PORT")
    if not redis_port:
        pytest.skip("Requires temporary Redis")
    config = conninfo_to_dict(database)
    url = f"postgresql://role_storefront@127.0.0.1:{config['port']}/{config['dbname']}"
    for key, value in {
        "ORFATE_STOREFRONT_DATABASE_URL": url,
        "ORFATE_STOREFRONT_ACCOUNTS_ENABLED": "true",
        "ORFATE_STOREFRONT_READINGS_ENABLED": "true",
        "ORFATE_SHOPIFY_SHOP_DOMAIN": SHOP,
        "ORFATE_SHOPIFY_APP_PROXY_SECRET": SECRET.decode(),
        "ORFATE_LOCAL_READING_KEY": base64.b64encode(secrets.token_bytes(32)).decode(),
        "ORFATE_CELERY_BROKER_URL": f"redis://127.0.0.1:{redis_port}/0",
    }.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(app.state, "algorithm_pool", Engine(), raising=False)
    client = TestClient(app)

    def call(
        path, *, values=None, customer="", key=None, method=None, code=None, **params
    ):
        fields = dict(
            params,
            timestamp=str(int(time.time())),
            shop=SHOP,
            logged_in_customer_id=customer,
            path_prefix="/apps/orfate",
        )
        signature = "".join(f"{name}={value}" for name, value in sorted(fields.items()))
        fields["signature"] = hmac.digest(SECRET, signature.encode(), "sha256").hex()
        headers = {"Idempotency-Key": key or uuid4().hex}
        if code:
            headers["X-Orfate-Guest-Code"] = code
        return client.request(
            method or ("GET" if values is None else "POST"),
            f"/proxy/v1{path}?{urlencode(fields)}",
            json=values,
            headers=headers,
        )

    return call


def onboard(readings):
    customer = str(uuid4().int)
    result = readings(
        "/me",
        method="PATCH",
        values={"display_name": "Tester", "handle": uuid4().hex[:18]},
        customer=customer,
    )
    assert result.status_code == 200, result.json()
    return customer


def test_guest_lookup_claim_and_projection(readings, database):
    assert (
        readings("/places", q="NYC", country="US").json()["places"][0]["id"]
        == "us-new-york"
    )
    assert (
        readings("/places", country="CN", parent="cn-beijing").json()["places"][0]["id"]
        == "cn-beijing-dongcheng"
    )
    assert (
        readings(
            "/readings", values={"birth": BIRTH | {"time_precision": "unknown"}}
        ).json()["error"]["code"]
        == "time_unknown"
    )
    body = {"birth": BIRTH}
    first = readings("/readings", values=body, key="sample")
    assert first.status_code == 200, first.json()
    data = first.json()
    assert readings("/readings", values=body, key="sample").json() == data
    assert set(data["reading"]) == {
        "chart",
        "chart_composition",
        "mode",
        "no_recommendation",
        "judgement",
        "natal_demand",
        "current_demand",
    }
    assert set(data["reading"]["judgement"]) == {"tiers_display"}
    code, reading_id = data["guest_code"], data["reading_id"]
    assert len(code.split("-")) == 4
    path = f"/readings/{reading_id}"
    assert readings(path).status_code == 404
    assert readings(path, code=code.lower()).json()["reading"] == data["reading"]
    with psycopg.connect(database, user="postgres") as connection:
        digest, cipher, result = connection.execute(
            """
            SELECT g.reading_no_hash, g.birth_enc, r.result_enc FROM guest_readings g
            JOIN readings r ON r.id=g.reading_id WHERE r.public_id=%s
        """,
            (reading_id,),
        ).fetchone()
        assert code.encode() not in digest
        assert b"us-new-york" not in cipher
        assert b"tiers_exclusion" not in result
    customer = onboard(readings)
    claim = readings("/readings/claim", values={"guest_code": code}, customer=customer)
    assert claim.status_code == 200, claim.json()
    assert claim.json()["recalc_remaining"] == 3
    assert readings(path, code=code).status_code == 404
    assert readings(path, customer=customer).status_code == 200
    assert readings(path, customer=onboard(readings)).status_code == 404
    assert (
        readings(
            "/readings/claim", values={"guest_code": code}, customer=customer
        ).status_code
        == 404
    )


def test_duplicates_recalculation_and_link_guard(readings, database):
    customer = onboard(readings)
    body = {
        "birth": BIRTH,
        "subject": "other",
        "name": "Sam",
        "relation": "Friend",
        "authorized": True,
    }
    first = readings("/readings", values=body, customer=customer)
    assert first.status_code == 200, first.json()
    data = first.json()
    profile = data["profile_id"]
    duplicate = readings("/readings", values=body, customer=customer)
    assert duplicate.json()["error"]["details"] == {
        "profiles": [profile],
        "can_create": True,
    }
    opened = readings(
        "/readings",
        values=body | {"duplicate_action": "view", "profile_id": profile},
        customer=customer,
    )
    assert opened.json()["reading_id"] == data["reading_id"]
    path = f"/profiles/{profile}/recalc"
    assert readings(path, customer=customer).json() == {
        "birth": BIRTH,
        "recalc_remaining": 3,
    }
    assert (
        readings(path, values=BIRTH, customer=customer).json()["status"]
        == "recalc_no_change"
    )
    changed = BIRTH | {"time_precision": "hour", "minute": None, "gender": None}
    result = readings(path, values=changed, customer=customer).json()
    assert result["recalc_remaining"] == 2
    assert result["reading"]["current_demand"] is None
    for hour in (13, 14):
        assert (
            readings(
                path, values=changed | {"hour": hour}, customer=customer
            ).status_code
            == 200
        )
    assert (
        readings(path, customer=customer).json()["error"]["code"]
        == "recalc_limit_reached"
    )
    assert (
        readings(path, values=changed | {"hour": 14}, customer=customer).json()[
            "status"
        ]
        == "recalc_no_change"
    )
    with psycopg.connect(database, user="postgres") as connection:
        connection.execute(
            "UPDATE profiles SET source='linked' WHERE profile_no=%s", (profile,)
        )
    assert (
        readings(path, values=BIRTH, customer=customer).json()["error"]["code"]
        == "profile_linked"
    )


def test_guest_rate_and_retention(readings, database):
    retained = [readings("/readings", values={"birth": BIRTH}) for _ in range(3)]
    assert all(item.status_code == 200 for item in retained)
    assert (
        readings("/readings", values={"birth": BIRTH}).json()["error"]["code"]
        == "rate_limited"
    )
    result = retained[0].json()
    with psycopg.connect(database, user="postgres") as connection:
        connection.execute(
            """
            UPDATE guest_readings SET expires_at=now() - interval '1 day'
            WHERE reading_id=(SELECT id FROM readings WHERE public_id=%s)
        """,
            (result["reading_id"],),
        )
    assert (
        readings(
            f"/readings/{result['reading_id']}", code=result["guest_code"]
        ).status_code
        == 404
    )
    with psycopg.connect(database, user="role_worker") as connection:
        connection.execute("SELECT public.purge_expired_readings()")
    with psycopg.connect(database, user="postgres") as connection:
        assert (
            connection.execute(
                "SELECT id FROM readings WHERE public_id=%s", (result["reading_id"],)
            ).fetchone()
            is None
        )
