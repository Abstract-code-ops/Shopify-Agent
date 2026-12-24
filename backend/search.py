"""Product search: Qdrant finds the products, Shopify gives today's price and stock."""

import asyncio

import logfire
from cachetools import TTLCache
from pydantic import BaseModel, Field
from qdrant_client import models

from backend.config import settings
from backend.shopify import live_prices
from backend.vectors import COLLECTION, FILTER_FIELDS, embed, match, qdrant

_values_cache: TTLCache = TTLCache(maxsize=1, ttl=600)


class Filters(BaseModel):
    """Exact-match filters. Use only values listed under "Available filters"."""

    product_type: str | None = None
    vendor: str | None = Field(None, description="Brand")
    category: str | None = None
    tags: str | None = Field(None, description="One product tag")
    color: str | None = None
    size: str | None = None
    material: str | None = None


async def filter_values() -> dict[str, list[str]]:
    """The values each filter field really has in the catalog, most common first."""
    if "values" not in _values_cache:
        try:
            facets = await asyncio.gather(
                *(qdrant.facet(COLLECTION, key=f, limit=500) for f in FILTER_FIELDS)
            )
        except Exception:
            logfire.exception("Could not read filter values")
            return {}  # not cached: try again on the next message
        _values_cache["values"] = {
            field: [str(hit.value) for hit in facet.hits if hit.value]
            for field, facet in zip(FILTER_FIELDS, facets, strict=True)
        }
    return _values_cache["values"]


async def search(query: str, filters: Filters | None, limit: int) -> tuple[list[dict], str]:
    """Return up to `limit` in-stock products and a note about any filter not applied."""
    available = await filter_values()
    conditions, unknown = [], []
    for field, wanted in (filters.model_dump(exclude_none=True) if filters else {}).items():
        value = next((v for v in available.get(field, []) if v.lower() == wanted.lower()), None)
        if value:
            conditions.append(match(field, value))
        else:
            unknown.append(f"{field}={wanted}")

    [vector] = await embed([query])
    products = await _find(vector, conditions, limit)
    note = f"Not in the catalog, so not applied: {', '.join(unknown)}." if unknown else ""
    if not products and conditions:
        products = await _find(vector, [], limit)
        note = "No in-stock product matches those filters; these are the closest without them."
    if note:
        for product in products:
            product["filters_dropped"] = True
    return products, note


async def _find(vector: list[float], conditions: list, limit: int) -> list[dict]:
    result = await qdrant.query_points(
        COLLECTION,
        query=vector,
        using="text",
        query_filter=models.Filter(must=conditions) if conditions else None,
        limit=limit * 2,  # spare results, because sold-out ones are dropped below
    )
    try:
        live = await live_prices([p.payload["variant_gid"] for p in result.points])
    except Exception:
        logfire.exception("Live price lookup failed; using the last synced prices")
        live = None

    products = []
    for point in result.points:
        product = {**point.payload, "score": round(point.score, 4), "price_is_stale": live is None}
        if live is not None:
            if product["variant_gid"] not in live:
                continue  # deleted in Shopify
            product |= live[product["variant_gid"]]
        if product["available_for_sale"]:
            product["storefront_url"] = (
                f"https://{settings.shopify_store_url}/products/{product['handle']}"
            )
            products.append(product)
    return products[:limit]
