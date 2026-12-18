import logging
import os
import re
from datetime import datetime
from decimal import Decimal
from html.parser import HTMLParser
from typing import Annotated
from uuid import uuid4

from celery import Celery
from celery.exceptions import CeleryError
from fastapi import APIRouter, Query, Request, Response
from pydantic import BaseModel, Field, StrictBool
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.admin import workspace
from app.admin.composition_routes import snapshot, stale_details, stale_versions
from app.admin.governance_routes import approval_error, approval_runtime
from app.admin.procurement_routes import access, verify_operator
from app.admin.routes import WRITE, Auth, ConfirmedAction, Staff, action_service
from app.admin.runtime import database_engine
from app.admin.shopify_routes import DriftAction, resolve_shopify_drift
from app.admin_system.governance import approval_service
from app.catalog import display_attributes
from app.catalog.media import (
    normalize_product_image,
    read_product_image,
    store_product_image,
)
from app.catalog.price_guard import number_setting
from app.catalog.writes import (
    BULK_PRICE,
    PRICE,
    PUBLICATION,
    check_prices,
    load_product,
    prepare_prices,
    prepare_publication,
)
from app.core.config import celery_broker_url
from app.core.emergency import lock_emergency
from app.core.errors import ApiError
from app.core.service import Actor, WriteConflict
from app.core.trace import append_event
from app.shopify.outbox import enqueue

router = APIRouter(prefix="/admin/v1/products")

PRODUCTS = """
    SELECT p.id,p.version,p.product_code,p.attributeless,p.published,p.composition_id,
           p.shopify_product_id,p.category_id,c.name AS category,p.display_cache,
           pc.references_version,pc.computed_at,
           pc.wood,pc.fire,pc.earth,pc.metal,pc.water,
           COALESCE(m.payload->>'title', p.display_cache->>'title') AS title,
           m.payload->>'status' AS shopify_status,
           COALESCE(m.payload->>'descriptionHtml', p.display_cache->>'description') AS description_html,
           COALESCE(
             m.payload->'tags',
             CASE WHEN jsonb_typeof(p.display_cache->'tags')='array' THEN p.display_cache->'tags' ELSE '[]'::jsonb END
           ) AS tags,
           COALESCE(
             image.url,
             CASE WHEN jsonb_typeof(p.display_cache->'media_ids')='array' AND jsonb_array_length(p.display_cache->'media_ids')>0
               THEN '/admin/v1/products/media/' || (p.display_cache->'media_ids'->>0)
               ELSE NULL
             END
           ) AS image_url,
           stats.min_price,stats.max_price,stats.available,stats.currency,stats.has_drift
             OR EXISTS (SELECT 1 FROM shopify_drift d WHERE d.status='open' AND d.resource_gid=p.shopify_product_id) AS has_drift
    FROM products p
    LEFT JOIN categories c ON c.id=p.category_id AND c.deleted_at IS NULL
    LEFT JOIN product_compositions pc ON pc.id=p.composition_id AND pc.product_id=p.id
    LEFT JOIN shopify_mirror_products m ON p.shopify_product_id=m.shopify_id
    LEFT JOIN LATERAL (
      SELECT payload->>'source_url' AS url FROM shopify_mirror_images
      WHERE payload->>'product_id'=p.shopify_product_id
      ORDER BY id LIMIT 1
    ) image ON TRUE
    LEFT JOIN LATERAL (
      SELECT min(v.price_minor) AS min_price,max(v.price_minor) AS max_price,
        sum(COALESCE((i.payload->>%s)::int, v.available_quantity)) AS available,min(v.currency) AS currency,
        COALESCE(bool_or(EXISTS (SELECT 1 FROM shopify_drift d WHERE d.status='open'
             AND d.resource_gid IN (v.shopify_variant_id,v.inventory_item_id))),FALSE) AS has_drift
      FROM variants v LEFT JOIN shopify_mirror_inventory i ON v.inventory_item_id=i.shopify_id
      WHERE v.product_id=p.id AND v.deleted_at IS NULL
    ) stats ON TRUE
    WHERE p.deleted_at IS NULL AND COALESCE(m.payload->>'deleted','false')<>'true'
"""
VARIANTS = """
    SELECT v.id,v.version,v.sku,v.price_minor,v.currency,v.available_quantity,
        (i.payload->>%s)::int AS shopify_available, mv.payload->>'title' AS title
    FROM variants v LEFT JOIN shopify_mirror_inventory i ON i.shopify_id=v.inventory_item_id
    LEFT JOIN shopify_mirror_variants mv ON mv.shopify_id=v.shopify_variant_id
    WHERE v.product_id=%s AND v.deleted_at IS NULL ORDER BY v.id
"""


