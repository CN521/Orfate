"""Map a packed Orfate order to Shopify fulfillment lines and verify its receipt."""

from collections import defaultdict
from dataclasses import dataclass

from app.shopify.client import ShopifyError
from app.shopify.fulfillment import fulfillment_group
from app.shopify.mutations import gid
from app.shopify.topics import order_reference

GROUPS = """query OrfateFulfillmentOrders($id: ID!, $after: String) {
  order(id: $id) { id tags cancelledAt fulfillmentOrders(first: 25, after: $after) {
    nodes { id status supportedActions { action } assignedLocation { location { id } } }
    pageInfo { hasNextPage endCursor }
  } }
}"""
LINES = """query OrfateFulfillmentLines($id: ID!, $after: String) {
  fulfillmentOrder(id: $id) { id orderId lineItems(first: 100, after: $after) {
    nodes { id totalQuantity remainingQuantity lineItem { id variant { id } customAttributes { key value } } }
    pageInfo { hasNextPage endCursor }
  } }
}"""
CREATE = """mutation OrfateShipOrder($input: FulfillmentInput!) {
  fulfillmentCreate(fulfillment: $input) { fulfillment { id } userErrors { field } }
}"""
LIST = """query OrfateExistingFulfillments($id: ID!) {
  order(id: $id) { id tags fulfillments(first: 50) { id trackingInfo { company number } } }
}"""
READ = """query OrfateFulfillmentReceipt($id: ID!, $after: String) {
  fulfillment(id: $id) { id order { id } location { id } status displayStatus trackingInfo { company number }
    fulfillmentLineItems(first: 100, after: $after) {
      nodes { quantity lineItem { id } } pageInfo { hasNextPage endCursor }
    }
  }
}"""


@dataclass(frozen=True)
class FulfillmentReceipt:
    id: str
    delivery_status: str | None


def _order(data, order_id, reference):
    order = data.get("order")
    if (
        not isinstance(order, dict)
        or order.get("id") != order_id
        or order_reference(order.get("tags")) != reference
    ):
        raise ShopifyError("shopify_fulfillment_order_mismatch")
    return order


def _page_rows(load):
    cursor = None
    seen = set()
    for _ in range(6):
        page = load(cursor)
        rows = page["nodes"]
        info = page["pageInfo"]
        if not isinstance(rows, list):
            raise ShopifyError("shopify_fulfillment_response_invalid")
        yield from rows
        if info["hasNextPage"] is False:
            return
        cursor = info["endCursor"]
        if not isinstance(cursor, str) or not cursor or cursor in seen:
            raise ShopifyError("shopify_fulfillment_cursor_invalid")
        seen.add(cursor)
    raise ShopifyError("shopify_fulfillment_page_limit")


def _tracks(row, carrier, tracking):
    entry = row.get("trackingInfo")
    return (
        isinstance(entry, list)
        and len(entry) == 1
        and (entry[0].get("company") or "").casefold() == carrier.casefold()
        and entry[0].get("number") == tracking
    )


