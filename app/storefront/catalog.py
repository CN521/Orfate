import os
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field, StringConstraints

from app.algorithms.engine_adapter import reading, recommend_en
from app.core.errors import ApiError
from app.outreach import config as outreach_config
from app.outreach import current
from app.storefront import catalog_data as data
from app.storefront import readings_store
from app.storefront.accounts import connect
from app.storefront.bag_inputs import Code
from app.storefront.bag_store import set_saved
from app.storefront.catalog_order import sections
from app.storefront.reading_inputs import now_utc
from app.storefront.readings import (
    GuestCode,
    Identity,
    client_scope,
    limit_queries,
    ready,
    response,
)

router = APIRouter(prefix="/proxy/v1")
ProfileNo = Annotated[str | None, Query(max_length=40)]
Mode = Literal["self", "other", "all_attributed", "all_attributeless"]
Period = Literal["current", "lifetime"]
Order = Literal["system", "price_asc", "price_desc", "sales_desc"]
Attribute = Literal["wood", "fire", "earth", "metal", "water"]
TextFilters = Annotated[
    list[Annotated[str, StringConstraints(max_length=100)]] | None, Query(max_length=20)
]
Price = Annotated[int | None, Query(ge=0, le=100_000_000)]

PEOPLE = """
SELECT p.id AS person_pk,p.profile_no,p.is_self,COALESCE(p.remark,p.subject_name) AS remark,c.id AS customer_pk,c.display_name,
       r.id AS reading_pk,r.no_recommendation,r.tiers_exclusion,r.tiers_display,
       r.natal_demand,r.current_demand,r.valid_until,g.name AS group_name
FROM customers c
JOIN profiles p ON p.owner_customer_id=c.id AND p.deleted_at IS NULL AND p.source='local'
JOIN readings r ON r.profile_id=p.id AND r.is_current
LEFT JOIN profile_groups g ON g.id=p.group_id AND g.customer_id=c.id AND g.deleted_at IS NULL
WHERE c.shopify_customer_id=%s AND c.status='active' AND c.deleted_at IS NULL
  AND c.onboarded_at IS NOT NULL AND c.handle IS NOT NULL AND c.display_name IS NOT NULL
ORDER BY p.is_self DESC,g.sort_order NULLS LAST,p.id
"""


class Codes(BaseModel):
    codes: Annotated[list[Code], Field(min_length=1, max_length=60)]


class Saved(BaseModel):
    saved: bool


class Restock(BaseModel):
    variant: Annotated[str, StringConstraints(pattern=r"^[0-9]{1,24}$")]


def catalog_ready():
    if os.environ.get("ORFATE_STOREFRONT_CATALOG_ENABLED") != "true":
        raise ApiError("service_paused")


def people(connection, identity):
    return connection.execute(PEOPLE, (identity,)).fetchall() if identity else []


def fresh_person(db, request, crypto, identity, person, now):
    if (
        person
        and outreach_config.enabled()
        and person["valid_until"]
        and person["valid_until"] <= now
    ):
        current.refresh(
            db,
            crypto,
            person["person_pk"],
            now,
            lambda birth, at: request.app.state.algorithm_pool.run(reading, birth, at),
            on_read=True,
        )
        return next(
            (
                row
                for row in people(db, identity)
                if row["person_pk"] == person["person_pk"]
            ),
            None,
        )
    return person


def subject(
    connection, request, identity, mode, profile_id, reading_id, guest_code, now
):
    if reading_id:
        if mode != "self" or profile_id:
            raise ApiError("validation_failed")
        crypto = ready()
        limit_queries(crypto, client_scope(request, identity, crypto), now)
        row = readings_store.accessible_reading(
            connection, crypto, reading_id, identity, guest_code, now
        )
        if row["profile_no"]:
            person = next(
                (
                    person
                    for person in people(connection, identity)
                    if person["profile_no"] == row["profile_no"]
                ),
                None,
            )
            return fresh_person(connection, request, crypto, identity, person, now)
        return connection.execute(
            """
            SELECT no_recommendation,tiers_exclusion,tiers_display,natal_demand,
                   current_demand,valid_until FROM readings WHERE id=%s
            """,
            (row["id"],),
        ).fetchone()
    if mode not in ("self", "other"):
        return None
    if mode == "other" and not profile_id:
        raise ApiError("validation_failed")
    crypto = ready()
    limit_queries(crypto, client_scope(request, identity, crypto), now)
    for row in people(connection, identity):
        if (mode == "self" and row["is_self"]) or (
            mode == "other" and not row["is_self"] and row["profile_no"] == profile_id
        ):
            return fresh_person(connection, request, crypto, identity, row, now)
    if mode == "other":
        raise ApiError("not_found")
    return None


