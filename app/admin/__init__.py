import logging
from pathlib import Path
from uuid import uuid4

import psycopg
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.admin.aftersale_routes import router as aftersale_router
from app.admin.ai_routes import router as ai_router
from app.admin.catalog_routes import router as catalog_router
from app.admin.composition_routes import router as composition_router
from app.admin.customer_routes import router as customer_router
from app.admin.governance_routes import router as governance_router
from app.admin.inventory_routes import router as inventory_router
from app.admin.library_routes import router as library_router
from app.admin.piece_routes import router as piece_router
from app.admin.procurement_routes import router as procurement_router
from app.admin.routes import router
from app.admin.sales_routes import router as sales_router
from app.admin.settings_routes import router as settings_router
from app.admin.shipping_routes import router as shipping_router
from app.admin.shopify_routes import router as shopify_router
from app.admin.trace_routes import router as trace_router
from app.core.http import create_api
from app.core.trace import append_event, request_trace

app = create_api()
app.include_router(router)
app.include_router(ai_router)
app.include_router(shopify_router)
app.include_router(composition_router)
app.include_router(governance_router)
app.include_router(library_router)
app.include_router(procurement_router)
app.include_router(catalog_router)
app.include_router(inventory_router)
app.include_router(piece_router)
app.include_router(shipping_router)
app.include_router(aftersale_router)
app.include_router(customer_router)
app.include_router(sales_router)
app.include_router(settings_router)
app.include_router(trace_router)


@app.middleware("http")
async def protect_admin_responses(request, call_next):
    context = {"request_no": uuid4()}
    token = request_trace.set(context)
    try:
        response = await call_next(request)
        if (
            request.method in {"POST", "PUT", "PATCH", "DELETE"}
            and response.status_code in {401, 403, 409, 423, 429, 500, 503}
            and context.get("auth")
        ):
            from starlette.concurrency import run_in_threadpool

            def rejected():
                with context["auth"].connect() as connection:
                    append_event(
                        connection,
                        "staff" if context.get("actor_id") else "unknown",
                        context.get("actor_id"),
                        "admin.attempt."
                        + (
                            getattr(
                                request.scope.get("endpoint"), "__name__", "unknown"
                            )
                            .lower()
                            .replace("-", "_")
                        ),
                        result="rejected"
                        if response.status_code == 409
                        else "failed"
                        if response.status_code == 500
                        else "blocked",
                        result_code=f"http_{response.status_code}",
                        deduplicate=True,
                    )

            try:
                await run_in_threadpool(rejected)
            except (psycopg.Error, ValueError, OSError):
                logging.getLogger(__name__).error("trace.rejection_audit_failed")
    finally:
        request_trace.reset(token)
    if request.url.path.startswith("/admin/v1/"):
        response.headers["Cache-Control"] = "no-store"
    elif request.url.path.startswith("/assets/") and response.status_code == 200:
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


dist = Path(__file__).resolve().parents[2] / "frontend" / "admin" / "dist"
if dist.is_dir():
    app.mount(
        "/assets",
        GZipMiddleware(StaticFiles(directory=dist / "assets"), minimum_size=1024),
    )

    @app.get("/")
    def workspace_index():
        return FileResponse(dist / "index.html", headers={"Cache-Control": "no-cache"})
