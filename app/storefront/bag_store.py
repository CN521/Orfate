from app.core.errors import ApiError
from app.storefront.bag_inputs import MAX_QUANTITY
from app.storefront.catalog_data import SHOPIFY_HANDLE, image_url

SHOP_PRODUCT = """
    JOIN products p ON p.id={product}
    LEFT JOIN shopify_mirror_products m ON m.shopify_id=p.shopify_product_id
    LEFT JOIN LATERAL (
        SELECT i.payload->>'source_url' AS url
        FROM shopify_mirror_images i WHERE i.payload->>'product_id'=p.shopify_product_id
        ORDER BY i.id LIMIT 1
    ) photo ON true
"""
PRODUCT_FIELDS = """
    p.product_code,m.payload->>'title' AS title,m.payload->>'handle' AS handle,photo.url,
    p.published AND p.deleted_at IS NULL AND COALESCE(m.payload->>'status'='ACTIVE',false) AS listed
"""
RECIPIENT_FIELDS = """
    p.profile_no AS id,
    CASE WHEN p.is_self THEN c.display_name ELSE COALESCE(p.remark,p.subject_name) END AS name,
    p.is_self AS self
"""


def recipients(db, customer):
    if customer is None:
        return []
    return [
        row | {"name": row["name"] or ("Me" if row["self"] else "Saved profile")}
        for row in db.execute(
            """
            SELECT """
            + RECIPIENT_FIELDS
            + """, g.name AS "group"
            FROM profiles p JOIN customers c ON c.id=p.owner_customer_id
            LEFT JOIN profile_groups g ON g.id=p.group_id AND g.customer_id=c.id AND g.deleted_at IS NULL
            WHERE p.owner_customer_id=%s AND p.deleted_at IS NULL AND p.source='local'
            ORDER BY p.is_self DESC,g.sort_order NULLS LAST,p.id
            """,
            (customer,),
        )
    ]


def choose_recipient(db, customer, profile_no):
    if profile_no is None:
        return None
    if customer is None:
        raise ApiError("login_required")
    row = db.execute(
        """
        SELECT id FROM profiles WHERE owner_customer_id=%s AND profile_no=%s
          AND deleted_at IS NULL AND source='local'
        """,
        (customer, profile_no),
    ).fetchone()
    if row is None:
        raise ApiError("not_found")
    return row["id"]


def get_guest_bag(db, signed_guest):
    key, _expires = signed_guest
    db.execute(
        "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", (f"bag:{key.hex()}",)
    )
    return db.execute(
        "SELECT id,deleted_at,anonymous_expires_at FROM carts WHERE anonymous_token_hash=%s FOR UPDATE",
        (key,),
    ).fetchone()


def get_customer_bag(db, customer):
    return db.execute(
        "SELECT id FROM carts WHERE customer_id=%s AND deleted_at IS NULL FOR UPDATE",
        (customer,),
    ).fetchone()


def create_bag(db, customer, guest):
    if customer is not None:
        return db.execute(
            "INSERT INTO carts(customer_id) VALUES (%s) RETURNING id", (customer,)
        ).fetchone()["id"]
    key, expires = guest
    return db.execute(
        "INSERT INTO carts(anonymous_token_hash,anonymous_expires_at) VALUES (%s,%s) RETURNING id",
        (key, expires),
    ).fetchone()["id"]


def enter(db, customer, guest, now):
    account = get_customer_bag(db, customer) if customer is not None else None
    bag = account["id"] if account else None
    if guest is None:
        return bag
    source = get_guest_bag(db, guest)
    if source is None:
        return bag
    if (
        source["deleted_at"] is not None
        or source["anonymous_expires_at"] is None
        or source["anonymous_expires_at"] <= now
    ):
        if customer is None:
            raise ApiError("cart_token_invalid")
        return bag
    if customer is None:
        return source["id"]
    lines = db.execute(
        """
        SELECT id,variant_id,quantity,added_at FROM cart_items
        WHERE cart_id=%s AND deleted_at IS NULL ORDER BY id
        """,
        (source["id"],),
    ).fetchall()
    if lines and bag is None:
        bag = create_bag(db, customer, None)
    for line in lines:
        add_units(
            db, bag, line["variant_id"], None, line["quantity"], line["added_at"], now
        )
    db.execute(
        "UPDATE cart_items SET deleted_at=%s,updated_at=%s,version=version+1 WHERE cart_id=%s AND deleted_at IS NULL",
        (now, now, source["id"]),
    )
    db.execute(
        "UPDATE carts SET deleted_at=%s,updated_at=%s,version=version+1 WHERE id=%s",
        (now, now, source["id"]),
    )
    return bag