class PriceChange(BaseModel):
    variant_id: int = Field(gt=0)
    version: int = Field(gt=0)
    price_minor: int = Field(strict=True, gt=0, le=10**11)


class PricePreview(BaseModel):
    changes: list[PriceChange] = Field(min_length=1, max_length=100)
    bulk: StrictBool = False


class PriceSubmit(ConfirmedAction, PricePreview):
    confirm_missing_cost: StrictBool = False
    scheduled_at: datetime | None = None


class Publication(ConfirmedAction):
    version: int = Field(gt=0)
    published: StrictBool
    scheduled_at: datetime | None = None


class Attributeless(ConfirmedAction):
    version: int = Field(gt=0)
    attributeless: StrictBool


class VariantCreateInput(BaseModel):
    sku: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9_.-]+$")
    title: str = Field(default="标准款", min_length=1, max_length=120)
    price_minor: int = Field(strict=True, gt=0, le=10**11)
    currency: str = Field(default="USD", pattern=r"^[A-Z]{3}$")
    available_quantity: int = Field(default=0, ge=0, le=1_000_000)


class ProductCreateInput(ConfirmedAction):
    title: str = Field(min_length=1, max_length=200)
    product_code: str = Field(default="", max_length=100)
    description: str = Field(default="", max_length=5000)
    category_id: int | None = Field(default=None, gt=0)
    category_name: str = Field(default="", max_length=100)
    tags: list[str] = Field(default_factory=list, max_length=30)
    media_ids: list[int] = Field(default_factory=list, max_length=6)
    attributeless: StrictBool = False
    push_to_shopify: StrictBool = True
    variants: list[VariantCreateInput] = Field(min_length=1, max_length=20)


class ProductUpdateInput(ConfirmedAction):
    version: int = Field(gt=0)
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=5000)
    category_id: int | None = Field(default=None, gt=0)
    category_name: str = Field(default="", max_length=100)
    tags: list[str] = Field(default_factory=list, max_length=30)
    media_ids: list[int] = Field(default_factory=list, max_length=6)
    push_to_shopify: StrictBool = True


def _dispatch_shopify_writes():
    try:
        broker = celery_broker_url()
        if broker:
            Celery("orfate", broker=broker).send_task("app.tasks.shopify_writes")
    except (CeleryError, OSError, RuntimeError, ValueError):
        logging.getLogger(__name__).warning("dispatch_shopify_writes_skipped")


def _resolve_category(unit, category_id, category_name):
    if category_id is not None:
        exists = unit.connection.execute(
            text("SELECT id FROM categories WHERE id=:id AND deleted_at IS NULL"),
            {"id": category_id},
        ).scalar_one_or_none()
        if exists is None:
            raise ApiError("validation_failed", {"message": "所选品类不存在。"})
        return category_id
    name = (category_name or "").strip()
    if not name:
        return None
    existing = unit.connection.execute(
        text(
            "SELECT id FROM categories WHERE lower(name)=lower(:name) AND deleted_at IS NULL LIMIT 1"
        ),
        {"name": name},
    ).scalar_one_or_none()
    if existing is not None:
        return existing
    return unit.create(unit.service.tables["categories"], {"name": name})["id"]


