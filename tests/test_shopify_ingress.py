import base64
import hmac
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlencode
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from kombu.exceptions import OperationalError
from psycopg.conninfo import conninfo_to_dict
from sqlalchemy import URL, create_engine, select

from app import storefront
from app.shopify import routes
from app.shopify.signatures import verify_app_proxy, verify_webhook
from app.shopify.webhooks import WebhookInbox

SHOP = "shop-name.myshopify.com"
PREFIX = "/apps/awesome_reviews"
WEBHOOK_BODY = b'{"foo": "bar"}'
PRODUCT_BODY = b'{"id":123}'
# Public test values from Shopify's developer docs and SDK testConfig().
PROXY_FIXTURE = b"hush"
SDK_FIXTURE = b"test_secret_key"
SDK_HMAC = "B23tXN681gZ0qIWNRrgtzBE9XSDo5yaUu6wfmhu3a7g="


@pytest.mark.parametrize(
    ("customer", "signature"),
    [
        ("1", "4c68c8624d737112c91818c11017d24d334b524cb5c2b8ba08daa056f7395ddb"),
        ("", "e072b6d7e6622d85912a5214b860d3100dc1e73d9bc29f43796ac8c9ff8093cb"),
    ],
)
def test_shopify_official_proxy_vectors(customer, signature):
    query = (
        "extra=1&extra=2&shop=shop-name.myshopify.com&logged_in_customer_id="
        f"{customer}&path_prefix=%2Fapps%2Fawesome_reviews&timestamp=1317327555"
        f"&signature={signature}"
    )
    parsed = verify_app_proxy(query, PROXY_FIXTURE, now=1317327555 + 300)
    assert parsed["logged_in_customer_id"] == customer
    assert parsed["extra"] == "1,2"
    for now in (1317327555 + 301, 1317327555 - 301):
        with pytest.raises(PermissionError, match="app_proxy_timestamp_expired"):
            verify_app_proxy(query, PROXY_FIXTURE, now=now)
    with pytest.raises(PermissionError, match="app_proxy_signature_invalid"):
        verify_app_proxy(
            query.replace("extra=1", "extra=3"), PROXY_FIXTURE, now=1317327555
        )
    with pytest.raises(PermissionError, match="app_proxy_signature_invalid"):
        verify_app_proxy(
            query + "&logged_in_customer_id=2", PROXY_FIXTURE, now=1317327555
        )


def test_shopify_sdk_webhook_vector():
    verify_webhook(WEBHOOK_BODY, SDK_HMAC, SDK_FIXTURE)
    for payload, header in (
        (b'{"foo":"bar"}', SDK_HMAC),
        (WEBHOOK_BODY, "non-base64!"),
    ):
        with pytest.raises(PermissionError, match="webhook_signature_invalid"):
            verify_webhook(payload, header, SDK_FIXTURE)


def signed_proxy_query(**overrides):
    params = {
        "shop": SHOP,
        "timestamp": str(int(time.time())),
        "path_prefix": PREFIX,
        "logged_in_customer_id": "",
        **overrides,
    }
    if params["logged_in_customer_id"] is None:
        params.pop("logged_in_customer_id")
    signed = "".join(f"{key}={value}" for key, value in sorted(params.items()))
    params["signature"] = hmac.digest(PROXY_FIXTURE, signed.encode(), "sha256").hex()
    return urlencode(params)


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("ORFATE_SHOPIFY_SHOP_DOMAIN", SHOP)
    monkeypatch.setenv("ORFATE_SHOPIFY_APP_PROXY_SECRET", PROXY_FIXTURE.decode())
    monkeypatch.setenv("ORFATE_SHOPIFY_WEBHOOK_SECRET", SDK_FIXTURE.decode())
    return TestClient(storefront.app)


def test_proxy_route_rejects_another_shop_and_unsigned_requests(client):
    prefix = "/proxy/v1/ping"
    assert client.get(prefix + "?" + signed_proxy_query()).json() == {"status": "ok"}
    assert (
        client.get(
            prefix + "?" + signed_proxy_query(shop="other.myshopify.com")
        ).status_code
        == 403
    )
    assert client.get(prefix).status_code == 403


@pytest.mark.parametrize(
    ("customer", "state"), [("123", "present"), ("", "empty"), (None, "missing")]
)
def test_identity_probe_reports_only_the_parameter_state(
    client, monkeypatch, customer, state
):
    monkeypatch.setenv("ORFATE_SHOPIFY_IDENTITY_PROBE", "true")
    query = "?" + signed_proxy_query(logged_in_customer_id=customer)
    response = client.get("/proxy/v1/identity-probe" + query)
    assert response.status_code == 200
    assert response.json() == {"customer_parameter": state}
    assert response.headers["Cache-Control"] == "no-store"
    assert client.get("/proxy/v1/ping" + query).status_code == (
        403 if customer is None else 200
    )


