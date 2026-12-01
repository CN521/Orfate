import base64
import hmac
import os
import secrets
import time
from importlib import import_module
from urllib.parse import urlencode
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.conninfo import conninfo_to_dict
from psycopg.types.json import Jsonb

from app.reading_ai import workflow as interpretation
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
        "ORFATE_WORKER_DATABASE_URL": url.replace("role_storefront", "role_worker"),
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
        path,
        *,
        values=None,
        customer="",
        key=None,
        method=None,
        code=None,
        cart_token=None,
        **params,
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
        if cart_token:
            headers["X-Orfate-Cart-Token"] = cart_token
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
    with psycopg.connect(database, user="postgres", autocommit=True) as connection:
        count_rows = """
            SELECT (SELECT count(*) FROM guest_readings),
                   (SELECT count(*) FROM readings),
                   (SELECT count(*) FROM reading_requests)
        """
        before = connection.execute(count_rows).fetchone()
        first = readings("/readings", values=body, key="sample")
        assert first.status_code == 200, first.json()
        data = first.json()
        after_first = connection.execute(count_rows).fetchone()
        assert after_first == tuple(count + 1 for count in before)

        retry = readings("/readings", values=body, key="sample")
        assert retry.status_code == 200, retry.json()
        assert retry.json() == data
        assert connection.execute(count_rows).fetchone() == after_first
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


def test_guest_rate_and_retention(readings, database, monkeypatch):
    routes = import_module("app.storefront.readings")
    now = routes.now_utc()
    monkeypatch.setattr(routes, "now_utc", lambda: now)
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


def test_interpretation_stream_is_durable_and_private(readings, database, monkeypatch):
    monkeypatch.setenv("ORFATE_LOCAL_AI_ENABLED", "true")
    nudges = []
    monkeypatch.setattr(interpretation, "kick", lambda: nudges.append(True))
    payload = {
        "birth": BIRTH,
        "subject": "other",
        "name": "private-name-marker",
        "relation": "private-tag",
        "authorized": True,
    }
    result = readings("/readings", key="interpretation", values=payload).json()
    assert readings("/readings", key="interpretation", values=payload).json() == result
    assert nudges == [True]
    path = f"/readings/{result['reading_id']}/text"
    guest = result["guest_code"]
    assert readings(path).status_code == 404
    assert readings(path, code=guest).json() == {
        "status": "writing",
        "text": "",
        "next_after": 0,
        "reset": False,
        "generation": 1,
    }

    class Provider:
        async def generate(self, purpose, inputs, stream):
            assert purpose == "reading" and stream
            assert set(inputs) == {
                "pillars",
                "pillar_alternatives",
                "pattern",
                "basis",
                "tiers_display",
                "chart_composition",
                "natal_demand",
                "current_demand",
                "dayun",
                "liunian",
                "urgency",
                "robust",
                "language",
                "subject",
            }
            assert inputs["subject"] == "the other person"
            serialized = str(inputs)
            for private in (
                "private-name-marker",
                "private-tag",
                "1990-06-12",
                "birth_utc",
                "true_solar_time",
                "latitude",
                "tiers_exclusion",
                "custom_brief",
            ):
                assert private not in serialized
            yield "A" + chr(128512)
            partial = readings(path, code=guest, after=1, generation=1).json()
            assert partial == {
                "status": "writing",
                "text": chr(128512),
                "next_after": 2,
                "reset": False,
                "generation": 1,
            }
            yield "B"

    assert interpretation.run_one(provider_factory=lambda _: Provider())
    assert not interpretation.run_one()

    assert readings(path, code=guest, after=2, generation=1).json()["text"] == "B"
    assert readings(path, code=guest).json()["text"] == "A" + chr(128512) + "B"
    with psycopg.connect(database, user="role_worker") as connection:
        outcomes = connection.execute(
            "SELECT purpose,outcome,input_fields FROM ai_call_logs ORDER BY started_at DESC LIMIT 1"
        ).fetchone()
        assert outcomes[:2] == ("reading", "ready")
        assert "tiers_display" in outcomes[2] and "birth" not in outcomes[2]


