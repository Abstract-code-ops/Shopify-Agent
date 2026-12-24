"""POST /webhooks/shopify: keeps Qdrant in step with the store.

One endpoint for products/create, products/update and products/delete. The
webhook only says which product changed; sync_product fetches its current state.

The work is done before answering because Cloud Run pauses the CPU once a
response is sent. If it fails, Shopify gets an error and sends the webhook again.
"""

import base64
import hashlib
import hmac
import json

from fastapi import APIRouter, HTTPException, Request

from backend.catalog import sync_product
from backend.config import settings

router = APIRouter()


def signature(body: bytes) -> str:
    digest = hmac.new(settings.shopify_client_secret.encode(), body, hashlib.sha256).digest()
    return base64.b64encode(digest).decode()


@router.post("/webhooks/shopify")
async def shopify_webhook(request: Request) -> dict:
    body = await request.body()
    sent = request.headers.get("x-shopify-hmac-sha256", "")
    if not hmac.compare_digest(signature(body).encode(), sent.encode()):
        raise HTTPException(401, "Invalid signature")
    await sync_product(f"gid://shopify/Product/{json.loads(body)['id']}")
    return {"ok": True}