def test_identity_probe_is_opt_in_and_requires_a_verified_request(client, monkeypatch):
    probe = "/proxy/v1/identity-probe"
    valid = signed_proxy_query(logged_in_customer_id="123")
    monkeypatch.delenv("ORFATE_SHOPIFY_IDENTITY_PROBE", raising=False)
    assert client.get(probe + "?" + valid).status_code == 404
    monkeypatch.setenv("ORFATE_SHOPIFY_IDENTITY_PROBE", "true")
    for query in (
        "",
        valid.replace("logged_in_customer_id=123", ""),
        valid + "&logged_in_customer_id=456",
        signed_proxy_query(shop="another.myshopify.com"),
        signed_proxy_query(timestamp=str(int(time.time()) - 301)),
    ):
        assert client.get(probe, params=query).status_code == 403


@pytest.fixture
def profile_account(client, database, monkeypatch):
    config = conninfo_to_dict(database)
    url = f"postgresql://role_storefront@127.0.0.1:{config['port']}/{config['dbname']}"
    monkeypatch.setenv("ORFATE_STOREFRONT_ACCOUNTS_ENABLED", "true")
    monkeypatch.setenv("ORFATE_STOREFRONT_DATABASE_URL", url)

    def profile_request(customer, values=None, key=None, **query):
        path = "/proxy/v1/me?" + signed_proxy_query(
            logged_in_customer_id=customer, **query
        )
        if values is None:
            return client.get(path)
        return client.patch(
            path, json=values, headers={"Idempotency-Key": key or uuid4().hex}
        )

    return profile_request


def test_profile_uses_signed_identity_and_onboards_once(
    profile_account, client, database
):
    customer = uuid4().int
    handle = "ID_" + uuid4().hex[:12]
    assert client.get("/proxy/v1/me").status_code == 403
    assert profile_account("", customer_id=str(customer)).status_code == 401
    with ThreadPoolExecutor(max_workers=2) as executor:
        readings = list(executor.map(profile_account, [customer, customer]))
    assert all(
        r.json()
        == {
            "display_name": None,
            "handle": None,
            "complete": False,
            "remaining_changes": {"display_name": 3, "handle": 3},
        }
        for r in readings
    )
    assert (
        profile_account(customer, {"display_name": "Jane"}).json()["error"]["code"]
        == "profile_incomplete"
    )
    assert (
        profile_account(
            customer, {"display_name": "Jane", "handle": "@bad"}
        ).status_code
        == 422
    )
    values = {"display_name": " Jane ", "handle": handle}
    assert (
        profile_account(
            customer, values | {"shopify_customer_id": str(customer + 1)}
        ).status_code
        == 422
    )
    result = profile_account(customer, values, customer_id=str(customer + 1))
    assert result.json() == {
        "display_name": "Jane",
        "handle": handle,
        "complete": True,
        "remaining_changes": {"display_name": 3, "handle": 3},
    }
    assert result.headers["Cache-Control"] == "no-store"
    assert (
        profile_account(customer + 1, customer_id=str(customer)).json()["complete"]
        is False
    )
    duplicate = profile_account(customer + 1, values)
    assert (
        duplicate.status_code == 409
        and duplicate.json()["error"]["code"] == "handle_taken"
    )
    with psycopg.connect(database, user="postgres") as connection:
        assert connection.execute(
            "SELECT count(*) FROM customers WHERE shopify_customer_id=%s",
            (str(customer),),
        ).fetchone() == (1,)


def test_profile_limits_are_independent_and_idempotent(profile_account, database):
    customer = uuid4().int
    handle = "ID_" + uuid4().hex[:12]
    assert (
        profile_account(
            customer, {"display_name": "Jane", "handle": handle}
        ).status_code
        == 200
    )
    key = uuid4().hex
    change = {"display_name": "Jane A"}
    first = profile_account(customer, change, key=key)
    assert first.json()["remaining_changes"] == {"display_name": 2, "handle": 3}
    assert profile_account(customer, change, key=key).json() == first.json()
    assert (
        profile_account(customer, {"display_name": "different"}, key=key).json()[
            "error"
        ]["code"]
        == "idempotency_conflict"
    )
    assert profile_account(customer, {"display_name": "Jane B"}).status_code == 200
    assert profile_account(customer, change, key=key).json() == first.json()
    assert profile_account(customer).json()["display_name"] == "Jane B"
    assert (
        profile_account(customer, {"display_name": "Jane C"}).json()[
            "remaining_changes"
        ]["display_name"]
        == 0
    )
    blocked = profile_account(
        customer, {"display_name": "Jane D", "handle": handle + "2"}
    )
    assert blocked.json()["error"] == {
        "code": "name_change_limit",
        "message": "The name change limit has been reached.",
        "details": {"field": "display_name"},
    }
    assert profile_account(customer).json()["handle"] == handle
    assert profile_account(customer, {"handle": handle + "2"}).json()[
        "remaining_changes"
    ] == {"display_name": 0, "handle": 2}
    assert (
        profile_account(customer, {"display_name": "Jane C"}).json()[
            "remaining_changes"
        ]["display_name"]
        == 0
    )
    with psycopg.connect(database, user="postgres") as connection:
        connection.execute(
            """
            UPDATE customer_name_changes SET changed_at=changed_at - INTERVAL '1 year'
            WHERE customer_id=(SELECT id FROM customers WHERE shopify_customer_id=%s)
        """,
            (str(customer),),
        )
        connection.execute(
            """
            UPDATE customer_profile_requests SET expires_at=CURRENT_TIMESTAMP - INTERVAL '1 hour'
            WHERE customer_id=(SELECT id FROM customers WHERE shopify_customer_id=%s)
        """,
            (str(customer),),
        )
    assert profile_account(customer, {"display_name": "Jane D"}, key=key).json()[
        "remaining_changes"
    ] == {"display_name": 2, "handle": 3}


