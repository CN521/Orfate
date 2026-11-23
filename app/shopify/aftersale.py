from decimal import Decimal

from app.shopify.mutations import gid

REFUND = """
mutation OrfateAfterSaleRefund($input: RefundInput!, $key: String!) {
  refundCreate(input: $input) @idempotent(key: $key) {
    refund { id }
    userErrors { field message }
  }
}
"""


class LocalAfterSaleTransport:
    def refund(self, case, order, item, currency, amount):
        order_id = gid(order, "Order")
        payload = {
            "orderId": order_id,
            "currency": currency,
            "allowOverRefunding": False,
            "notify": False,
            "refundLineItems": [
                {
                    "lineItemId": gid(item, "LineItem"),
                    "quantity": 1,
                    "restockType": "NO_RESTOCK",
                }
            ],
            "transactions": [
                {
                    "orderId": order_id,
                    "kind": "REFUND",
                    "gateway": "bogus",
                    "amount": str(Decimal(amount).scaleb(-2)),
                }
            ],
        }
        return self.execute(REFUND, {"input": payload, "key": case})

    def execute(self, query, variables):
        if (
            query != REFUND
            or Decimal(variables["input"]["transactions"][0]["amount"]) < 0
        ):
            raise ValueError("Invalid local refund")
        return "local-refund-" + variables["key"].lower()
