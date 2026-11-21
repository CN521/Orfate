import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException

from app.algorithms.execution import AlgorithmPool
from app.algorithms.reference import verify_startup
from app.core.errors import ApiError, error_response, http_error, invalid_request
from app.core.logging import protect_logging
from app.core.service import ReasonRequired


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    protect_logging()
    verify_startup()
    app.state.algorithm_pool = AlgorithmPool()
    try:
        await app.state.algorithm_pool.start()
        yield
    finally:
        app.state.algorithm_pool.close()


def create_api() -> FastAPI:
    api = FastAPI(openapi_url=None, docs_url=None, redoc_url=None, lifespan=lifespan)

    @api.middleware("http")
    async def api_version(request: Request, call_next):
        response = await call_next(request)
        if "v1" in request.url.path.split("/"):
            response.headers["X-Orfate-Api-Version"] = "1"
        return response

    api.add_exception_handler(HTTPException, http_error)
    api.add_exception_handler(RequestValidationError, invalid_request)

    @api.exception_handler(ApiError)
    async def expected_error(request: Request, error: ApiError):
        return error_response(request, error)

    @api.exception_handler(ReasonRequired)
    async def missing_reason(request: Request, _error: ReasonRequired):
        return error_response(request, ApiError("reason_required"))

    @api.exception_handler(Exception)
    async def unexpected_error(request: Request, _error: Exception):
        logging.getLogger(__name__).exception("api.unhandled_error")
        return error_response(request, ApiError("internal_error"))

    @api.get("/healthz")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return api
