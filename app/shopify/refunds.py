"""Create and verify USD refunds against Shopify's original payment transaction."""

from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

from app.shopify.client import ShopifyError
from app.shopify.mutations import gid, usd_minor
from app.shopify.topics import order_reference

MONEY_FIELDS = "presentmentMoney { amount currencyCode }"
TRANSACTION_FIELDS = f"""id kind status gateway amountSet {{ {MONEY_FIELDS} }}
    parentTransaction {{ id }}"""
REFUND_FIELDS = f"""id note order {{ id }} totalRefundedSet {{ {MONEY_FIELDS} }}
    transactions(first: 2) {{ nodes {{ {TRANSACTION_FIELDS} }} pageInfo {{ hasNextPage }} }}"""
LINE_FIELDS = """nodes { id refundableQuantity customAttributes { key value } variant { id } }
    pageInfo { hasNextPage endCursor }"""
CONTEXT = f"""query OrfateRefundContext($id: ID!, $withLines: Boolean!) {{
    order(id: $id) {{
        id tags refundable totalReceivedSet {{ {MONEY_FIELDS} }} totalRefundedSet {{ {MONEY_FIELDS} }}
        refunds {{ id note }}
        transactions(first: 100) {{ {TRANSACTION_FIELDS} }}
        lineItems(first: 100) @include(if: $withLines) {{
            {LINE_FIELDS}
        }}
    }}
}}"""
LINE_PAGE = f"""query OrfateRefundLines($id: ID!, $after: String!) {{
    order(id: $id) {{ id tags lineItems(first: 100, after: $after) {{ {LINE_FIELDS} }} }}
}}"""
LOOKUP = """query OrfateFindRefund($id: ID!) {
    order(id: $id) { id tags refunds { id note } }
}"""
CREATE = f"""mutation OrfateRefund($input: RefundInput!, $key: String!) {{
    refundCreate(input: $input) @idempotent(key: $key) {{
        refund {{ {REFUND_FIELDS} }} userErrors {{ field }}
    }}
}}"""
READ = (
    f"""query OrfateReadRefund($id: ID!) {{ refund(id: $id) {{ {REFUND_FIELDS} }} }}"""
)
CANCELLATION = """query OrfateOrderCancellation($id: ID!) {
    order(id: $id) { id tags cancelledAt displayFulfillmentStatus
        totalRefundedSet { presentmentMoney { amount currencyCode } }
    }
}"""
CANCEL = """mutation OrfateCancelOrder($id: ID!) {
    orderCancel(orderId: $id, refundMethod: {originalPaymentMethodsRefund: false},
        restock: false, notifyCustomer: false, reason: CUSTOMER) {
        job { id } orderCancelUserErrors { code }
    }
}"""
UNSETTLED = {"AWAITING_RESPONSE", "PENDING", "UNKNOWN"}


@dataclass(frozen=True)
class RefundObservation:
    id: str
    status: str


def refund_note(key):
    return f"Orfate refund {UUID(str(key))}"


def _order(data, shopify_order_id, reference):
    order = data.get("order")
    if not isinstance(order, dict) or order.get("id") != shopify_order_id:
        raise ShopifyError("shopify_refund_order_missing")
    tags = order.get("tags")
    if order_reference(tags) != reference or not reference or reference not in tags:
        raise ShopifyError("shopify_refund_reference_mismatch")
    return order


def _find_refund(order, key):
    try:
        refunds, note = order["refunds"], refund_note(key)
        if not isinstance(refunds, list):
            raise TypeError
        matches = [
            gid(refund["id"], "Refund") for refund in refunds if refund["note"] == note
        ]
    except (KeyError, TypeError, ValueError):
        raise ShopifyError("shopify_refund_response_invalid") from None
    if len(matches) > 1:
        raise ShopifyError("shopify_refund_reference_ambiguous")
    return matches[0] if matches else None