def test_interpretation_timeout_replaces_partial_copy(readings, database, monkeypatch):
    monkeypatch.setenv("ORFATE_LOCAL_AI_ENABLED", "true")
    monkeypatch.setattr(interpretation, "kick", lambda: None)
    result = readings("/readings", values={"birth": BIRTH}).json()
    path = f"/readings/{result['reading_id']}/text"
    guest = result["guest_code"]

    class Provider:
        async def generate(self, *_args, **_kwargs):
            yield "Partial copy"
            raise TimeoutError("private-exception-marker")

    assert interpretation.run_one(provider_factory=lambda _: Provider())
    fallback = readings(path, code=guest, after=12, generation=1).json()
    assert fallback["status"] == "fallback"
    assert fallback["reset"] and fallback["generation"] == 2
    assert "Draft copy" in fallback["text"] and "Partial copy" not in fallback["text"]
    assert fallback["next_after"] == len(fallback["text"])
    with psycopg.connect(database, user="role_worker") as connection:
        (outcome,) = connection.execute(
            "SELECT outcome FROM ai_call_logs ORDER BY started_at DESC LIMIT 1"
        ).fetchone()
    assert outcome == "timeout"
    assert not interpretation.run_one()


def test_catalog_signed_routes_and_private_projection(readings, database, monkeypatch):
    monkeypatch.setenv("ORFATE_STOREFRONT_CATALOG_ENABLED", "true")
    customer = onboard(readings)
    friend = readings(
        "/readings",
        values={"birth": BIRTH, "subject": "other", "name": "Sam", "authorized": True},
        customer=customer,
    ).json()
    profile = friend["profile_id"]
    private_code = f"CAT-{uuid4().hex[:8]}"
    tag = f"Series-{uuid4().hex[:8]}"
    visible, neutral, hidden = (
        f"{private_code}-{suffix}" for suffix in ("A", "N", "H")
    )
    vector = {
        item: 100 if tier == "yong" else 0
        for item, tier in friend["reading"]["judgement"]["tiers_display"].items()
    }
    amounts = tuple(vector[k] for k in ("wood", "fire", "earth", "metal", "water"))
    variant = str(uuid4().int)[:18]
    with psycopg.connect(database, user="postgres") as db:
        category = db.execute(
            "INSERT INTO categories(name) VALUES (%s) RETURNING id", (tag,)
        ).fetchone()[0]
        for code, blank, status in [
            (visible, False, "ACTIVE"),
            (neutral, True, "ACTIVE"),
            (hidden, False, "DRAFT"),
        ]:
            gid = "gid://shopify/Product/" + code
            product = db.execute(
                """
                INSERT INTO products (product_code,shopify_product_id,category_id,attributeless,published)
                VALUES (%s,%s,%s,%s,true) RETURNING id
                """,
                (code, gid, category, blank),
            ).fetchone()[0]
            db.execute(
                "INSERT INTO shopify_mirror_products(shopify_id,payload,fetched_at) VALUES (%s,%s,now())",
                (
                    gid,
                    Jsonb(
                        {
                            "status": status,
                            "title": "Stone",
                            "handle": code.lower(),
                            "tags": ["material:Copper", "series:" + tag],
                        }
                    ),
                ),
            )
            if code == visible:
                comp = db.execute(
                    """
                    INSERT INTO product_compositions (product_id,wood,fire,earth,metal,water,structure,code_version,computed_at)
                    VALUES (%s,%s,%s,%s,%s,%s,'{}','fixture',now()) RETURNING id
                    """,
                    (product, *amounts),
                ).fetchone()[0]
                db.execute(
                    "UPDATE products SET composition_id=%s WHERE id=%s", (comp, product)
                )
                db.execute(
                    """
                    INSERT INTO variants (sku,product_id,shopify_variant_id,price_minor,currency,available_quantity)
                    VALUES (%s,%s,%s,8800,'USD',0)
                    """,
                    (code, product, f"gid://shopify/ProductVariant/{variant}"),
                )
        db.execute(
            """
            INSERT INTO promo_rules (rule_config,public_settings,status,built_in)
            VALUES ('{"internal":123}',%s,'active',false)
            """,
            (
                Jsonb(
                    {
                        "product_codes": [visible],
                        "title": "Early access",
                        "condition": "Online only",
                    }
                ),
            ),
        )

    lookup = {"mode": "other", "profile_id": profile, "category": tag}
    denied = readings("/listing", customer=str(uuid4().int), **lookup)
    assert denied.status_code == 404, denied.json()
    result = readings("/listing", customer=customer, **lookup)
    assert result.status_code == 200, result.json()
    sections = result.json()["sections"]
    assert [item["code"] for item in sections["recommended"]] == [visible]
    assert [item["code"] for item in sections["attributeless"]] == [neutral]
    assert set(sections["recommended"][0]) == {"code", "attributes", "recommendation"}
    assert "fit" not in result.text and "composition" not in result.text
    assert "Copper" in result.json()["filters"]["materials"]
    filtered = readings("/listing", customer=customer, in_stock="true", **lookup)
    assert filtered.json()["sections"] == {
        "recommended": [],
        "attributeless": [],
        "unmatched": [],
    }
    for route in ("cards", "context"):
        result = readings(
            f"/products/{route}", values={"codes": [visible, hidden]}, customer=customer
        )
        assert result.status_code == 200, result.json()
        assert set(next(iter(result.json().values()))) == {visible}
        if route == "cards":
            card = result.json()["cards"][visible]
            assert card["promotion"] == {
                "title": "Early access",
                "condition": "Online only",
                "ends_at": None,
            }
    assert (
        readings("/products/context", values={"codes": [visible] * 61}).status_code
        == 422
    )
    path = f"/products/{visible}"
    choice = {"customer": customer, "profile_id": profile}
    result = readings(f"{path}/context", mode="other", from_unmatched="true", **choice)
    assert result.status_code == 200, result.json()
    assert result.json()["recommendation"] == []
    assert result.json()["promotions"] == [
        {"title": "Early access", "condition": "Online only", "ends_at": None}
    ]
    assert (
        readings(
            f"{path}/favorite", method="PUT", values={"saved": True}, **choice
        ).status_code
        == 200
    )
    assert readings(f"{path}/context", mode="other", **choice).json()["saved"] is True
    assert readings(f"{path}/context", customer=customer).json()["saved"] is False
    for _ in range(2):
        assert (
            readings(
                f"{path}/waitlist",
                method="PUT",
                values={"variant": variant},
                customer=customer,
            ).status_code
            == 200
        )
    assert readings(f"{path}/context", customer=customer).json()[
        "waitlisted_variants"
    ] == [variant]


