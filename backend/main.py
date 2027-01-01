"""The web app: chat API, store, webhooks, health check and the built pages."""

import logfire
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from backend import chat, shop, webhooks
from backend.config import settings
from backend.vectors import COLLECTION, qdrant

app = FastAPI(title="Shopify Agent")

logfire.configure(
    token=settings.logfire_token,
    send_to_logfire="if-token-present",
    service_name="shopify-agent",
    environment=settings.app_env,
)
# Shoppers' photos stay out of the traces: Logfire records both of these by default.
logfire.instrument_fastapi(app, request_attributes_mapper=lambda request, attributes: None)
logfire.instrument_pydantic_ai(include_binary_content=False)
logfire.instrument_httpx()

app.state.limiter = chat.limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
app.include_router(chat.router)
app.include_router(shop.router)
app.include_router(webhooks.router)


@app.get("/health")
async def health() -> dict:
    """Also called on a schedule so Qdrant's free cluster isn't suspended for being idle."""
    return {"status": "ok", "products": (await qdrant.count(COLLECTION)).count}


if shop.UI.exists():
    app.mount("/", StaticFiles(directory=shop.UI, html=True))
