from fastapi import FastAPI


def create_api() -> FastAPI:
    api = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)

    @api.get("/healthz")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return api
