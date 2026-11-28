"""Shopify draft operations for a worker with a durable order reference."""

import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from urllib.parse import urlsplit

from app.shopify.client import MAX_ATTEMPTS, ShopifyError
from app.shopify.mutations import gid, usd_minor
from app.shopify.topics import order_reference

TOTAL_FIELDS = {
    "subtotal_minor": "totalLineItemsPriceSet",
    "shipping_minor": "totalShippingPriceSet",
    "discount_minor": "totalDiscountsSet",
    "tax_minor": "totalTaxSet",
    "total_minor": "totalPriceSet",
}
TOTALS = "\n".join(
    f"{name} {{ presentmentMoney {{ amount currencyCode }} }}"
    for name in TOTAL_FIELDS.values()
)
IDENTITY = "id tags status order { id }"
DRAFT = f"{IDENTITY} invoiceUrl reserveInventoryUntil {TOTALS}"
CALCULATE = f"""mutation OrfateCalculateDraft($input: DraftOrderInput!) {{
  draftOrderCalculate(input: $input) {{ calculatedDraftOrder {{ {TOTALS} }} userErrors {{ field }} }}
}}"""
CREATE = f"""mutation OrfateCreateDraft($input: DraftOrderInput!) {{
  draftOrderCreate(input: $input) {{ draftOrder {{ {DRAFT} }} userErrors {{ field }} }}
}}"""
READ = f"""query OrfateReadDraft($id: ID!) {{ draftOrder(id: $id) {{ {DRAFT} }} }}"""
STATE = (
    f"""query OrfateDraftState($id: ID!) {{ draftOrder(id: $id) {{ {IDENTITY} }} }}"""
)
LOOKUP = """query OrfateFindDraft($query: String!) {
  draftOrders(first: 2, query: $query) { nodes { id tags } pageInfo { hasNextPage } }
}"""
DELETE = """mutation OrfateDeleteDraft($input: DraftOrderDeleteInput!) {
  draftOrderDelete(input: $input) { deletedId userErrors { field } }
}"""
CLOSE_ORDERS = """query OrfateDraftClosureOrders($filter: String!) {
  orders(first: 10, query: $filter) { nodes { id tags } pageInfo { hasNextPage } }
}"""


@dataclass(frozen=True)
class ShopifyDraft:
    id: str
    invoice_url: str = field(repr=False)
    reserved_until: datetime


class DraftCalculationError(ShopifyError):
    """Checkout preflight failed before a create mutation could be sent."""


def _deadline(value):
    timestamp = datetime.fromisoformat(value)
    if timestamp.utcoffset() is None:
        raise ValueError("Inventory reservation deadline must include a time zone")
    return timestamp.astimezone(UTC)


def _matches(draft, reference):
    tags = draft.get("tags")
    return order_reference(tags) == reference and reference in tags


def _check_totals(result, expected):
    try:
        observed = {
            key: usd_minor(result[field]) for key, field in TOTAL_FIELDS.items()
        }
    except (KeyError, TypeError, ValueError):
        raise ShopifyError("shopify_draft_totals_invalid") from None
    if observed != {key: expected[key] for key in TOTAL_FIELDS}:
        raise ShopifyError("shopify_draft_totals_mismatch")


def _validate_totals(payload, expected):
    if (
        expected.get("currency") != "USD"
        or payload.get("presentmentCurrencyCode") != "USD"
        or any(
            type(expected.get(key)) is not int or expected[key] < 0
            for key in TOTAL_FIELDS
        )
    ):
        raise ValueError("Expected checkout totals in USD cents")


def _validate_unpaid(draft, reference):
    if not _matches(draft, reference):
        raise ShopifyError("shopify_draft_reference_mismatch")
    if draft.get("status") not in ("OPEN", "INVOICE_SENT") or "order" not in draft:
        raise ShopifyError("shopify_draft_not_payable")
    if draft["order"] is not None:
        raise ShopifyError("shopify_draft_not_payable")


def _payload(data, name, result_key, *, unconfirmed):
    entry = data.get(name)
    if not isinstance(entry, dict) or not isinstance(entry.get("userErrors"), list):
        raise ShopifyError(unconfirmed)
    result = entry.get(result_key)
    if entry["userErrors"]:
        raise ShopifyError(
            unconfirmed if result is not None else "shopify_draft_rejected"
        )
    return result