def add_units(db, bag, variant, person, quantity, added_at, now):
    row = db.execute(
        """
        INSERT INTO cart_items(cart_id,variant_id,for_profile_id,quantity,added_at)
        VALUES (%s,%s,%s,%s,%s)
        ON CONFLICT (cart_id,variant_id,for_profile_id) WHERE deleted_at IS NULL DO UPDATE
        SET quantity=cart_items.quantity+EXCLUDED.quantity,
            added_at=LEAST(cart_items.added_at,EXCLUDED.added_at),
            updated_at=%s,version=cart_items.version+1
        WHERE cart_items.quantity::bigint+EXCLUDED.quantity<=%s RETURNING id
        """,
        (bag, variant, person, quantity, added_at, now, MAX_QUANTITY),
    ).fetchone()
    if row is None:
        raise ApiError("validation_failed", {"fields": ["quantity"]})


def db_product(db, code):
    row = db.execute(
        """
        SELECT p.id FROM products p JOIN shopify_mirror_products m ON m.shopify_id=p.shopify_product_id
        WHERE p.product_code=%s AND p.published AND p.deleted_at IS NULL AND m.payload->>'status'='ACTIVE'
        """,
        (code,),
    ).fetchone()
    if row is None:
        raise ApiError("not_found")
    return row["id"]


def db_variant(db, code, variant_id):
    row = db.execute(
        """
        SELECT v.id FROM variants v JOIN products p ON p.id=v.product_id
        JOIN shopify_mirror_products m ON m.shopify_id=p.shopify_product_id
        WHERE p.product_code=%s AND v.shopify_variant_id=%s AND p.published
            AND v.deleted_at IS NULL AND p.deleted_at IS NULL AND m.payload->>'status'='ACTIVE'
        """,
        (code, f"gid://shopify/ProductVariant/{variant_id}"),
    ).fetchone()
    if row is None:
        raise ApiError("not_found")
    return row["id"]


def cart_line(db, bag, line_id):
    row = db.execute(
        """
        SELECT i.id,i.variant_id,i.for_profile_id,i.quantity,i.added_at,p.product_code,
               replace(v.shopify_variant_id,'gid://shopify/ProductVariant/','') AS shop_variant
        FROM cart_items i JOIN variants v ON v.id=i.variant_id JOIN products p ON p.id=v.product_id
        WHERE i.cart_id=%s AND i.public_id=%s AND i.deleted_at IS NULL
        """,
        (bag, line_id),
    ).fetchone()
    if row is None:
        raise ApiError("not_found")
    return row


def remove_cart_line(db, item, now):
    db.execute(
        "UPDATE cart_items SET deleted_at=%s,updated_at=%s,version=version+1 WHERE id=%s",
        (now, now, item),
    )


def update_cart_line(db, bag, row, person, quantity, moved, now):
    if quantity > row["quantity"]:
        db_variant(db, row["product_code"], row["shop_variant"])
    if person == row["for_profile_id"]:
        remaining = quantity
    else:
        remaining = quantity - moved
        add_units(db, bag, row["variant_id"], person, moved, row["added_at"], now)
    if not remaining:
        remove_cart_line(db, row["id"], now)
    elif remaining != row["quantity"]:
        db.execute(
            "UPDATE cart_items SET quantity=%s,updated_at=%s,version=version+1 WHERE id=%s",
            (remaining, now, row["id"]),
        )


def item_view(row):
    handle = row["handle"]
    return {
        "id": str(row["public_id"]),
        "product_code": row["product_code"],
        "title": row["title"] or row["product_code"],
        "handle": handle
        if row["listed"] and SHOPIFY_HANDLE.fullmatch(handle or "")
        else None,
        "image": image_url(row["url"]),
        "profile_id": row["profile_no"],
        "recipient_unavailable": row["recipient_unavailable"],
    }


