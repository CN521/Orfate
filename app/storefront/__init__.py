from app.core.http import create_api
from app.shopify.routes import router
from app.storefront.accounts import router as accounts
from app.storefront.aftersales import router as aftersales
from app.storefront.bag import router as bag
from app.storefront.catalog import router as catalog
from app.storefront.checkout import router as checkout
from app.storefront.email_preferences import router as email_preferences
from app.storefront.holdings import router as holdings
from app.storefront.home import router as home
from app.storefront.orders import router as orders
from app.storefront.readings import router as readings
from app.storefront.verification import router as verification

app = create_api()
app.include_router(router)
app.include_router(accounts)
app.include_router(readings)
app.include_router(catalog)
app.include_router(home)
app.include_router(verification)
app.include_router(bag)
app.include_router(checkout)
app.include_router(orders)
app.include_router(holdings)
app.include_router(aftersales)
app.include_router(email_preferences)