class ShopifyDraftTransport:
    def __init__(self, client, *, invoice_host=None):
        self.client = client
        # Accept the Admin API shop host or one exact host verified by the deployment.
        self.invoice_host = invoice_host or urlsplit(client.origin).hostname
        if not re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+", self.invoice_host):
            raise ValueError("Invalid Shopify invoice host")

    def calculate(self, payload, expected, *, attempts=MAX_ATTEMPTS):
        _validate_totals(payload, expected)
        data = self.client.execute(CALCULATE, {"input": payload}, attempts=attempts)
        result = _payload(
            data,
            "draftOrderCalculate",
            "calculatedDraftOrder",
            unconfirmed="shopify_draft_response",
        )
        _check_totals(result, expected)

    def create_once(self, payload, expected):
        """Send once after the caller durably records its attempt and reference."""
        tags = payload.get("tags")
        reference = order_reference(tags)
        if reference is None or reference not in tags:
            raise ValueError("Expected a stable Orfate order tag")
        due = _deadline(payload.get("reserveInventoryUntil")).replace(microsecond=0)
        if due <= datetime.now(UTC):
            raise DraftCalculationError("shopify_draft_reservation_expired")
        outgoing = payload | {"reserveInventoryUntil": due.isoformat()}
        try:
            self.calculate(outgoing, expected, attempts=1)
        except ShopifyError as error:
            raise DraftCalculationError(
                error.code, retryable=error.retryable, delay=error.delay
            ) from error
        if due <= datetime.now(UTC):
            raise DraftCalculationError("shopify_draft_reservation_expired")
        data = self._write(CREATE, outgoing, "shopify_draft_create_unconfirmed")
        draft = _payload(
            data,
            "draftOrderCreate",
            "draftOrder",
            unconfirmed="shopify_draft_create_unconfirmed",
        )
        if not isinstance(draft, dict):
            raise ShopifyError("shopify_draft_create_unconfirmed")
        return self._payable(draft, reference, expected, due)

    def find_id(self, reference, *, attempts=MAX_ATTEMPTS):
        """Find an exact order tag. An empty result cannot authorize another create."""
        if order_reference([reference]) != reference or not reference:
            raise ValueError("Invalid Orfate order reference")
        connection = self.client.execute(
            LOOKUP, {"query": f"tag:{reference}"}, attempts=attempts
        ).get("draftOrders")
        try:
            if connection["pageInfo"]["hasNextPage"] is False:
                matches = [
                    gid(node["id"], "DraftOrder")
                    for node in connection["nodes"]
                    if _matches(node, reference)
                ]
                if len(matches) <= 1:
                    return matches[0] if matches else None
        except (AttributeError, KeyError, TypeError, ValueError):
            raise ShopifyError("shopify_draft_response") from None
        raise ShopifyError("shopify_draft_lookup_ambiguous")

    def read_for_checkout(self, draft_id, payload, expected, *, attempts=MAX_ATTEMPTS):
        _validate_totals(payload, expected)
        reference = order_reference(payload.get("tags"))
        if not reference:
            raise ValueError("Expected a stable Orfate order tag")
        due = _deadline(payload.get("reserveInventoryUntil")).replace(microsecond=0)
        draft = self._read(READ, draft_id, attempts=attempts)
        if draft is None:
            raise ShopifyError("shopify_draft_missing")
        return self._payable(draft, reference, expected, due)

    def delete_unpaid(self, draft_id, reference, *, attempts=MAX_ATTEMPTS):
        if order_reference([reference]) != reference or not reference:
            raise ValueError("Invalid Orfate order reference")
        draft = self._read(STATE, draft_id, attempts=attempts)
        if draft is None:
            return False
        _validate_unpaid(draft, reference)
        data = self._write(DELETE, {"id": draft_id}, "shopify_draft_delete_unconfirmed")
        deleted = _payload(
            data,
            "draftOrderDelete",
            "deletedId",
            unconfirmed="shopify_draft_delete_unconfirmed",
        )
        if deleted != draft_id:
            raise ShopifyError("shopify_draft_delete_unconfirmed")
        return True

    def order_exists(self, reference):
        if order_reference([reference]) != reference or not reference:
            raise ValueError("Invalid Orfate order reference")
        data = self.client.execute(
            CLOSE_ORDERS, {"filter": f"tag:{reference}"}, attempts=1
        )
        try:
            orders = data["orders"]
            has_more = orders["pageInfo"]["hasNextPage"]
            nodes = orders["nodes"]
            if (
                type(has_more) is not bool
                or not isinstance(nodes, list)
                or any(not isinstance(node["tags"], list) for node in nodes)
            ):
                raise ValueError
        except (KeyError, TypeError, ValueError):
            raise ShopifyError("shopify_draft_order_search_invalid") from None
        return has_more or any(reference in node["tags"] for node in nodes)

    def _read(self, query, draft_id, *, attempts=MAX_ATTEMPTS):
        data = self.client.execute(
            query, {"id": gid(draft_id, "DraftOrder")}, attempts=attempts
        )
        if "draftOrder" in data:
            draft = data["draftOrder"]
            if draft is None or (
                isinstance(draft, dict) and draft.get("id") == draft_id
            ):
                return draft
        raise ShopifyError("shopify_draft_response")

    def _write(self, query, payload, unconfirmed):
        try:
            return self.client.execute(query, {"input": payload}, attempts=1)
        except ShopifyError as error:
            if error.code == "shopify_budget":
                raise
            raise ShopifyError(unconfirmed) from error

    def _payable(self, draft, reference, expected, due):
        _validate_unpaid(draft, reference)
        _check_totals(draft, expected)
        try:
            draft_id = gid(draft.get("id"), "DraftOrder")
            reserved_until = _deadline(draft.get("reserveInventoryUntil"))
        except (OverflowError, TypeError, ValueError):
            raise ShopifyError("shopify_draft_response") from None
        if reserved_until != due or reserved_until <= datetime.now(UTC):
            raise ShopifyError("shopify_draft_reservation_mismatch")
        invoice_url = draft.get("invoiceUrl")
        if isinstance(invoice_url, str) and not re.search(
            r"[\s\x00-\x1f\x7f\\]", invoice_url
        ):
            try:
                parsed = urlsplit(invoice_url)
            except ValueError:
                raise ShopifyError("shopify_draft_invoice_url") from None
            if (
                parsed.scheme == "https"
                and parsed.netloc.lower()
                in {self.invoice_host, f"{self.invoice_host}:443"}
                and parsed.path.startswith("/")
                and not parsed.fragment
            ):
                return ShopifyDraft(draft_id, invoice_url, reserved_until)
        raise ShopifyError("shopify_draft_invoice_url")
