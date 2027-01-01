"""Product search: Qdrant finds the products, Shopify gives today's price and stock."""

import asyncio

import logfire
from cachetools import TTLCache
from pydantic import BaseModel, Field
from qdrant_client import models

from backend.catalog import all_options, point_id, split_option
from backend.shopify import live_prices
from backend.vectors import COLLECTION, FILTER_FIELDS, OPTION_FILTERS, embed, match, qdrant

_values_cache: TTLCache = TTLCache(maxsize=1, ttl=600)


class Filters(BaseModel):
    """Exact-match filters. Use only values listed under "Available filters"."""

    product_type: str | None = None
    vendor: str | None = Field(None, description="Brand")
    category: str | None = None
    tags: str | None = Field(None, description="One product tag")
    color: str | None = None
    size: str | None = Field(None, description='With its system, e.g. "UK 8" or "EU 42"')
    material: str | None = None
    max_price: float | None = Field(None, description="The most the shopper wants to pay")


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


async def search(
    query: str | list[float], filters: Filters | None, limit: int
) -> tuple[list[dict], str]:
    """Return up to `limit` in-stock products and a note about any filter not applied.

    The query is a text, compared with the products' texts, or the vector of a photo,
    compared with their photos.
    """
    using = "text" if isinstance(query, str) else "image"
    available = await filter_values()
    chosen, unknown = {}, []
    asked = filters.model_dump(exclude_none=True) if filters else {}
    max_price = asked.pop("max_price", None)
    for field, wanted in asked.items():
        value = next((v for v in available.get(field, []) if v.lower() == wanted.lower()), None)
        if value:
            chosen[field] = value
        else:
            unknown.append(f"{field}={wanted}")

    [vector] = await embed([query]) if isinstance(query, str) else [query]
    note = f"Not in the catalog, so not applied: {', '.join(unknown)}." if unknown else ""
    # Nothing in stock with all filters: keep the color, size and material before giving up on all.
    options = {f: v for f, v in chosen.items() if f in OPTION_FILTERS}
    for kept in (chosen, options, {}):
        products = await _find(vector, using, kept, limit, max_price)
        if products:
            break
    if dropped := [f"{f}={v}" for f, v in chosen.items() if f not in kept]:
        note += f" Nothing in stock matches all filters, so left out: {', '.join(dropped)}."
    if note:
        for product in products:
            product["filters_dropped"] = True
    return products, note


async def similar(
    product_gid: str, filters: Filters | None, limit: int
) -> tuple[list[dict], str, dict | None]:
    """The products that look most like this one, a note, and the product itself.

    Its photo was embedded during the ingest, so this costs no embedding.
    """
    found = await qdrant.retrieve(COLLECTION, [point_id(product_gid)], with_vectors=["image"])
    if not found or not found[0].vector:
        return [], "The store no longer has that product, or it has no photo.", None
    products, note = await search(found[0].vector["image"], filters, limit + 1)
    others = [p for p in products if p["product_gid"] != product_gid]
    return others[:limit], note, found[0].payload


async def _find(
    vector: list[float], using: str, filters: dict[str, str], limit: int, max_price: float | None
) -> list[dict]:
    spare = limit * 2  # because sold-out ones are dropped below
    result = await qdrant.query_points(
        COLLECTION,
        query=vector,
        using=using,
        query_filter=models.Filter(must=[match(f, v) for f, v in filters.items()]),
        limit=200 if max_price else spare,
    )
    points = result.points
    if max_price:  # by the stored prices first, so that only a few are looked up in Shopify
        points = [
            p for p in points if min(float(v["price"]) for v in p.payload["variants"]) <= max_price
        ][:spare]
    payloads = [point.payload for point in points]
    all_variants, stale = await live_variants(payloads)
    options = {f: v for f, v in filters.items() if f in OPTION_FILTERS}
    products = []
    for point, variants in zip(points, all_variants, strict=True):
        product = card(point.payload, variants, stale, options)
        if product and (not max_price or float(product["price"]) <= max_price):
            products.append(product | {"score": round(point.score, 4)})
    return products[:limit]


async def live_variants(payloads: list[dict]) -> tuple[list[list[dict]], bool]:
    """Each product's variants with today's price and stock. True when Shopify is down and
    they are from the last sync."""
    try:
        live = await live_prices([v["id"] for p in payloads for v in p["variants"]])
    except Exception:
        logfire.exception("Live price lookup failed; using the last synced prices")
        return [p["variants"] for p in payloads], True
    # Variants deleted in Shopify are not in live.
    return [[v | live[v["id"]] for v in p["variants"] if v["id"] in live] for p in payloads], False


def card(payload: dict, variants: list[dict], stale: bool, options: dict[str, str]) -> dict | None:
    """What a product card shows, or None when nothing with these options is in stock."""
    in_stock = [v for v in variants if v["available_for_sale"]]
    wanted = [v for v in in_stock if has_options(v, options)]
    if not wanted:
        return None
    cheapest = min(wanted, key=lambda v: float(v["price"]))
    return {k: v for k, v in payload.items() if k != "variants"} | {
        "price": cheapest["price"],
        "compare_at_price": cheapest["compare_at_price"],
        "inventory_quantity": sum(v["inventory_quantity"] or 0 for v in wanted),
        "options": all_options(in_stock),  # what can be bought now
        "price_is_stale": stale,
    }


def has_options(variant: dict, wanted: dict[str, str]) -> bool:
    """Size 42 in stock, not just made: Qdrant only knows which sizes exist."""
    options = {name.lower(): split_option(value) for name, value in variant["options"].items()}
    return all(value in options.get(field, []) for field, value in wanted.items())
