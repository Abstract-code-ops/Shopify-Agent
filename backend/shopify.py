"""Shopify Admin API: access token, GraphQL calls and live prices."""

import asyncio
import time

import httpx
from cachetools import TTLCache
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from backend.config import settings

BASE = f"https://{settings.shopify_store_url}/admin"

http = httpx.AsyncClient(timeout=30)

_token = ""
_token_expires = 0.0
_token_lock = asyncio.Lock()

# variant id → live fields, so repeated searches don't call Shopify each time
_live_cache: TTLCache = TTLCache(maxsize=5000, ttl=settings.live_cache_ttl)


class ShopifyError(RuntimeError):
    pass


class RetryableError(ShopifyError):
    """Throttled or token rejected: worth trying again."""


async def access_token() -> str:
    """Tokens last 24 hours; get a new one 5 minutes before the old one expires."""
    global _token, _token_expires
    async with _token_lock:
        if not _token or time.time() > _token_expires - 300:
            r = await http.post(
                f"{BASE}/oauth/access_token",
                data={
                    "grant_type": "client_credentials",
                    "client_id": settings.shopify_client_id,
                    "client_secret": settings.shopify_client_secret,
                },
            )
            if r.is_error:
                raise ShopifyError(f"Token request failed ({r.status_code}): {r.text[:200]}")
            body = r.json()
            _token = body["access_token"]
            _token_expires = time.time() + body["expires_in"]
        return _token


@retry(
    retry=retry_if_exception_type((RetryableError, httpx.TransportError)),
    wait=wait_exponential(max=20),
    stop=stop_after_attempt(4),
    reraise=True,
)
async def graphql(query: str, **variables) -> dict:
    global _token
    r = await http.post(
        f"{BASE}/api/{settings.shopify_api_version}/graphql.json",
        json={"query": query, "variables": variables},
        headers={"X-Shopify-Access-Token": await access_token()},
    )
    if r.status_code == 401:
        _token = ""  # revoked early: the retry fetches a new one
        raise RetryableError("Access token rejected")
    if r.status_code == 429 or r.status_code >= 500:
        raise RetryableError(f"Shopify returned {r.status_code}")
    r.raise_for_status()
    body = r.json()
    if errors := body.get("errors"):
        if "THROTTLED" in str(errors):
            raise RetryableError("Throttled")
        raise ShopifyError(str(errors))
    return body["data"]


LIVE_QUERY = """
query ($ids: [ID!]!) {
  nodes(ids: $ids) {
    ... on ProductVariant { id price compareAtPrice availableForSale inventoryQuantity }
  }
}
"""


async def live_prices(variant_ids: list[str]) -> dict[str, dict]:
    """Current price and stock per variant. Variants deleted in Shopify are left out."""
    found = {i: _live_cache[i] for i in variant_ids if i in _live_cache}
    missing = [i for i in variant_ids if i not in found]
    for start in range(0, len(missing), 250):  # the most Shopify takes in one call
        for node in (await graphql(LIVE_QUERY, ids=missing[start : start + 250]))["nodes"]:
            if node:
                found[node["id"]] = _live_cache[node["id"]] = {
                    "price": node["price"],
                    "compare_at_price": node["compareAtPrice"],
                    "available_for_sale": node["availableForSale"],
                    "inventory_quantity": node["inventoryQuantity"],
                }
    return found
