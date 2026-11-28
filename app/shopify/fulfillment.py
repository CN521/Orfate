from app.shopify.mutations import gid

CREATE = """
mutation OrfateShipment($fulfillment: FulfillmentInput!) {
  fulfillmentCreate(fulfillment: $fulfillment) {
    fulfillment { id status trackingInfo { company number } }
    userErrors { field message }
  }
}
"""


def fulfillment_group(fulfillment_order, line_ids):
    return {
        "fulfillmentOrderId": gid(fulfillment_order, "FulfillmentOrder"),
        "fulfillmentOrderLineItems": [
            {"id": gid(line, "FulfillmentOrderLineItem"), "quantity": 1}
            for line in line_ids
        ],
    }


def fulfillment_input(fulfillment_order, line_ids, carrier, tracking):
    return {
        "lineItemsByFulfillmentOrder": [fulfillment_group(fulfillment_order, line_ids)],
        "notifyCustomer": False,
        "trackingInfo": {"company": carrier, "number": tracking},
    }


class LocalFulfillmentTransport:
    """Projects local order items into synthetic fulfillment-order line IDs."""

    def create(self, shipment_id, order_id, item_ids, carrier, tracking):
        gid(order_id, "Order")
        payload = fulfillment_input(
            f"gid://shopify/FulfillmentOrder/{shipment_id}",
            [
                f"gid://shopify/FulfillmentOrderLineItem/{item_id}"
                for item_id in item_ids
            ],
            carrier,
            tracking,
        )
        return self.execute(CREATE, {"fulfillment": payload}, shipment_id)

    def execute(self, query, variables, shipment_id):
        if (
            query != CREATE
            or not variables["fulfillment"]["lineItemsByFulfillmentOrder"]
        ):
            raise ValueError("Invalid local fulfillment")
        return f"gid://shopify/Fulfillment/{shipment_id}"
