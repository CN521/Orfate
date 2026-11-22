"""Serialize explicitly selected business fields according to their field groups."""

FIELD_GROUPS = {
    "field.cost": {
        "unit_cost_minor",
        "production_cost_minor",
        "purchase_price_minor",
        "unit_price_minor",
        "currency",
    },
    "field.supplier": {
        "supplier_id",
        "supplier_name",
        "supplier_contact",
        "supplier_location",
        "minimum_order_quantity",
    },
    "field.margin": {"profit_minor", "gross_profit_minor", "margin", "gross_margin"},
    "field.contact": {"email", "phone", "address", "shipping_address"},
    "field.birth": {"birth", "birth_date", "birth_time", "birth_place"},
}

FIELD_PERMISSION = {
    field: group for group, fields in FIELD_GROUPS.items() for field in fields
}

SENSITIVE_ACTIONS = {
    "action.birth.full",
    "action.customer.export",
    "action.customer.delete",
}


def project_fields(record, *, fields, granted, masked_birth=None):
    result = {}
    for name in fields:
        if name not in record or name.endswith(("_enc", "_hash")):
            continue
        group = FIELD_PERMISSION.get(name)
        if group and group not in granted:
            continue
        if group == "field.birth":
            if masked_birth is not None and name in masked_birth:
                result[name] = masked_birth[name]
            continue
        result[name] = record[name]
    return result
