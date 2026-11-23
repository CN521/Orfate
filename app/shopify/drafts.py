"""Checkout draft-order boundary, with a local transport for the first E2 rollout."""

import re
from decimal import Decimal
from urllib.parse import urlencode
from uuid import uuid4

from app.core.errors import ApiError
from app.shopify.mutations import gid

CREATE = """
mutation OrfateCheckoutDraft($input: DraftOrderInput!) {
  draftOrderCreate(input: $input) {
    draftOrder { id invoiceUrl reserveInventoryUntil }
    userErrors { field message }
  }
}
"""


def draft_input(identity, order_no, group_no, lines, details, totals, due):
    address = details["address"]
    given, _, family = address["recipient"].strip().rpartition(" ")
    if not given:
        family = address["recipient"]
    shipping_address = {
        "firstName": given,
        "lastName": family,
        "address1": address["line1"],
        "address2": address["line2"],
        "city": address["city"],
        "province": address["state"],
        "zip": address["postal_code"],
        "countryCode": address["country"],
        "phone": address["phone"],
    }
    currency = totals["currency"]
    result = {
        "email": details["email"],
        "shippingAddress": {
            key: value for key, value in shipping_address.items() if value
        },
        "lineItems": [
            {
                "variantId": line["shopify_variant_id"],
                "quantity": 1,
                "priceOverride": {
                    "amount": str(Decimal(line["price_minor"]).scaleb(-2)),
                    "currencyCode": currency,
                },
                "customAttributes": [{"key": "_orfate_unit", "value": str(unit)}],
            }
            for unit, line in enumerate(lines, start=1)
        ],
        "shippingLine": {
            "title": "Standard shipping",
            "priceWithCurrency": {
                "amount": str(Decimal(totals["shipping_minor"]).scaleb(-2)),
                "currencyCode": currency,
            },
        },
        "presentmentCurrencyCode": currency,
        "reserveInventoryUntil": due.isoformat(),
        "tags": [order_no, group_no],
        "allowDiscountCodesInCheckout": False,
        "acceptAutomaticDiscounts": False,
    }
    if identity:
        result["purchasingEntity"] = {
            "customerId": f"gid://shopify/Customer/{identity}"
        }
    return result


class LocalDraftTransport:
    def delete(self, draft_id):
        if not draft_id or not re.fullmatch(
            r"gid://shopify/DraftOrder/[1-9][0-9]{0,38}", draft_id
        ):
            raise ApiError("service_paused")

    def refund(self, shopify_order_id, amount):
        if not shopify_order_id or amount < 0:
            raise ApiError("service_paused")
        gid(shopify_order_id, "Order")
        return "local-refund-" + shopify_order_id.rsplit("/", 1)[-1]

    def execute(self, query, variables, *, attempts):
        data = variables["input"]
        if (
            query != CREATE
            or attempts != 1
            or not data["lineItems"]
            or not data["shippingAddress"]
        ):
            raise ApiError("service_paused")
        tags = data["tags"]
        return {
            "draftOrderCreate": {
                "draftOrder": {
                    "id": f"gid://shopify/DraftOrder/{uuid4().int}",
                    "invoiceUrl": "/pages/payment-preview?"
                    + urlencode({"order": tags[0]}),
                    "reserveInventoryUntil": data["reserveInventoryUntil"],
                },
                "userErrors": [],
            }
        }


def create_draft(transport, payload):
    result = transport.execute(CREATE, {"input": payload}, attempts=1)[
        "draftOrderCreate"
    ]
    draft = result["draftOrder"]
    if result["userErrors"] or not (
        draft and draft["id"] and draft["invoiceUrl"] and draft["reserveInventoryUntil"]
    ):
        raise ApiError("service_paused")
    return draft