def test_profile_home_permissions_address_limit_and_recycle_bin(readings, database):
    customer = onboard(readings)
    stranger = onboard(readings)
    assert readings("/profiles").status_code == 401
    created = readings("/readings", values={"birth": BIRTH}, customer=customer).json()
    friend_body = {
        "birth": BIRTH,
        "subject": "other",
        "name": "Mira",
        "authorized": True,
    }
    friend = readings("/readings", values=friend_body, customer=customer).json()
    own = created["profile_id"]
    peer = friend["profile_id"]
    path = f"/profiles/{peer}"
    listed = readings("/profiles", customer=customer).json()
    assert [item["id"] for item in listed["profiles"]] == [own, peer]
    assert listed["profiles"][1]["birthday"] == "0612"
    assert listed["profiles"][0]["chart"]["pillars"]
    assert (
        "birth" not in listed["profiles"][1] and "lifetime" not in listed["profiles"][1]
    )
    assert readings(path, customer=stranger).status_code == 404
    assert (
        readings(f"/profiles/{own}", customer=customer, method="DELETE").status_code
        == 403
    )
    group_payload = {"name": "Family"}
    response = readings(
        "/profiles/groups", customer=customer, values=group_payload, key="create-group"
    )
    assert response.status_code == 200, response.json()
    group = response.json()["id"]
    replay = readings(
        "/profiles/groups", customer=customer, values=group_payload, key="create-group"
    )
    assert replay.json() == response.json()
    assert (
        readings(
            "/profiles/groups", customer=customer, values={"name": "family"}
        ).status_code
        == 409
    )
    stranger_group = readings(
        "/profiles/groups", customer=stranger, values={"name": "Stranger"}
    ).json()["id"]
    assert (
        readings(
            path, customer=customer, method="PATCH", values={"group_id": stranger_group}
        ).status_code
        == 404
    )
    patch = {
        "group_id": group,
        "remark": "My cousin",
        "relation_tag": "Cousin",
        "reminder_birthday": True,
    }
    updated = readings(
        path, customer=customer, method="PATCH", values=patch, key="update-peer"
    )
    assert updated.status_code == 200, updated.json()
    assert updated.json()["name"] == "My cousin"
    assert updated.json()["subject_name"] == "Mira"
    assert updated.json()["reminder_birthday"] is True
    assert updated.json()["group_id"] == group
    duplicate = readings("/readings", values=friend_body, customer=customer)
    assert duplicate.json()["error"]["code"] == "duplicate_profile"
    assert (
        readings(
            "/profiles/groups/" + group, customer=customer, method="DELETE"
        ).status_code
        == 200
    )
    assert readings(path, customer=customer).json()["group_id"] is None

    address_base = f"{path}/addresses"
    address = {
        "label": "Home",
        "recipient": "Synthetic Recipient",
        "line1": "742 Fixture Street",
        "city": "New York",
        "state": "NY",
        "postal_code": "10001",
        "country": "US",
    }
    ids = []
    for index in range(5):
        result = readings(
            address_base,
            customer=customer,
            values=address | {"label": f"Address {index}"},
        )
        assert result.status_code == 200, result.json()
        ids.append(result.json()["id"])
        assert result.json()["is_default"] is (index == 0)
    assert (
        readings(address_base, customer=customer, values=address).json()["error"][
            "code"
        ]
        == "address_limit_reached"
    )
    second = f"{address_base}/{ids[1]}"
    assert (
        readings(second, customer=stranger, values=address, method="PATCH").status_code
        == 404
    )
    assert (
        readings(second + "/default", customer=customer, method="PUT").json()[
            "is_default"
        ]
        is True
    )
    entries = readings(address_base, customer=customer).json()["addresses"]
    assert [item["id"] for item in entries if item["is_default"]] == [ids[1]]
    result = readings(
        second,
        customer=customer,
        method="PATCH",
        values=address | {"line2": "Fixture Unit"},
    )
    assert result.json()["line2"] == "Fixture Unit"
    assert readings(second, customer=customer, method="DELETE").status_code == 200
    entries = readings(address_base, customer=customer).json()["addresses"]
    assert [item["id"] for item in entries if item["is_default"]] == [ids[0]]
    with psycopg.connect(database, user="postgres") as db:
        stored = db.execute(
            "SELECT address_enc FROM addresses WHERE public_id=%s", (ids[0],)
        ).fetchone()[0]
        assert (
            b"742 Fixture Street" not in stored and b"Synthetic Recipient" not in stored
        )

    assert readings(path, customer=customer, method="DELETE").status_code == 200
    assert readings(path, customer=customer).status_code == 404
    assert readings(address_base, customer=customer).status_code == 404
    assert (
        readings(f"/readings/{friend['reading_id']}", customer=customer).status_code
        == 404
    )
    assert (
        readings("/profiles", customer=customer).json()["recycle_bin"][0]["id"] == peer
    )
    assert (
        readings(path + "/restore", customer=stranger, method="POST").status_code == 404
    )
    assert (
        readings(path + "/restore", customer=customer, method="POST").status_code == 200
    )
    assert len(readings(address_base, customer=customer).json()["addresses"]) == 4
    assert readings(path, customer=customer, method="DELETE").status_code == 200
    with psycopg.connect(database, user="postgres") as db:
        db.execute(
            "UPDATE profiles SET deleted_at=now()-interval '31 days' WHERE profile_no=%s",
            (peer,),
        )
    with psycopg.connect(database, user="role_worker") as db:
        db.execute("SELECT purge_expired_profiles()")
    with psycopg.connect(database, user="postgres") as db:
        assert (
            db.execute("SELECT 1 FROM profiles WHERE profile_no=%s", (peer,)).fetchone()
            is None
        )
        assert (
            db.execute(
                "SELECT 1 FROM addresses WHERE public_id=%s", (ids[0],)
            ).fetchone()
            is None
        )
        assert (
            db.execute(
                "SELECT 1 FROM readings WHERE public_id=%s", (friend["reading_id"],)
            ).fetchone()
            is None
        )