def _observation(refund, payload, *, remote_id=None):
    try:
        refund_id = gid(refund["id"], "Refund")
        expected = payload["transactions"][0]
        cents = int(Decimal(expected["amount"]) * 100)
        if (
            (remote_id and refund_id != remote_id)
            or refund["order"]["id"] != payload["orderId"]
            or refund["note"] != payload["note"]
        ):
            raise ShopifyError("shopify_refund_reference_mismatch")
        recorded = usd_minor(refund["totalRefundedSet"])
        transactions = refund["transactions"]
        nodes = transactions["nodes"]
        if (
            transactions["pageInfo"]["hasNextPage"] is not False
            or not isinstance(nodes, list)
            or len(nodes) > 1
        ):
            raise ShopifyError("shopify_refund_transactions_ambiguous")
        if not nodes:
            if recorded not in (0, cents):
                raise ShopifyError("shopify_refund_amount_mismatch")
            return RefundObservation(refund_id, "pending")
        transaction = nodes[0]
        if (
            transaction["kind"] != "REFUND"
            or transaction["gateway"] != expected["gateway"]
            or transaction["parentTransaction"]["id"] != expected["parentId"]
            or usd_minor(transaction["amountSet"]) != cents
        ):
            raise ShopifyError("shopify_refund_transaction_mismatch")
        status = transaction["status"]
    except (KeyError, IndexError, TypeError, ValueError):
        raise ShopifyError("shopify_refund_response_invalid") from None
    if status == "SUCCESS":
        if recorded != cents:
            raise ShopifyError("shopify_refund_amount_mismatch")
        return RefundObservation(refund_id, "succeeded")
    if status in UNSETTLED:
        if recorded not in (0, cents):
            raise ShopifyError("shopify_refund_amount_mismatch")
        return RefundObservation(refund_id, "pending")
    raise ShopifyError("shopify_refund_transaction_failed")


