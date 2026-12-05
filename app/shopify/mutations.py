import re
from decimal import Decimal, InvalidOperation

from app.shopify.client import ShopifyError

INVENTORY_ADJUST = """mutation Adjust($input: InventoryAdjustQuantitiesInput!, $key: String!) {
 inventoryAdjustQuantities(input: $input) @idempotent(key: $key) {
   inventoryAdjustmentGroup { changes { name quantityAfterChange } } userErrors { code field }
 }
}"""
INVENTORY_SET = """mutation Count($input: InventorySetQuantitiesInput!, $key: String!) {
 inventorySetQuantities(input: $input) @idempotent(key: $key) {
   inventoryAdjustmentGroup { changes { name quantityAfterChange } } userErrors { code field }
 }
}"""
PRODUCT_UPDATE = """mutation Status($product: ProductUpdateInput!) {
 productUpdate(product: $product) { product { id status } userErrors { field } }
}"""
VARIANT_UPDATE = """mutation Variant($productId: ID!, $variants: [ProductVariantsBulkInput!]!) {
 productVariantsBulkUpdate(productId: $productId, variants: $variants) {
   productVariants { id price inventoryItem { sku } } userErrors { code field }
 }
}"""
METAFIELDS = """mutation OrfateIdentifier($metafields: [MetafieldsSetInput!]!) {
 metafieldsSet(metafields: $metafields) { metafields { key value } userErrors { code field } }
}"""
PUBLISH = """mutation Publish($id:ID!,$input:[PublicationInput!]!) {
 publishablePublish(id:$id,input:$input) { userErrors {field} }
}"""
UNPUBLISH = """mutation Unpublish($id:ID!,$input:[PublicationInput!]!) {
 publishableUnpublish(id:$id,input:$input) { userErrors {field} }
}"""
SELLABLE_STATUSES = {"ACTIVE", "UNLISTED"}
PRODUCT_STATUSES = SELLABLE_STATUSES | {"ARCHIVED", "DRAFT"}
REVERSIBLE_VALUES = {"variant_price", "product_status", "publication"}
DISCOUNT_TYPES = {
    "DiscountAutomaticBasic": ("DiscountAutomaticNode", "discountAutomaticDeactivate"),
    "DiscountAutomaticBxgy": ("DiscountAutomaticNode", "discountAutomaticDeactivate"),
    "DiscountAutomaticFreeShipping": (
        "DiscountAutomaticNode",
        "discountAutomaticDeactivate",
    ),
    "DiscountCodeBasic": ("DiscountCodeNode", "discountCodeDeactivate"),
    "DiscountCodeBxgy": ("DiscountCodeNode", "discountCodeDeactivate"),
    "DiscountCodeFreeShipping": ("DiscountCodeNode", "discountCodeDeactivate"),
}
WRITE_FIELDS = {
    "inventory_adjust": {"target", "value", "location"},
    "inventory_set": {"target", "value", "location", "expected"},
    "product_status": {"target", "value"},
    "publication": {"target", "value", "publication"},
    "variant_price": {"target", "value", "product"},
    "variant_sku": {"target", "value", "product"},
    "product_code": {"target", "value"},
    "customer_id": {"target", "value"},
    "discount_disable": {"target", "value"},
    "product_upsert": {
        "target",
        "product_id",
        "title",
        "description",
        "tags",
        "media_ids",
        "variants",
    },
}


def can_disable_discount(expected, observed):
    return (
        (expected is None or expected == {"disabled": True})
        and isinstance(observed, dict)
        and observed.get("__typename") in DISCOUNT_TYPES
        and observed.get("status") in {"ACTIVE", "SCHEDULED"}
    )


def gid(value, resource):
    if not isinstance(value, str) or not re.fullmatch(
        rf"gid://shopify/{resource}/[1-9][0-9]{{0,23}}", value
    ):
        raise ValueError(f"Invalid Shopify {resource} ID")
    return value


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", value):
        raise ValueError("Invalid Orfate identifier")
    return value


def money(value):
    try:
        amount = Decimal(str(value))
        if not amount.is_finite() or amount < 0 or amount > 10**9:
            raise ValueError("Invalid Shopify price")
        return format(amount.normalize(), "f")
    except InvalidOperation as error:
        raise ValueError("Invalid Shopify price") from error


def usd_minor(money_bag):
    try:
        data = money_bag["presentmentMoney"]
        if data["currencyCode"] != "USD":
            raise ValueError("Expected USD presentment money")
        amount = Decimal(data["amount"])
    except (InvalidOperation, KeyError, TypeError) as error:
        raise ValueError("Invalid Shopify presentment money") from error
    if not amount.is_finite() or not 0 <= amount <= 10**9:
        raise ValueError("Invalid Shopify amount")
    cents = int(amount * 100)
    if amount != Decimal(cents).scaleb(-2):
        raise ValueError("Shopify amount must be exact to the cent")
    return cents


