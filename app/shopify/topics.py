import re

from app.shopify.mutations import gid

EMAIL_CONSENT = "customers_email_marketing_consent/update"
ORDERS_PAID = "orders/paid"
FULFILLMENT_UPDATE = "fulfillments/update"
CUSTOMERS_DATA_REQUEST = "customers/data_request"
CUSTOMERS_REDACT = "customers/redact"
SHOP_REDACT = "shop/redact"
COMPLIANCE_TOPICS = frozenset((CUSTOMERS_DATA_REQUEST, CUSTOMERS_REDACT, SHOP_REDACT))
TOPICS = {
    ORDERS_PAID: ("Order", "id"),
    FULFILLMENT_UPDATE: ("Fulfillment", "id"),
    CUSTOMERS_DATA_REQUEST: ("Customer", "customer"),
    CUSTOMERS_REDACT: ("Customer", "customer"),
    SHOP_REDACT: ("Shop", "shop_id"),
    **{
        f"products/{verb}": ("Product", "id") for verb in ("create", "update", "delete")
    },
    **{
        f"inventory_levels/{verb}": ("InventoryItem", "inventory_item_id")
        for verb in ("update", "connect", "disconnect")
    },
    **{
        f"customers/{verb}": ("Customer", "id")
        for verb in ("create", "update", "delete")
    },
    EMAIL_CONSENT: ("Customer", "id"),
    **{
        f"discounts/{verb}": ("DiscountNode", "id")
        for verb in ("create", "update", "delete")
    },
}


def resource(topic, body):
    if topic not in TOPICS:
        return None
    kind, key = TOPICS[topic]
    if topic in (CUSTOMERS_DATA_REQUEST, CUSTOMERS_REDACT):
        customer = body.get("customer")
        identifier = (
            customer.get("id")
            if isinstance(customer, dict)
            else body.get("customer_id")
        )
        return gid(f"gid://shopify/{kind}/{identifier}", kind)
    if topic == SHOP_REDACT:
        return gid(f"gid://shopify/{kind}/{body.get('shop_id')}", kind)
    primary = body.get("admin_graphql_api_id") if key == "id" else None
    if kind == "DiscountNode" and isinstance(primary, str):
        value = primary.rsplit("/", 1)[-1]
        return gid(f"gid://shopify/{kind}/{value}", kind)
    if primary:
        return gid(primary, kind)
    identifier = (
        body.get(key)
        if topic != EMAIL_CONSENT
        else body.get("customer_id") or body.get("id")
    )
    return gid(f"gid://shopify/{kind}/{identifier}", kind)


def paid_order_reference(body):
    tags = body.get("tags")
    if body.get("financial_status") != "paid" or not isinstance(tags, str):
        return None
    return order_reference(tags.split(","))


def order_reference(tags):
    if not isinstance(tags, list):
        return None
    references = {
        tag.strip()
        for tag in tags
        if isinstance(tag, str) and re.fullmatch(r"OF-[A-F0-9]{32}", tag.strip())
    }
    return references.pop() if len(references) == 1 else None


def fulfillment_state(body):
    state = body.get("shipment_status")
    if state in ("in_transit", "out_for_delivery"):
        return "in_transit"
    return "delivered" if state == "delivered" else None