class ShopifyRefundTransport:
    def __init__(self, client):
        self.client = client

    def prepare(
        self,
        shopify_order_id,
        reference,
        key,
        *,
        amount,
        paid,
        refunded,
        line_id=None,
        unit_no=None,
        variant_gid=None,
    ):
        order_id = gid(shopify_order_id, "Order")
        if any(type(value) is not int for value in (amount, paid, refunded)) or not (
            0 < amount <= paid - refunded and 0 <= refunded <= paid
        ):
            raise ValueError("Invalid refund amounts")
        note = refund_note(key)
        if line_id is not None:
            gid(line_id, "LineItem")
        data = self.client.execute(
            CONTEXT,
            {"id": order_id, "withLines": line_id is not None or unit_no is not None},
            attempts=1,
        )
        order = _order(data, order_id, reference)
        if _find_refund(order, key):
            raise ShopifyError("shopify_refund_reference_exists")
        try:
            if not (
                order["refundable"] is True
                and usd_minor(order["totalReceivedSet"]) == paid
                and usd_minor(order["totalRefundedSet"]) == refunded
            ):
                raise ShopifyError("shopify_refund_balance_mismatch")
            transactions = order["transactions"]
            if not isinstance(transactions, list) or len(transactions) >= 100:
                raise ShopifyError("shopify_refund_transactions_ambiguous")
            if any(
                t["kind"] == "REFUND" and t["status"] in UNSETTLED for t in transactions
            ):
                raise ShopifyError("shopify_refund_unsettled", retryable=True)
            captured = [
                t
                for t in transactions
                if t["kind"] in {"SALE", "CAPTURE"} and t["status"] == "SUCCESS"
            ]
            if len(captured) != 1 or usd_minor(captured[0]["amountSet"]) != paid:
                raise ShopifyError("shopify_refund_capture_ambiguous")
            capture = captured[0]
            gateway = capture["gateway"]
            if not isinstance(gateway, str) or not gateway or len(gateway) > 100:
                raise ShopifyError("shopify_refund_gateway_invalid")
            parent = gid(capture["id"], "OrderTransaction")
            if line_id or unit_no is not None:
                line_id = self._refund_line(
                    order, reference, line_id, unit_no, variant_gid
                )
        except (KeyError, TypeError, ValueError):
            raise ShopifyError("shopify_refund_response_invalid") from None
        payload = {
            "orderId": order_id,
            "currency": "USD",
            "allowOverRefunding": False,
            "notify": False,
            "note": note,
            "transactions": [
                {
                    "orderId": order_id,
                    "kind": "REFUND",
                    "gateway": gateway,
                    "parentId": parent,
                    "amount": str(Decimal(amount).scaleb(-2)),
                }
            ],
        }
        if line_id:
            payload["refundLineItems"] = [
                {"lineItemId": line_id, "quantity": 1, "restockType": "NO_RESTOCK"}
            ]
        return payload

    def _refund_line(self, order, reference, line_id, unit_no, variant_gid):
        page = order["lineItems"]
        matches = []
        cursors = set()
        for _ in range(5):
            for line in page["nodes"]:
                if unit_no is None:
                    if line["id"] == line_id:
                        matches.append(line)
                    continue
                labels = [
                    entry["value"]
                    for entry in line["customAttributes"]
                    if entry["key"] == "_orfate_unit"
                ]
                if str(unit_no) in labels:
                    if labels != [str(unit_no)]:
                        raise ShopifyError("shopify_refund_line_unavailable")
                    matches.append(line)
            if page["pageInfo"]["hasNextPage"] is False:
                break
            cursor = page["pageInfo"]["endCursor"]
            if not isinstance(cursor, str) or not cursor or cursor in cursors:
                raise ShopifyError("shopify_refund_line_unavailable")
            cursors.add(cursor)
            data = self.client.execute(
                LINE_PAGE, {"id": order["id"], "after": cursor}, attempts=1
            )
            page = _order(data, order["id"], reference)["lineItems"]
        else:
            raise ShopifyError("shopify_refund_line_unavailable")
        if len(matches) != 1:
            raise ShopifyError("shopify_refund_line_unavailable")
        match = matches[0]
        if (
            match["refundableQuantity"] < 1
            or (line_id and match["id"] != line_id)
            or (variant_gid and (match.get("variant") or {}).get("id") != variant_gid)
        ):
            raise ShopifyError("shopify_refund_line_unavailable")
        return gid(match["id"], "LineItem")

    def submit(self, payload, key):
        if payload["note"] != refund_note(key):
            raise ValueError("Refund plan and idempotency key differ")
        data = self.client.execute(
            CREATE, {"input": payload, "key": str(key)}, attempts=1
        )
        result = data.get("refundCreate")
        if (
            not isinstance(result, dict)
            or not isinstance(result.get("userErrors"), list)
            or not result.get("refund")
        ):
            # This includes concurrent idempotency responses, which have no refund ID.
            raise ShopifyError("shopify_refund_unconfirmed", retryable=True)
        if result["userErrors"]:
            raise ShopifyError("shopify_refund_unconfirmed", retryable=True)
        return _observation(result["refund"], payload)

    def reconcile(self, payload, reference, key, *, remote_id=None):
        if payload["note"] != refund_note(key):
            raise ValueError("Refund plan and idempotency key differ")
        if remote_id is None:
            order_id = payload["orderId"]
            data = self.client.execute(LOOKUP, {"id": order_id}, attempts=1)
            remote_id = _find_refund(_order(data, order_id, reference), key)
            if remote_id is None:
                return None
        data = self.client.execute(READ, {"id": gid(remote_id, "Refund")}, attempts=1)
        if "refund" not in data:
            raise ShopifyError("shopify_refund_response_invalid")
        if data["refund"] is None:
            raise ShopifyError("shopify_refund_not_visible", retryable=True)
        return _observation(data["refund"], payload, remote_id=remote_id)

    def cancellation_state(self, order_id, reference, *, expected_refund):
        data = self.client.execute(
            CANCELLATION, {"id": gid(order_id, "Order")}, attempts=1
        )
        order = _order(data, order_id, reference)
        if "cancelledAt" not in order or "displayFulfillmentStatus" not in order:
            raise ShopifyError("shopify_order_cancellation_response")
        try:
            refunded = usd_minor(order["totalRefundedSet"])
        except (KeyError, ValueError):
            raise ShopifyError("shopify_order_cancellation_response") from None
        if refunded != expected_refund:
            raise ShopifyError(
                "shopify_order_cancellation_balance",
                retryable=refunded < expected_refund,
            )
        if order["cancelledAt"]:
            return "closed"
        if order["displayFulfillmentStatus"] == "UNFULFILLED":
            return "open"
        return "blocked"

    def cancel_without_refund(self, order_id):
        data = self.client.execute(CANCEL, {"id": gid(order_id, "Order")}, attempts=1)
        entry = data.get("orderCancel")
        if (
            not isinstance(entry, dict)
            or entry.get("orderCancelUserErrors") != []
            or not isinstance(entry.get("job"), dict)
            or not entry["job"].get("id")
        ):
            raise ShopifyError("shopify_order_cancellation_unconfirmed")