def _validate_media_ids(connection, media_ids):
    unique = list(dict.fromkeys(int(mid) for mid in media_ids if int(mid) > 0))
    if not unique:
        return []
    found = set(
        connection.execute(
            text("""
            SELECT id FROM media_files
            WHERE id = ANY(:ids) AND type='product_image' AND deleted_at IS NULL
        """),
            {"ids": unique},
        ).scalars()
    )
    if len(found) != len(unique):
        raise ApiError("validation_failed", {"message": "部分已选图片不存在或已失效。"})
    return unique


class DescriptionText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        if data.strip():
            self.parts.append(data.strip())


def location():
    return os.environ.get("ORFATE_SHOPIFY_LOCATION_ID", "")


def serialize(row, versions, minimum):
    row = dict(row)
    composition = {
        key: row.pop(key) for key in ("wood", "fire", "earth", "metal", "water")
    }
    if row["attributeless"]:
        status = "attributeless"
    elif not row["composition_id"]:
        status = "pending"
    else:
        status = "stale" if stale_details(row, versions) else "recorded"
    row["composition_status"] = status
    row["display_attributes"] = display_attributes(
        composition if row["computed_at"] else None,
        minimum=minimum,
        attributeless=row["attributeless"],
    )
    row.pop("references_version")
    return row


def compose_context(auth, connection, rows):
    setting = connection.execute("""
        SELECT value FROM settings WHERE setting_key='catalog.display_attribute_minimum' AND deleted_at IS NULL
    """).fetchone()
    minimum = number_setting(setting and setting["value"], 10, 100)
    versions = {}
    if any(row["composition_id"] for row in rows):
        with database_engine(auth.config.database_url).connect() as db:
            versions = stale_versions(snapshot(db))
    return versions, minimum


@router.get("/categories")
def list_categories(auth: Auth, user: Staff):
    access(auth, user, "products")
    with auth.connect() as connection:
        return connection.execute(
            "SELECT id, name FROM categories WHERE deleted_at IS NULL ORDER BY name LIMIT 200"
        ).fetchall()


@router.post("/media", dependencies=WRITE)
async def upload_product_media(request: Request, auth: Auth, user: Staff):
    access(auth, user, "products", write=True)
    raw = await request.body()
    try:
        normalized = normalize_product_image(raw)
        checksum, object_path = store_product_image(normalized)
    except ValueError as error:
        raise ApiError("validation_failed", {"message": str(error)}) from error
    with auth.connect() as connection:
        row = connection.execute(
            """
            INSERT INTO media_files (object_path, type, visibility, checksum)
            VALUES (%s, 'product_image', 'private', %s) RETURNING id
        """,
            (object_path, checksum),
        ).fetchone()
        append_event(
            connection,
            "staff",
            user["id"],
            "catalog.media.upload",
            objects=[("media_files", row["id"], None, None)],
        )
    media_id = row["id"]
    return {"id": media_id, "url": f"/admin/v1/products/media/{media_id}"}


@router.get("/media/{media_id:int}")
def get_product_media(media_id: int, auth: Auth, user: Staff):
    access(auth, user, "products")
    with auth.connect() as connection:
        row = connection.execute(
            """
            SELECT object_path FROM media_files
            WHERE id=%s AND type='product_image' AND deleted_at IS NULL
        """,
            (media_id,),
        ).fetchone()
    if row is None:
        raise ApiError("not_found")
    try:
        content = read_product_image(row["object_path"])
    except (FileNotFoundError, ValueError) as error:
        raise ApiError("not_found") from error
    return Response(content=content, media_type="image/jpeg")


@router.get("")
def products(
    auth: Auth,
    user: Staff,
    before: int | None = None,
    pending: bool = False,
    search: Annotated[str, Query(max_length=120)] = "",
):
    grants = access(auth, user, "products")
    with auth.connect() as connection:
        rows = connection.execute(
            PRODUCTS
            + """
            AND (%s::bigint IS NULL OR p.id<%s) AND (NOT %s OR (p.composition_id IS NULL AND NOT p.attributeless))
            AND position(lower(%s) IN lower(p.product_code || ' ' || COALESCE(m.payload->>'title', p.display_cache->>'title', ''))) > 0
            ORDER BY p.id DESC LIMIT 51
            """,
            (location(), before, before, pending, search.strip()),
        ).fetchall()
        versions, minimum = compose_context(auth, connection, rows)
    result = []
    for row in rows[:50]:
        item = serialize(row, versions, minimum)
        item.pop("description_html")
        item.pop("display_cache", None)
        result.append(item)
    return {
        "items": result,
        "before": result[-1]["id"] if len(rows) > 50 else None,
        "can_write": workspace.allowed(user, grants, "products", write=True),
    }


