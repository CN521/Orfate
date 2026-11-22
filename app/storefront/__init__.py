from app.core.http import create_api
from app.shopify.routes import router
from app.storefront.accounts import router as accounts

app = create_api()
app.include_router(router)
app.include_router(accounts)