def mutation(action, payload, key):
    fields = payload.keys()
    if action == "variant_price" and "catalog_cost_confirmation" in fields:
        if type(payload["catalog_cost_confirmation"]) is not bool:
            raise ValueError("Invalid Shopify cost confirmation")
        fields = fields - {"catalog_cost_confirmation"}
    if action in REVERSIBLE_VALUES and "undo_expected" in fields:
        expected = payload["undo_expected"]
        if action == "variant_price":
            money(expected)
        elif action == "product_status" and expected not in PRODUCT_STATUSES:
            raise ValueError("Invalid previous product status")
        elif action == "publication" and type(expected) is not bool:
            raise ValueError("Invalid previous publication state")
        local = payload.get("undo_local")
        if type(local) is not (int if action == "variant_price" else bool):
            raise ValueError("Invalid local undo guard")
        fields = fields - {"undo_expected", "undo_local"}
    if action not in WRITE_FIELDS or fields != WRITE_FIELDS[action]:
        raise ValueError("Invalid Shopify write fields")
    if action == "product_upsert":
        target = payload["target"]
        if not isinstance(target, str) or not target.startswith("local:product:"):
            raise ValueError("Invalid product_upsert target")
        if type(payload["product_id"]) is not int or payload["product_id"] <= 0:
            raise ValueError("Invalid product_upsert product_id")
        if not isinstance(payload["title"], str) or not payload["title"].strip():
            raise ValueError("Invalid product_upsert title")
        if not isinstance(payload["description"], str):
            raise ValueError("Invalid product_upsert description")
        if not isinstance(payload["tags"], list) or not isinstance(
            payload["media_ids"], list
        ):
            raise ValueError("Invalid product_upsert lists")
        if any(type(mid) is not int or mid <= 0 for mid in payload["media_ids"]):
            raise ValueError("Invalid product_upsert media_ids")
        if not isinstance(payload["variants"], list):
            raise ValueError("Invalid product_upsert variants")
        return ("", {}, "productUpsert")
    if action == "discount_disable":
        target = gid(payload["target"], "DiscountNode")
        kind = DISCOUNT_TYPES.get(payload["value"])
        if kind is None:
            raise ValueError("Unsupported Shopify discount type")
        resource, field = kind
        return (
            f"mutation DiscountDisable($id:ID!) {{ {field}(id:$id) {{ userErrors {{ field }} }} }}",
            {"id": f"gid://shopify/{resource}/{target.rsplit('/', 1)[-1]}"},
            field,
        )
    if action in {"inventory_adjust", "inventory_set"}:
        item = gid(payload["target"], "InventoryItem")
        location = gid(payload["location"], "Location")
        change = {"inventoryItemId": item, "locationId": location}
        values = {
            "name": "available",
            "reason": "correction",
            "referenceDocumentUri": f"orfate://stock/{key}",
        }
        value = payload["value"]
        if type(value) is not int or not -(2**31) <= value < 2**31:
            raise ValueError("Invalid inventory amount")
        if action == "inventory_adjust":
            if value == 0:
                raise ValueError("Inventory adjustment must be nonzero")
            return (
                INVENTORY_ADJUST,
                {
                    "input": values
                    | {
                        "changes": [
                            change | {"delta": value, "changeFromQuantity": None}
                        ],
                    },
                    "key": key,
                },
                "inventoryAdjustQuantities",
            )
        before = payload["expected"]
        if type(before) is not int or not -(2**31) <= before < 2**31:
            raise ValueError("Inventory count requires the previous quantity")
        return (
            INVENTORY_SET,
            {
                "input": values
                | {
                    "quantities": [
                        change
                        | {
                            "quantity": value,
                            "changeFromQuantity": before,
                        }
                    ]
                },
                "key": key,
            },
            "inventorySetQuantities",
        )
    if action == "product_status":
        status = payload["value"]
        if status not in PRODUCT_STATUSES:
            raise ValueError("Invalid product status")
        return (
            PRODUCT_UPDATE,
            {"product": {"id": gid(payload["target"], "Product"), "status": status}},
            "productUpdate",
        )
    if action == "publication":
        value = payload["value"]
        if type(value) is not bool:
            raise ValueError("Invalid publication state")
        return (
            (PUBLISH if value else UNPUBLISH),
            {
                "id": gid(payload["target"], "Product"),
                "input": [
                    {"publicationId": gid(payload["publication"], "Publication")}
                ],
            },
            "publishablePublish" if value else "publishableUnpublish",
        )
    if action in {"variant_price", "variant_sku"}:
        entry = {"id": gid(payload["target"], "ProductVariant")}
        if action == "variant_price":
            entry["price"] = money(payload["value"])
        else:
            entry["inventoryItem"] = {"sku": identifier(payload["value"])}
        return (
            VARIANT_UPDATE,
            {"productId": gid(payload["product"], "Product"), "variants": [entry]},
            "productVariantsBulkUpdate",
        )
    if action in {"product_code", "customer_id"}:
        resource, metafield = (
            ("Product", "product_code")
            if action == "product_code"
            else ("Customer", "customer_id")
        )
        return (
            METAFIELDS,
            {
                "metafields": [
                    {
                        "ownerId": gid(payload["target"], resource),
                        "namespace": "orfate",
                        "key": metafield,
                        "type": "single_line_text_field",
                        "value": identifier(payload["value"]),
                    }
                ]
            },
            "metafieldsSet",
        )
    raise ValueError("Unknown Shopify write")


def execute_mutation(client, action, payload, key):
    query, variables, field = mutation(action, payload, key)
    result = client.execute(query, variables, attempts=1).get(field)
    if not isinstance(result, dict):
        raise ShopifyError("shopify_mutation_response", retryable=True)
    if result.get("userErrors"):
        codes = {entry.get("code") for entry in result["userErrors"]}
        if "CHANGE_FROM_QUANTITY_STALE" in codes:
            raise ShopifyError("inventory_count_stale")
        if codes & {"IDEMPOTENCY_CONCURRENT_REQUEST", "IDEMPOTENCY_IN_PROGRESS"}:
            raise ShopifyError("shopify_write_busy", retryable=True)
        raise ShopifyError("shopify_write_rejected")
    if action.startswith("inventory_"):
        for change in (result.get("inventoryAdjustmentGroup") or {}).get("changes", []):
            if (
                change["name"] == "available"
                and type(change.get("quantityAfterChange")) is int
            ):
                return change["quantityAfterChange"]
        return None
    if action == "discount_disable":
        return {"disabled": True}
    return payload["value"]