def test_home_preferences_patch_is_owned_and_preserves_other_channels(readings):
    customer = onboard(readings)
    stranger = onboard(readings)
    defaults = readings("/preferences", customer=customer).json()
    assert defaults["appearance"] == "system" and defaults["view"] == "grid"
    assert defaults["notifications"]["new_pieces"] == {"email": False, "sms": False}
    response = readings(
        "/preferences",
        customer=customer,
        method="PATCH",
        key="prefs",
        values={
            "appearance": "dark",
            "view": "list",
            "notifications": {"new_pieces": {"email": True}},
        },
    )
    assert response.status_code == 200, response.json()
    second = readings(
        "/preferences",
        customer=customer,
        method="PATCH",
        values={"grouped": False, "notifications": {"new_pieces": {"sms": True}}},
    ).json()
    assert (
        second["appearance"] == "dark"
        and second["view"] == "list"
        and second["grouped"] is False
    )
    assert second["notifications"]["new_pieces"] == {"email": True, "sms": True}
    assert readings("/preferences", customer=stranger).json() == defaults
    assert (
        readings(
            "/preferences",
            customer=customer,
            method="PATCH",
            key="prefs",
            values={"appearance": "light"},
        ).status_code
        == 409
    )
    response = readings(
        "/preferences",
        customer=customer,
        method="PATCH",
        values={"notifications": {"transactional": {"email": False}}},
    )
    assert response.status_code == 422