def test_profile_disabled_until_explicitly_enabled(client, monkeypatch):
    monkeypatch.delenv("ORFATE_STOREFRONT_ACCOUNTS_ENABLED", raising=False)
    response = client.get(
        "/proxy/v1/me?" + signed_proxy_query(logged_in_customer_id="123")
    )
    assert (
        response.status_code == 503
        and response.json()["error"]["code"] == "service_paused"
    )


def headers(delivery_id: str) -> dict:
    return {
        "X-Shopify-Webhook-Id": delivery_id,
        "X-Shopify-Topic": "products/create",
        "X-Shopify-Shop-Domain": SHOP,
        "X-Shopify-Hmac-Sha256": base64.b64encode(
            hmac.digest(SDK_FIXTURE, PRODUCT_BODY, "sha256")
        ).decode(),
    }


def test_invalid_webhook_never_reaches_inbox(client, monkeypatch):
    def unexpected(*_args):
        pytest.fail("Invalid webhooks must not access the inbox")

    monkeypatch.setattr(routes, "accept_webhook", unexpected)
    path = "/webhooks/shopify"
    request_headers = headers(uuid4().hex)
    assert (
        client.post(path, headers=request_headers, content=b'{"foo":"bar"}').status_code
        == 401
    )
    assert (
        client.post(
            path,
            headers={**request_headers, "X-Shopify-Shop-Domain": "other.myshopify.com"},
            content=PRODUCT_BODY,
        ).status_code
        == 401
    )
    assert (
        client.post(
            path,
            headers={**request_headers, "X-Shopify-Webhook-Id": ""},
            content=PRODUCT_BODY,
        ).status_code
        == 422
    )


@pytest.fixture
def inboxes(database):
    config = conninfo_to_dict(database)
    engines = [
        create_engine(
            URL.create(
                "postgresql+psycopg",
                username=role,
                host=config["host"],
                port=int(config["port"]),
                database=config["dbname"],
            ),
            hide_parameters=True,
        )
        for role in ("role_storefront", "role_worker")
    ]
    try:
        yield tuple(WebhookInbox(engine) for engine in engines)
    finally:
        for engine in engines:
            engine.dispose()


def test_webhook_retries_unpublished_delivery_and_worker_is_idempotent(
    client, inboxes, monkeypatch
):
    storefront_inbox, worker_inbox = inboxes
    queued = []
    delivery_id = uuid4().hex
    failures = 1

    def publish(identifier):
        nonlocal failures
        if failures:
            failures -= 1
            raise OperationalError("broker unavailable")
        queued.append(identifier)

    monkeypatch.setattr(routes, "webhook_inbox", lambda: storefront_inbox)
    monkeypatch.setattr(routes, "_publish", publish)
    path = "/webhooks/shopify"
    request = headers(delivery_id)
    assert client.post(path, headers=request, content=PRODUCT_BODY).status_code == 503
    with storefront_inbox.engine.connect() as connection:
        event = storefront_inbox.events
        assert (
            connection.execute(
                select(event.c.status).where(event.c.event_id == delivery_id)
            ).scalar_one()
            == "pending"
        )
    for _ in range(2):
        response = client.post(path, headers=request, content=PRODUCT_BODY)
        assert response.status_code == 200
        assert response.content == b""
    assert queued == [delivery_id]

    worker_inbox.process(delivery_id)
    worker_inbox.process(delivery_id)
    with worker_inbox.engine.connect() as connection:
        event = worker_inbox.events
        assert connection.execute(
            select(event.c.status, event.c.version).where(
                event.c.event_id == delivery_id
            )
        ).one() == ("processed", 3)


def test_concurrent_deliveries_publish_once(inboxes):
    inbox, _ = inboxes
    queued = []
    delivery_id = uuid4().hex
    with ThreadPoolExecutor(max_workers=4) as executor:
        calls = [
            executor.submit(inbox.accept, delivery_id, "products/create", queued.append)
            for _ in range(8)
        ]
        for call in calls:
            call.result()
    assert queued == [delivery_id]