def has_current(reading, now):
    return bool(
        reading
        and reading["current_demand"]
        and reading["valid_until"]
        and reading["valid_until"] > now
    )


def ranked(request, reading, products, period):
    if not reading or reading["no_recommendation"]:
        return None
    demand = reading["current_demand" if period == "current" else "natal_demand"]
    if not demand:
        return None
    vectors = {
        code: row["composition"] for code, row in products.items() if row["composition"]
    }
    if not vectors:
        return None
    return request.app.state.algorithm_pool.run(
        recommend_en, reading["tiers_exclusion"], demand, vectors
    )


def positive_markers(request, reading, products, now, calculated=None):
    markers = {}
    periods = ["lifetime", "current"] if has_current(reading, now) else ["lifetime"]
    calculated = calculated or {}
    for period in periods:
        result = (
            calculated[period]
            if period in calculated
            else ranked(request, reading, products, period)
        )
        for entry in result["ranked"] if result else ():
            markers.setdefault(entry["sku"], []).append(period)
    return markers


def display_element(reading):
    if reading:
        for key, tier in (reading["tiers_display"] or {}).items():
            if tier == "yong":
                return key
    return None


def product_context(product, marker):
    return {"attributes": product["attributes"], "recommendation": marker}


def choices(products):
    return {
        "categories": sorted(
            {item["category"] for item in products.values() if item["category"]}
        ),
        "materials": sorted(
            {value for item in products.values() for value in item["materials"]}
        ),
        "series": sorted(
            {value for item in products.values() for value in item["series"]}
        ),
    }


@router.get("/listing/people")
def listing_people(identity: Identity):
    catalog_ready()
    now = now_utc()
    with connect() as connection:
        result = [
            {
                "id": row["profile_no"],
                "name": row["display_name"]
                if row["is_self"]
                else row["remark"] or "Saved profile",
                "self": row["is_self"],
                "current_available": has_current(row, now),
                "group": row["group_name"],
                "element": display_element(row),
            }
            for row in people(connection, identity)
        ]
    return response({"people": result})


@router.get("/listing")
def listing_products(
    request: Request,
    identity: Identity,
    guest_code: GuestCode = None,
    mode: Mode = "all_attributed",
    profile_id: ProfileNo = None,
    reading_id: UUID | None = None,
    period: Period = "current",
    sort: Order = "system",
    category: Annotated[str | None, Query(max_length=100)] = None,
    categories: TextFilters = None,
    materials: TextFilters = None,
    series: TextFilters = None,
    attributes: Annotated[list[Attribute] | None, Query(max_length=5)] = None,
    price_min: Price = None,
    price_max: Price = None,
    in_stock: bool = False,
    on_sale: bool = False,
):
    catalog_ready()
    if (price_min is not None and price_max is not None and price_min > price_max) or (
        category and categories
    ):
        raise ApiError("validation_failed")
    now = now_utc()
    with connect() as connection:
        reading = subject(
            connection, request, identity, mode, profile_id, reading_id, guest_code, now
        )
        products = data.catalog(connection, now, category=category)
        rules = data.rules(connection, now)
    if mode in ("all_attributed", "all_attributeless"):
        products = {
            code: row
            for code, row in products.items()
            if row["attributeless"] == (mode == "all_attributeless")
        }
    current_available = has_current(reading, now)
    if not current_available:
        period = "lifetime"
    ranking = ranked(request, reading, products, period)
    groups = sections(products, mode, ranking, sort, rules, now)
    marker = positive_markers(request, reading, products, now, {period: ranking})
    selected_materials, selected_series, selected_attributes = map(
        set, (materials or [], series or [], attributes or [])
    )

    def included(code):
        item = products[code]
        return (
            (not categories or item["category"] in categories)
            and (not selected_materials or bool(selected_materials & item["materials"]))
            and (not selected_series or bool(selected_series & item["series"]))
            and (
                not selected_attributes
                or bool(selected_attributes.intersection(item["attributes"]))
            )
            and (
                price_min is None
                or (item["price"] is not None and item["price"] >= price_min)
            )
            and (
                price_max is None
                or (item["price"] is not None and item["price"] <= price_max)
            )
            and (not in_stock or item["in_stock"])
            and (not on_sale or bool(item["promotions"]))
        )

    visible = {
        section: [
            {
                "code": code,
                **product_context(
                    products[code],
                    marker.get(code, []) if section == "recommended" else [],
                ),
            }
            for code in codes
            if included(code)
        ]
        for section, codes in groups.items()
    }
    return response(
        {
            "sections": visible,
            "filters": choices(products),
            "current_available": current_available,
            "period": period,
            "element": display_element(reading),
            "reading_available": reading is not None,
            "no_recommendation": bool(reading and reading["no_recommendation"]),
        }
    )


