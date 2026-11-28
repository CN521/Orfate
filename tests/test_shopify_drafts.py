import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from app.shopify.client import ShopifyClient, ShopifyError
from app.shopify.draft_orders import (
    CALCULATE,
    CREATE,
    DELETE,
    LOOKUP,
    READ,
    STATE,
    ShopifyDraftTransport,
)
from app.shopify.drafts import draft_input

SHOP = "orfate-draft-fixture.myshopify.com"
DRAFT_ID = "gid://shopify/DraftOrder/42"
REFERENCE = "OF-" + "A" * 32
TOTALS = {
    "currency": "USD",
    "subtotal_minor": 10000,
    "shipping_minor": 800,
    "discount_minor": 0,
    "tax_minor": 900,
    "total_minor": 11700,
}


def bag(amount, currency="USD"):
    return {"presentmentMoney": {"amount": amount, "currencyCode": currency}}


@pytest.fixture
def draft():
    due = (datetime.now(UTC) + timedelta(hours=12)).replace(microsecond=123456)
    payload = draft_input(
        None,
        REFERENCE,
        "OFG-" + "B" * 32,
        [
            {
                "shopify_variant_id": "gid://shopify/ProductVariant/2",
                "price_minor": 10000,
            }
        ],
        {
            "email": "customer@example.test",
            "address": {
                "recipient": "Example Recipient",
                "line1": "1 Example Street",
                "line2": "",
                "city": "Albany",
                "state": "NY",
                "postal_code": "12207",
                "country": "US",
                "phone": "",
            },
        },
        TOTALS,
        due,
    )
    amounts = {
        "totalLineItemsPriceSet": bag("100.00"),
        "totalShippingPriceSet": bag("8.0"),
        "totalDiscountsSet": bag("0"),
        "totalTaxSet": bag("9.00"),
        "totalPriceSet": bag("117.00"),
    }
    return (
        payload,
        amounts
        | {
            "id": DRAFT_ID,
            "tags": payload["tags"],
            "status": "OPEN",
            "order": None,
            "reserveInventoryUntil": due.replace(microsecond=0)
            .isoformat()
            .replace("+00:00", "Z"),
            "invoiceUrl": f"https://{SHOP}/checkouts/fixture",
        },
        amounts,
    )


def transport(responses):
    calls = []

    def handle(request):
        body = json.loads(request.content)
        calls.append((body["query"], body["variables"]))
        response = responses[body["query"]]
        if isinstance(response, Exception):
            raise response
        return httpx.Response(200, json={"data": response})

    client = ShopifyClient(
        SHOP, token="fixture-token", transport=httpx.MockTransport(handle)
    )
    return ShopifyDraftTransport(client), calls


def calculation(amounts):
    return {"draftOrderCalculate": {"calculatedDraftOrder": amounts, "userErrors": []}}


def creation(observed):
    return {"draftOrderCreate": {"draftOrder": observed, "userErrors": []}}


def results(nodes, *, more=False):
    return {"draftOrders": {"nodes": nodes, "pageInfo": {"hasNextPage": more}}}


def test_create_recover_and_delete_a_valid_draft(draft):
    payload, observed, amounts = draft
    api, calls = transport(
        {
            CALCULATE: calculation(amounts),
            CREATE: creation(observed),
            LOOKUP: results([observed | {"tags": [REFERENCE.lower()]}, observed]),
            READ: {"draftOrder": observed},
            STATE: {"draftOrder": observed},
            DELETE: {"draftOrderDelete": {"deletedId": DRAFT_ID, "userErrors": []}},
        }
    )
    created = api.create_once(payload, TOTALS)
    assert created.id == DRAFT_ID
    assert created.invoice_url == observed["invoiceUrl"]
    assert created.invoice_url not in repr(created)
    assert created.reserved_until == datetime.fromisoformat(
        observed["reserveInventoryUntil"]
    )
    assert api.find_id(REFERENCE) == DRAFT_ID
    assert api.read_for_checkout(DRAFT_ID, payload, TOTALS) == created
    assert api.delete_unpaid(DRAFT_ID, REFERENCE)
    outgoing = {
        "input": payload | {"reserveInventoryUntil": created.reserved_until.isoformat()}
    }
    assert calls == [
        (CALCULATE, outgoing),
        (CREATE, outgoing),
        (LOOKUP, {"query": f"tag:{REFERENCE}"}),
        (READ, {"id": DRAFT_ID}),
        (STATE, {"id": DRAFT_ID}),
        (DELETE, {"input": {"id": DRAFT_ID}}),
    ]


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({"totalShippingPriceSet": bag("8.01")}, "shopify_draft_totals_mismatch"),
        ({"totalTaxSet": bag("9.01")}, "shopify_draft_totals_mismatch"),
        ({"totalDiscountsSet": bag("0.01")}, "shopify_draft_totals_mismatch"),
        ({"totalPriceSet": bag("117", "CAD")}, "shopify_draft_totals_invalid"),
        ({"totalPriceSet": bag("117.0001")}, "shopify_draft_totals_invalid"),
    ],
)
def test_calculation_rejects_drift_before_creating(draft, change, code):
    payload, _, amounts = draft
    api, calls = transport({CALCULATE: calculation(amounts | change)})
    with pytest.raises(ShopifyError, match=code):
        api.create_once(payload, TOTALS)
    assert [query for query, _ in calls] == [CALCULATE]