@router.post("", dependencies=WRITE)
def create_product(body: ProductCreateInput, request: Request, auth: Auth, user: Staff):
    access(auth, user, "products", write=True)
    code = body.product_code.strip() or f"OF-P{uuid4().hex[:10].upper()}"
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", code):
        raise ApiError(
            "validation_failed",
            {"message": "作品编码仅支持字母、数字、下划线、点或连字符。"},
        )
    skus = [v.sku.strip() for v in body.variants]
    if len(set(skus)) != len(skus):
        raise ApiError("validation_failed", {"message": "同一商品下的 SKU 不能重复。"})
    tags = [t.strip() for t in body.tags if t.strip()]
    service = action_service(request, auth, user, body)
    actor = Actor("staff", user["id"])
    try:
        with service.transaction(actor, "catalog.create", reason=body.reason) as unit:
            lock_emergency(unit.connection)
            verify_operator(unit, user, "products")
            media_ids = _validate_media_ids(unit.connection, body.media_ids)
            category_id = _resolve_category(unit, body.category_id, body.category_name)
            display_cache = {
                "title": body.title.strip(),
                "description": body.description.strip(),
                "tags": tags,
                "media_ids": media_ids,
                "pushed_media_ids": [],
            }
            created_product = unit.create(
                service.tables["products"],
                {
                    "product_code": code,
                    "category_id": category_id,
                    "attributeless": body.attributeless,
                    "published": False,
                    "display_cache": display_cache,
                },
            )
            product_id = created_product["id"]
            created_variants = []
            for v in body.variants:
                row = unit.create(
                    service.tables["variants"],
                    {
                        "product_id": product_id,
                        "sku": v.sku.strip(),
                        "price_minor": v.price_minor,
                        "currency": v.currency,
                        "available_quantity": v.available_quantity,
                    },
                )
                created_variants.append(
                    {
                        "id": row["id"],
                        "sku": row["sku"],
                        "title": v.title.strip(),
                        "price_minor": row["price_minor"],
                    }
                )
            if media_ids:
                unit.trace_objects.extend(
                    ("media_files", media_id, None, None) for media_id in media_ids
                )
                unit.connection.execute(
                    text("""
                    UPDATE media_files SET record_type='product', record_id=:pid, updated_at=now()
                    WHERE id = ANY(:ids)
                """),
                    {"pid": product_id, "ids": media_ids},
                )
            sync_status = "local"
            if body.push_to_shopify:
                batch_key = f"catalog-upsert-{product_id}-{uuid4().hex[:12]}"
                enqueue(
                    unit.connection,
                    batch_key,
                    [
                        (
                            "product_upsert",
                            {
                                "target": f"local:product:{product_id}",
                                "product_id": product_id,
                                "title": body.title.strip(),
                                "description": body.description.strip(),
                                "tags": tags,
                                "media_ids": media_ids,
                                "variants": created_variants,
                            },
                        )
                    ],
                )
                sync_status = "pending"
    except IntegrityError as error:
        raise ApiError(
            "operation_conflict", {"message": "作品编码或 SKU 已存在，请更换后重试。"}
        ) from error
    if body.push_to_shopify:
        _dispatch_shopify_writes()
    return {
        "id": product_id,
        "product_code": code,
        "sync_status": sync_status,
    }