@router.post("/products/cards")
def product_cards(identity: Identity, body: Codes):
    catalog_ready()
    with connect() as connection:
        products = data.catalog(connection, now_utc(), codes=body.codes, promos=False)
        return response({"cards": data.cards(connection, products)})


@router.post("/products/context")
def batch_context(
    request: Request,
    identity: Identity,
    body: Codes,
    mode: Mode = "self",
    profile_id: ProfileNo = None,
    reading_id: UUID | None = None,
    guest_code: GuestCode = None,
):
    catalog_ready()
    now = now_utc()
    with connect() as connection:
        products = data.catalog(connection, now, codes=body.codes)
        reading = (
            subject(
                connection,
                request,
                identity,
                mode,
                profile_id,
                reading_id,
                guest_code,
                now,
            )
            if (identity or reading_id) and products
            else None
        )
        flags = customer_flags(connection, identity, reading, products)
    markers = positive_markers(request, reading, products, now)
    return response(
        {
            "products": {
                code: detail_fields(item, markers.get(code, []), flags.get(item["id"]))
                for code, item in products.items()
            }
        }
    )


def detail_fields(product, marker, flags):
    return {
        **product_context(product, marker),
        **(
            flags
            or {
                "saved": False,
                "held": False,
                "gifted": False,
                "waitlisted_variants": [],
            }
        ),
        "attributeless": product["attributeless"],
        "promotions": product["promotions"],
    }


def customer_flags(connection, identity, reading, products):
    if not identity or not products:
        return {}
    rows = connection.execute(
        """
        SELECT p.id AS product_id, EXISTS (
            SELECT 1 FROM wishlists w JOIN customers c ON c.id=w.customer_id
            WHERE c.shopify_customer_id=%(identity)s AND c.status='active' AND c.deleted_at IS NULL
              AND w.product_id=p.id AND w.deleted_at IS NULL
              AND w.for_profile_id IS NOT DISTINCT FROM %(person)s
        ) AS saved, EXISTS (
            SELECT 1 FROM holdings h JOIN pieces s ON s.id=h.piece_id
            JOIN customers c ON c.id=h.owner_customer_id
            WHERE c.shopify_customer_id=%(identity)s AND c.status='active' AND c.deleted_at IS NULL
              AND s.product_id=p.id AND s.deleted_at IS NULL
              AND h.deleted_at IS NULL AND h.ended_at IS NULL AND %(self)s
        ) AS held, EXISTS (
            SELECT 1 FROM order_items i JOIN variants v ON v.id=i.variant_id
            JOIN orders o ON o.id=i.order_id JOIN customers c ON c.id=o.customer_id
            WHERE c.shopify_customer_id=%(identity)s AND c.status='active' AND c.deleted_at IS NULL
              AND v.product_id=p.id AND i.is_gift AND i.for_profile_id=%(person)s
              AND i.buyer_gift_hidden_at IS NULL
              AND i.deleted_at IS NULL AND o.deleted_at IS NULL AND o.status IN ('delivered','completed')
        ) AS gifted, ARRAY (
            SELECT replace(v.shopify_variant_id,'gid://shopify/ProductVariant/','')
            FROM storefront_restock_requests rr JOIN variants v ON v.id=rr.variant_id
            JOIN customers c ON c.id=rr.customer_id
            WHERE c.shopify_customer_id=%(identity)s AND c.status='active' AND c.deleted_at IS NULL
              AND v.product_id=p.id AND v.deleted_at IS NULL
              AND rr.notified_at IS NULL AND v.shopify_variant_id IS NOT NULL
        ) AS waitlisted_variants
        FROM products p WHERE p.id=ANY(%(product_ids)s)
        """,
        {
            "identity": identity,
            "product_ids": [item["id"] for item in products.values()],
            "person": reading["person_pk"]
            if reading and reading.get("is_self") is False
            else None,
            "self": reading is None or reading.get("is_self", False),
        },
    )
    return {row.pop("product_id"): row for row in rows}


