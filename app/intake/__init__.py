from app.core.http import create_api
from app.intake.routes import router

app = create_api()
app.include_router(router)