@router.post("/{product_id:int}", dependencies=WRITE)
def update_product(
    product_id: int,
    body: ProductUpdateInput,
    request: Request,
    auth: Auth,
    user: Staff,
):
    access(auth, user, "products", write=True)
    tags = [t.strip() for t in body.tags if t.strip()]
    service = action_service(request, auth, user, body)
    actor = Actor("staff", user["id"])
    with service.transaction(actor, "catalog.update", reason=body.reason) as unit:
        lock_emergency(unit.connection)
        verify_operator(unit, user, "products")
        row = load_product(unit.connection, product_id)
        if row["version"] != body.version:
            raise ApiError("operation_conflict", {"message": "商品已变更，请刷新。"})
        media_ids = _validate_media_ids(unit.connection, body.media_ids)
        category_id = _resolve_category(unit, body.category_id, body.category_name)
        existing_cache = (
            unit.connection.execute(
                text("SELECT display_cache FROM products WHERE id=:id"),
                {"id": product_id},
            ).scalar_one()
            or {}
        )
        merged_media = list(
            dict.fromkeys(
                [int(mid) for mid in (existing_cache.get("media_ids") or [])]
                + media_ids
            )
        )
        display_cache = {
            **existing_cache,
            "title": body.title.strip(),
            "description": body.description.strip(),
            "tags": tags,
            "media_ids": merged_media,
        }
        changed = unit.change(
            service.tables["products"],
            product_id,
            body.version,
            {"category_id": category_id, "display_cache": display_cache},
        )
        if media_ids:
            unit.trace_objects.extend(
                ("media_files", media_id, None, None) for media_id in media_ids
            )
            unit.connection.execute(
                text("""
                UPDATE media_files SET record_type='product', record_id=:pid, updated_at=now()
                WHERE id = ANY(:ids)
            """),
                {"pid": product_id, "ids": media_ids},
            )
        sync_status = "local"
        if body.push_to_shopify:
            batch_key = f"catalog-upsert-{product_id}-{uuid4().hex[:12]}"
            enqueue(
                unit.connection,
                batch_key,
                [
                    (
                        "product_upsert",
                        {
                            "target": f"local:product:{product_id}",
                            "product_id": product_id,
                            "title": body.title.strip(),
                            "description": body.description.strip(),
                            "tags": tags,
                            "media_ids": merged_media,
                            "variants": [],
                        },
                    )
                ],
            )
            sync_status = "pending"
    if body.push_to_shopify:
        _dispatch_shopify_writes()
    return {
        "id": product_id,
        "version": changed["version"],
        "sync_status": sync_status,
    }


