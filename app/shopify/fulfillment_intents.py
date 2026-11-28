"""Persist one warehouse dispatch per Shopify order."""

import os

from psycopg.types.json import Jsonb

from app.core.errors import ApiError
from app.shopify.mutations import gid


def enabled():
    return os.environ.get("ORFATE_SHOPIFY_FULFILLMENT_ENABLED") == "true"


def outstanding(db, order_id):
    return bool(
        db.execute(
            "SELECT 1 FROM shopify_fulfillment_dispatches WHERE order_id=%s",
            (order_id,),
        ).fetchone()
    )


def record(db, order_id):
    return db.execute(
        "SELECT state,request FROM shopify_fulfillment_dispatches WHERE order_id=%s",
        (order_id,),
    ).fetchone()


def enqueue(db, order, shipment_id, staff, shop, request):
    if not enabled():
        raise ApiError("service_paused")
    try:
        location = gid(os.environ.get("ORFATE_SHOPIFY_LOCATION_ID"), "Location")
        remote_order = gid(order["shopify_order_id"], "Order")
        for unit in request["items"]:
            gid(unit["variant"], "ProductVariant")
    except ValueError as error:
        raise ApiError("service_paused") from error
    db.execute(
        """
        INSERT INTO shopify_fulfillment_dispatches(shipment_id,order_id,shop,location_gid,order_gid,staff_id,request)
        VALUES (%s,%s,%s,%s,%s,%s,%s)
    """,
        (shipment_id, order["id"], shop, location, remote_order, staff, Jsonb(request)),
    )