@router.get("/products/{code}/context")
def detail_context(
    request: Request,
    identity: Identity,
    code: Code,
    mode: Mode = "self",
    profile_id: ProfileNo = None,
    reading_id: UUID | None = None,
    from_unmatched: bool = False,
    guest_code: GuestCode = None,
):
    catalog_ready()
    now = now_utc()
    with connect() as connection:
        product = data.catalog(connection, now, codes=[code]).get(code)
        if not product:
            raise ApiError("not_found")
        reading = (
            subject(
                connection,
                request,
                identity,
                mode,
                profile_id,
                reading_id,
                guest_code,
                now,
            )
            if identity or reading_id
            else None
        )
        flags = customer_flags(connection, identity, reading, {code: product}).get(
            product["id"]
        )
    markers = (
        {}
        if from_unmatched
        else positive_markers(request, reading, {code: product}, now)
    )
    return response(
        {
            **detail_fields(product, markers.get(code, []), flags),
            "element": product["element"],
        }
    )


@router.put("/products/{code}/favorite")
def favorite(identity: Identity, code: Code, body: Saved, profile_id: ProfileNo = None):
    catalog_ready()
    with connect() as connection:
        customer = readings_store.owner(connection, identity)
        product = data.catalog(connection, now_utc(), codes=[code], promos=False).get(
            code
        )
        if product is None:
            raise ApiError("not_found")
        profile = (
            readings_store.get_profile(connection, customer, profile_id)
            if profile_id
            else None
        )
        if profile and profile["source"] != "local":
            raise ApiError("not_found")
        person = profile["id"] if profile and not profile["is_self"] else None
        set_saved(connection, customer, product["id"], person, body.saved, now_utc())
    return response({"saved": body.saved})


@router.put("/products/{code}/waitlist")
def waitlist(identity: Identity, code: Code, body: Restock):
    catalog_ready()
    with connect() as connection:
        customer = readings_store.owner(connection, identity)
        variant = connection.execute(
            """
            SELECT v.id, v.available_quantity FROM variants v
            JOIN products p ON p.id=v.product_id
            JOIN shopify_mirror_products m ON m.shopify_id=p.shopify_product_id
            WHERE v.shopify_variant_id=%s AND p.product_code=%s
              AND p.published AND p.deleted_at IS NULL AND v.deleted_at IS NULL
              AND m.payload->>'status'='ACTIVE'
            """,
            (f"gid://shopify/ProductVariant/{body.variant}", code),
        ).fetchone()
        if not variant:
            raise ApiError("not_found")
        if variant["available_quantity"] is None or variant["available_quantity"] > 0:
            raise ApiError("validation_failed")
        connection.execute(
            """
            INSERT INTO storefront_restock_requests(customer_id,variant_id) VALUES (%s,%s)
            ON CONFLICT (customer_id,variant_id) DO NOTHING
            """,
            (customer, variant["id"]),
        )
    return response({"registered": True})