@router.get("/{product_id:int}")
def details(product_id: int, auth: Auth, user: Staff):
    grants = access(auth, user, "products")
    with auth.connect() as connection:
        row = connection.execute(
            PRODUCTS + " AND p.id=%s", (location(), product_id)
        ).fetchone()
        if row is None:
            raise ApiError("not_found")
        versions, minimum = compose_context(auth, connection, [row])
        result = serialize(row, versions, minimum)
        cache = result.pop("display_cache", None) or {}
        description = DescriptionText()
        description.feed(result.pop("description_html") or "")
        result["description"] = " ".join(description.parts)
        local_media_ids = [int(mid) for mid in (cache.get("media_ids") or [])]
        result["local_media"] = [
            {"id": mid, "url": f"/admin/v1/products/media/{mid}"}
            for mid in local_media_ids
        ]
        variants = connection.execute(VARIANTS, (location(), product_id)).fetchall()
        batches = connection.execute(
            """
            SELECT batch_no,variant_id,quantity,production_cost_minor,currency,stocked_at
            FROM product_batches WHERE product_id=%s AND deleted_at IS NULL ORDER BY id DESC LIMIT 100
        """,
            (product_id,),
        ).fetchall()
        if "field.cost" not in grants:
            for batch in batches:
                batch.pop("production_cost_minor")
                batch.pop("currency")
        drifts = connection.execute(
            """
            SELECT d.id,d.field,d.expected,d.observed,d.opened_at,d.status FROM shopify_drift d
            WHERE (d.resource_gid=%s OR EXISTS (
                SELECT 1 FROM variants v WHERE v.product_id=%s AND v.deleted_at IS NULL
                  AND d.resource_gid IN (v.shopify_variant_id,v.inventory_item_id)
            )) ORDER BY d.opened_at DESC
        """,
            (row["shopify_product_id"], product_id),
        ).fetchall()
        history = connection.execute(
            """
            SELECT occurred_at,field_name,old_value,new_value,reason,operation_no FROM admin_change_audit
            WHERE (table_name='products' AND record_id=%s AND field_name IN ('published','attributeless','composition_id'))
               OR (table_name='variants' AND record_id=ANY(%s) AND field_name='price_minor')
               OR (table_name='shopify_drift' AND record_id=ANY(%s) AND field_name='resolution')
            ORDER BY occurred_at DESC,id DESC LIMIT 50
        """,
            (product_id, [v["id"] for v in variants], [d["id"] for d in drifts]),
        ).fetchall()
        sync = connection.execute(
            """
            SELECT action,target,status,batch_status,failure FROM (
                SELECT DISTINCT ON (o.action,o.payload->>'target')
                    o.action,o.payload->>'target' AS target,o.status,b.status AS batch_status,o.failure
                FROM shopify_outbox o JOIN shopify_write_batches b USING(batch_key)
                WHERE (starts_with(o.batch_key,'catalog-approval-') OR starts_with(o.batch_key,'catalog-upsert-'))
                  AND (o.payload->>'target' IN (%s, %s) OR o.payload->>'product'=%s)
                ORDER BY o.action,o.payload->>'target',o.id DESC
            ) latest WHERE status IN ('pending','failed','blocked') ORDER BY action,target
            """,
            (
                row["shopify_product_id"],
                f"local:product:{product_id}",
                row["shopify_product_id"],
            ),
        ).fetchall()
    domain = os.environ.get("ORFATE_SHOPIFY_SHOP_DOMAIN", "")
    remote = result["shopify_product_id"] or ""
    url = None
    if re.fullmatch(r"[a-z0-9][a-z0-9-]*\.myshopify\.com", domain) and re.fullmatch(
        r"gid://shopify/Product/[1-9][0-9]*", remote
    ):
        url = f"https://{domain}/admin/products/{remote.rsplit('/', 1)[-1]}"
    return result | {
        "variants": variants,
        "batches": batches,
        "drifts": [d for d in drifts if d["status"] == "open"],
        "sync": sync,
        "history": history,
        "shopify_url": url,
        "can_write": workspace.allowed(user, grants, "products", write=True),
    }


def price_changes(body):
    if len(body.changes) > 1 and not body.bulk:
        raise ApiError("validation_failed", {"message": "多规格改价须使用批量审批。"})
    return [change.model_dump() for change in body.changes]


@router.post("/prices/preview", dependencies=WRITE)
def preview_prices(body: PricePreview, auth: Auth, user: Staff):
    grants = access(auth, user, "products", write=True)
    with database_engine(auth.config.database_url).begin() as connection:
        prices, floor = prepare_prices(connection, price_changes(body))
    result = []
    for row in prices:
        projected = {
            key: row[key]
            for key in (
                "id",
                "sku",
                "price_minor",
                "new_price_minor",
                "retry_sync",
                "needs_confirmation",
                "blocked",
            )
        }
        if "field.cost" in grants:
            projected["highest_cost_minor"] = row["highest_cost_minor"]
        if "field.margin" in grants:
            projected["gross_margin"] = row["gross_margin"]
            projected["minimum_margin_pct"] = floor
        result.append(projected)
    return {"items": result}


def submit(
    unit, actor, action, payload, target, scheduled_at, impacts, count=1, change_pct=0
):
    with approval_runtime() as cache:
        runtime = approval_service(unit.service, cache)
        try:
            row = runtime._submit(
                unit,
                actor,
                action,
                payload,
                target=target,
                scheduled_at=scheduled_at,
                count=count,
                change_pct=change_pct,
                impacts=impacts,
                reauthenticated=True,
            )
            if row["status"] == "approved":
                row = runtime._execute(unit, row)
        except (ValueError, PermissionError, LookupError, WriteConflict) as error:
            raise approval_error(error) from error
    return {"approval_id": row["id"], "status": row["status"]}