def cart_view(db, bag, customer):
    rows = (
        db.execute(
            """
        SELECT i.public_id,i.quantity,v.price_minor,v.currency,
               mv.payload->>'title' AS variant_title, r.profile_no,
               i.for_profile_id IS NOT NULL AND r.id IS NULL AS recipient_unavailable,
               COALESCE(v.available_quantity>0 AND v.deleted_at IS NULL, false) AS in_stock,
        """
            + PRODUCT_FIELDS
            + """
        FROM cart_items i JOIN variants v ON v.id=i.variant_id
        """
            + SHOP_PRODUCT.format(product="v.product_id")
            + """
        LEFT JOIN shopify_mirror_variants mv ON mv.shopify_id=v.shopify_variant_id
        LEFT JOIN profiles r ON r.id=i.for_profile_id AND r.owner_customer_id=%s
          AND r.source='local' AND r.deleted_at IS NULL
        WHERE i.cart_id=%s AND i.deleted_at IS NULL ORDER BY i.added_at,i.id
        """,
            (customer, bag),
        )
        if bag is not None
        else []
    )
    items = []
    totals = {}
    for row in rows:
        items.append(
            item_view(row)
            | {
                "quantity": row["quantity"],
                "variant_title": row["variant_title"],
                "price_minor": row["price_minor"],
                "currency": row["currency"],
                "available": row["listed"] and row["in_stock"],
            }
        )
        totals[row["currency"]] = (
            totals.get(row["currency"], 0) + row["quantity"] * row["price_minor"]
        )
    return {
        "authenticated": customer is not None,
        "items": items,
        "count": sum(row["quantity"] for row in items),
        "totals": [
            {"currency": currency, "amount_minor": amount}
            for currency, amount in totals.items()
        ],
        "recipients": recipients(db, customer),
    }


def saved(db, customer, product, person):
    return db.execute(
        """
        SELECT id FROM wishlists WHERE customer_id=%s AND product_id=%s AND
            for_profile_id IS NOT DISTINCT FROM %s AND deleted_at IS NULL
        """,
        (customer, product, person),
    ).fetchone()


def remove_wishlist_entry(db, item, now):
    db.execute(
        "UPDATE wishlists SET deleted_at=%s,updated_at=%s,version=version+1 WHERE id=%s",
        (now, now, item),
    )


def set_saved(db, customer, product, person, is_saved, now):
    row = saved(db, customer, product, person)
    if is_saved and row is None:
        db.execute(
            "INSERT INTO wishlists(customer_id,product_id,for_profile_id) VALUES (%s,%s,%s)",
            (customer, product, person),
        )
    elif not is_saved and row:
        remove_wishlist_entry(db, row["id"], now)


def wishlist_entry(db, customer, public_id):
    row = db.execute(
        """
        SELECT id,product_id,for_profile_id FROM wishlists
        WHERE customer_id=%s AND public_id=%s AND deleted_at IS NULL
        """,
        (customer, public_id),
    ).fetchone()
    if row is None:
        raise ApiError("not_found")
    return row


def move_wishlist_entry(db, customer, row, person, now):
    if person == row["for_profile_id"]:
        return
    if saved(db, customer, row["product_id"], person):
        remove_wishlist_entry(db, row["id"], now)
    else:
        db.execute(
            "UPDATE wishlists SET for_profile_id=%s,updated_at=%s,version=version+1 WHERE id=%s",
            (person, now, row["id"]),
        )


def wishlist_view(db, customer):
    rows = db.execute(
        """
        SELECT w.public_id,r.profile_no,
          w.for_profile_id IS NOT NULL AND r.id IS NULL AS recipient_unavailable,
        """
        + PRODUCT_FIELDS
        + """
        FROM wishlists w
        """
        + SHOP_PRODUCT.format(product="w.product_id")
        + """
        LEFT JOIN profiles r ON r.id=w.for_profile_id AND r.owner_customer_id=w.customer_id
          AND r.source='local' AND r.deleted_at IS NULL
        WHERE w.customer_id=%s AND w.deleted_at IS NULL ORDER BY w.created_at DESC,w.id DESC
        """,
        (customer,),
    )
    return {
        "items": [item_view(row) for row in rows],
        "recipients": recipients(db, customer),
    }