class ShopifyFulfillmentTransport:
    def __init__(self, client):
        self.client = client

    def plan(self, order_id, reference, location, request):
        gid(order_id, "Order")
        gid(location, "Location")

        def groups(after):
            data = self.client.execute(
                GROUPS, {"id": order_id, "after": after}, attempts=1
            )
            order = _order(data, order_id, reference)
            if "cancelledAt" not in order or order["cancelledAt"] is not None:
                raise ShopifyError("shopify_fulfillment_order_mismatch")
            return order["fulfillmentOrders"]

        expected = {str(unit["unit"]): unit for unit in request["items"]}
        assigned = defaultdict(list)
        mapped = {}
        all_remote = set()
        try:
            candidates = list(_page_rows(groups))
            if not candidates:
                raise ShopifyError(
                    "shopify_fulfillment_orders_not_visible", retryable=True
                )
            for group in candidates:
                if group["status"] in {"CANCELLED", "CLOSED", "INCOMPLETE"}:
                    continue
                if (group["assignedLocation"]["location"] or {}).get(
                    "id"
                ) != location or not any(
                    action["action"] == "CREATE_FULFILLMENT"
                    for action in group["supportedActions"]
                ):
                    raise ShopifyError("shopify_fulfillment_location_or_action")
                group_id = gid(group["id"], "FulfillmentOrder")

                def lines(after, group_id=group_id):
                    data = self.client.execute(
                        LINES, {"id": group_id, "after": after}, attempts=1
                    )
                    row = data["fulfillmentOrder"]
                    if row["id"] != group_id or row["orderId"] != order_id:
                        raise ShopifyError("shopify_fulfillment_order_mismatch")
                    return row["lineItems"]

                for line in _page_rows(lines):
                    if line["remainingQuantity"] == 0:
                        continue
                    item = line["lineItem"]
                    labels = [
                        entry["value"]
                        for entry in item["customAttributes"]
                        if entry["key"] == "_orfate_unit"
                    ]
                    unit = expected.pop(labels[0], None) if len(labels) == 1 else None
                    item_id = gid(item["id"], "LineItem")
                    if (
                        unit is None
                        or item_id in all_remote
                        or line["remainingQuantity"] != 1
                        or line["totalQuantity"] != 1
                        or (item["variant"] or {}).get("id") != unit["variant"]
                    ):
                        raise ShopifyError("shopify_fulfillment_lines_mismatch")
                    all_remote.add(item_id)
                    mapped[str(unit["id"])] = item_id
                    assigned[group_id].append(line["id"])
        except (KeyError, TypeError, ValueError):
            raise ShopifyError("shopify_fulfillment_response_invalid") from None
        if expected or not assigned:
            raise ShopifyError("shopify_fulfillment_lines_mismatch")
        carrier, tracking = request["carrier"], request["tracking"]
        payload = {
            "lineItemsByFulfillmentOrder": [
                fulfillment_group(group, sorted(ids))
                for group, ids in sorted(assigned.items())
            ],
            "notifyCustomer": False,
            "trackingInfo": {"company": carrier, "number": tracking},
        }
        return {"mapped": mapped, "input": payload}

    def submit(self, plan):
        data = self.client.execute(CREATE, {"input": plan["input"]}, attempts=1)
        result = data.get("fulfillmentCreate")
        try:
            if result["userErrors"] == []:
                return gid(result["fulfillment"]["id"], "Fulfillment")
        except (KeyError, TypeError, ValueError):
            pass
        raise ShopifyError("shopify_fulfillment_create_unconfirmed", retryable=True)

    def recover(self, order_id, reference, location, plan, *, remote_id=None):
        carrier = plan["input"]["trackingInfo"]["company"]
        tracking = plan["input"]["trackingInfo"]["number"]
        try:
            if remote_id is None:
                data = self.client.execute(LIST, {"id": order_id}, attempts=1)
                rows = _order(data, order_id, reference)["fulfillments"]
                if not isinstance(rows, list) or len(rows) >= 50:
                    raise ShopifyError("shopify_fulfillment_lookup_ambiguous")
                matches = [row["id"] for row in rows if _tracks(row, carrier, tracking)]
                if not matches:
                    return None
                if len(matches) != 1:
                    raise ShopifyError("shopify_fulfillment_lookup_ambiguous")
                remote_id = matches[0]

            receipt_status = None

            def details(after):
                nonlocal receipt_status
                data = self.client.execute(
                    READ,
                    {"id": gid(remote_id, "Fulfillment"), "after": after},
                    attempts=1,
                )
                row = data["fulfillment"]
                if row is None:
                    raise ShopifyError(
                        "shopify_fulfillment_not_visible", retryable=True
                    )
                if (
                    row["id"] != remote_id
                    or row["order"]["id"] != order_id
                    or (row["location"] or {}).get("id") != location
                    or not _tracks(row, carrier, tracking)
                ):
                    raise ShopifyError("shopify_fulfillment_receipt_mismatch")
                if row["status"] != "SUCCESS":
                    raise ShopifyError(
                        "shopify_fulfillment_remote_status",
                        retryable=row["status"] in {"OPEN", "PENDING"},
                    )
                receipt_status = row.get("displayStatus")
                return row["fulfillmentLineItems"]

            actual = [
                (gid(line["lineItem"]["id"], "LineItem"), line["quantity"])
                for line in _page_rows(details)
            ]
            if sorted(actual) != sorted(
                (item_id, 1) for item_id in plan["mapped"].values()
            ):
                raise ShopifyError("shopify_fulfillment_lines_mismatch")
        except (AttributeError, KeyError, TypeError, ValueError):
            raise ShopifyError("shopify_fulfillment_response_invalid") from None
        shipping = {"IN_TRANSIT": "in_transit", "DELIVERED": "delivered"}.get(
            receipt_status
        )
        return FulfillmentReceipt(remote_id, shipping)