@router.post("/prices", dependencies=WRITE)
def update_prices(body: PriceSubmit, request: Request, auth: Auth, user: Staff):
    access(auth, user, "products", write=True)
    changes = price_changes(body)
    service = action_service(request, auth, user, body)
    actor = Actor("staff", user["id"])
    with service.transaction(actor, "catalog.price", reason=body.reason) as unit:
        lock_emergency(unit.connection)
        verify_operator(unit, user, "products")
        prices, _ = prepare_prices(unit.connection, changes)
        confirmed = {
            row["id"]
            for row in prices
            if row["needs_confirmation"] and body.confirm_missing_cost
        }
        check_prices(prices, confirmed)
        prices = [row for row in prices if row["needs_write"]]
        products = {row["product_id"] for row in prices}
        if not products:
            raise ApiError("validation_failed", {"message": "价格没有变化。"})
        change_pct = max(
            float(
                abs(row["new_price_minor"] - row["price_minor"])
                * Decimal(100)
                / row["price_minor"]
            )
            if row["price_minor"]
            else 100.0
            for row in prices
        )
        variant_ids = {row["id"] for row in prices}
        payload = {
            "changes": [row for row in changes if row["variant_id"] in variant_ids],
            "confirmed_missing_cost_variants": sorted(confirmed),
        }
        return submit(
            unit,
            actor,
            BULK_PRICE if body.bulk else PRICE,
            payload,
            ("products", min(products)),
            body.scheduled_at,
            [
                {
                    "sku": row["sku"],
                    "current_minor": row["price_minor"],
                    "new_minor": row["new_price_minor"],
                    "currency": row["currency"],
                    "missing_cost_confirmed": row["id"] in confirmed,
                }
                for row in prices
            ],
            len(products),
            change_pct,
        )


@router.post("/{product_id:int}/publication", dependencies=WRITE)
def publication(
    product_id: int, body: Publication, request: Request, auth: Auth, user: Staff
):
    access(auth, user, "products", write=True)
    service = action_service(request, auth, user, body)
    actor = Actor("staff", user["id"])
    with service.transaction(actor, "catalog.publication", reason=body.reason) as unit:
        lock_emergency(unit.connection)
        verify_operator(unit, user, "products")
        row, _ = prepare_publication(
            unit.connection, product_id, body.version, body.published
        )
        payload = {
            "product_id": product_id,
            "version": body.version,
            "published": body.published,
        }
        return submit(
            unit,
            actor,
            PUBLICATION,
            payload,
            ("products", product_id),
            body.scheduled_at,
            [{"product_code": row["product_code"], "published": body.published}],
        )


@router.post("/{product_id:int}/attributeless", dependencies=WRITE)
def set_attributeless(
    product_id: int, body: Attributeless, request: Request, auth: Auth, user: Staff
):
    access(auth, user, "products", write=True)
    service = action_service(request, auth, user, body)
    with service.transaction(
        Actor("staff", user["id"]), "catalog.attributeless", reason=body.reason
    ) as unit:
        verify_operator(unit, user, "products")
        row = load_product(unit.connection, product_id)
        if row["version"] != body.version:
            raise ApiError("operation_conflict", {"message": "商品已变更，请刷新。"})
        if not body.attributeless and row["published"] and not row["composition_id"]:
            raise ApiError(
                "validation_failed", {"message": "请先下架，再取消无属性标记。"}
            )
        changed = unit.change(
            service.tables["products"],
            product_id,
            body.version,
            {"attributeless": body.attributeless},
        )
    return {"version": changed["version"]}


@router.post("/{product_id:int}/drift/{drift_id:int}", dependencies=WRITE)
def catalog_drift(
    product_id: int,
    drift_id: int,
    body: DriftAction,
    request: Request,
    auth: Auth,
    user: Staff,
):
    return resolve_shopify_drift(
        drift_id, body, request, auth, user, product_id=product_id
    )