def test_create_rejects_an_expired_reservation_before_sending(draft):
    payload, _, _ = draft
    payload["reserveInventoryUntil"] = "2000-01-01T00:00:00Z"
    api, calls = transport({})
    with pytest.raises(ShopifyError, match="shopify_draft_reservation_expired"):
        api.create_once(payload, TOTALS)
    assert calls == []


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({"totalPriceSet": bag("118.00")}, "shopify_draft_totals_mismatch"),
        (
            {"reserveInventoryUntil": "2000-01-01T00:00:00Z"},
            "shopify_draft_reservation_mismatch",
        ),
        (
            {"invoiceUrl": f"https://{SHOP}.example.test/invoice"},
            "shopify_draft_invoice_url",
        ),
        (
            {"invoiceUrl": f"https://customer@{SHOP}/invoice"},
            "shopify_draft_invoice_url",
        ),
        ({"invoiceUrl": f"http://{SHOP}/invoice"}, "shopify_draft_invoice_url"),
        ({"order": {"id": "gid://shopify/Order/12"}}, "shopify_draft_not_payable"),
        ({"tags": ["OF-" + "F" * 32]}, "shopify_draft_reference_mismatch"),
    ],
)
def test_returned_draft_must_still_match_checkout(draft, change, code):
    payload, observed, amounts = draft
    observed |= change
    api, calls = transport(
        {
            CALCULATE: calculation(amounts),
            CREATE: creation(observed),
            READ: {"draftOrder": observed},
        }
    )
    with pytest.raises(ShopifyError, match=code):
        api.create_once(payload, TOTALS)
    with pytest.raises(ShopifyError, match=code):
        api.read_for_checkout(DRAFT_ID, payload, TOTALS)
    assert [query for query, _ in calls] == [CALCULATE, CREATE, READ]


@pytest.mark.parametrize(
    "reply", [httpx.ReadTimeout("fixture timeout"), {"draftOrderCreate": {}}]
)
def test_unconfirmed_create_is_recovered_without_a_second_create(draft, reply):
    payload, observed, amounts = draft
    responses = {CALCULATE: calculation(amounts), CREATE: reply, LOOKUP: results([])}
    api, calls = transport(responses)
    with pytest.raises(
        ShopifyError, match="shopify_draft_create_unconfirmed"
    ) as failure:
        api.create_once(payload, TOTALS)
    assert not failure.value.retryable
    assert api.find_id(REFERENCE) is None
    responses[LOOKUP] = results([observed])
    assert api.find_id(REFERENCE) == DRAFT_ID
    assert [query for query, _ in calls] == [CALCULATE, CREATE, LOOKUP, LOOKUP]


@pytest.mark.parametrize("more", [True, False])
def test_lookup_never_selects_a_draft_when_multiple_are_possible(draft, more):
    _, observed, _ = draft
    nodes = (
        [observed]
        if more
        else [observed, observed | {"id": "gid://shopify/DraftOrder/43"}]
    )
    api, _ = transport({LOOKUP: results(nodes, more=more)})
    with pytest.raises(ShopifyError, match="shopify_draft_lookup_ambiguous"):
        api.find_id(REFERENCE)


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({"status": "COMPLETED"}, "shopify_draft_not_payable"),
        ({"order": {"id": "gid://shopify/Order/12"}}, "shopify_draft_not_payable"),
        ({"tags": ["OF-" + "F" * 32]}, "shopify_draft_reference_mismatch"),
    ],
)
def test_delete_never_sends_for_completed_or_unrelated_drafts(draft, change, code):
    _, observed, _ = draft
    api, calls = transport({STATE: {"draftOrder": observed | change}})
    with pytest.raises(ShopifyError, match=code):
        api.delete_unpaid(DRAFT_ID, REFERENCE)
    assert [query for query, _ in calls] == [STATE]


def test_delete_timeout_remains_unconfirmed(draft):
    _, observed, _ = draft
    api, calls = transport(
        {STATE: {"draftOrder": observed}, DELETE: httpx.ReadTimeout("fixture")}
    )
    with pytest.raises(
        ShopifyError, match="shopify_draft_delete_unconfirmed"
    ) as failure:
        api.delete_unpaid(DRAFT_ID, REFERENCE)
    assert not failure.value.retryable
    assert [query for query, _ in calls] == [STATE, DELETE]
