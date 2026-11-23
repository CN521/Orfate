from app.core.http import create_api
from app.shopify.routes import router
from app.storefront.accounts import router as accounts
from app.storefront.catalog import router as catalog
from app.storefront.readings import router as readings

app = create_api()
app.include_router(router)
app.include_router(accounts)
app.include_router(readings)
app.include_router(catalog)
