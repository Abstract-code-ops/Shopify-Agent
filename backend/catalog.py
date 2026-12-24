"""Shopify product → Qdrant points, one per variant.

Used by the full ingest (pipelines/ingest.py) and by webhooks, so both store
exactly the same thing.
"""

import asyncio
import hashlib
import uuid

from qdrant_client import models

from backend.photos import embed_urls
from backend.shopify import graphql
from backend.vectors import COLLECTION, embed, match, qdrant

PRODUCT_FIELDS = """
fragment ProductFields on Product {
  id handle title description productType vendor tags status
  category { fullName }
  featuredMedia { preview { image { url } } }
  variants(first: 50) {
    nodes {
      id sku title price compareAtPrice availableForSale inventoryQuantity
      selectedOptions { name value }
    }
  }
}
"""
PRODUCT_QUERY = "query ($id: ID!) { product(id: $id) { ...ProductFields } }" + PRODUCT_FIELDS


def build_payload(product: dict, variant: dict) -> dict:
    image = ((product.get("featuredMedia") or {}).get("preview") or {}).get("image") or {}
    options = [o for o in variant["selectedOptions"] if o["value"] != "Default Title"]
    payload = {
        "product_gid": product["id"],
        "variant_gid": variant["id"],
        "handle": product["handle"],
        "title": product["title"],
        "description": product["description"],
        "product_type": product["productType"],
        "vendor": product["vendor"],
        "category": (product.get("category") or {}).get("fullName"),
        "tags": product["tags"],
        "image_url": image.get("url"),
        "selected_options": options,
        "sku": variant["sku"],
        # Snapshot, shown only when the live price lookup fails.
        "price": variant["price"],
        "compare_at_price": variant["compareAtPrice"],
        "available_for_sale": variant["availableForSale"],
        "inventory_quantity": variant["inventoryQuantity"],
    }
    for option in options:
        name = option["name"].lower().replace("colour", "color")
        if name in ("color", "size", "material"):
            payload[name] = option["value"]
    embedded = build_text(payload) + str(payload["image_url"])
    payload["content_hash"] = hashlib.sha256(embedded.encode()).hexdigest()[:16]
    return payload


def build_text(p: dict) -> str:
    """The text that gets embedded."""
    lines = [
        p["title"],
        p["description"],
        f"Type: {p['product_type']}",
        f"Brand: {p['vendor']}",
        f"Category: {p['category'] or ''}",
        f"Tags: {', '.join(p['tags'])}",
        *(f"{o['name']}: {o['value']}" for o in p["selected_options"]),
    ]
    return "\n".join(line for line in lines if line and not line.endswith(": "))


async def index_products(products: list[dict]) -> int:
    """Bring Qdrant in line with these products. Returns how many were embedded.

    Only products with new or changed text or a new main photo are embedded, so
    running it again is cheap and an interrupted ingest simply carries on.
    """
    new = {
        str(uuid.uuid5(uuid.NAMESPACE_URL, v["id"])): build_payload(p, v)
        for p in products
        if p["status"] == "ACTIVE"
        for v in p["variants"]["nodes"]
    }
    old = {}
    for product in products:
        points, _ = await qdrant.scroll(
            COLLECTION,
            scroll_filter=models.Filter(must=[match("product_gid", product["id"])]),
            limit=100,
        )
        old |= {str(point.id): point.payload for point in points}

    if gone := [i for i in old if i not in new]:
        await qdrant.delete(COLLECTION, points_selector=gone)

    to_embed = [
        i for i, p in new.items() if i not in old or old[i]["content_hash"] != p["content_hash"]
    ]
    for i, payload in new.items():
        if i not in to_embed and payload != old[i]:
            await qdrant.overwrite_payload(COLLECTION, payload=payload, points=[i])
    if to_embed:
        urls = list({new[i]["image_url"] for i in to_embed if new[i]["image_url"]})
        texts, photos = await asyncio.gather(
            embed([build_text(new[i]) for i in to_embed]), embed_urls(urls)
        )
        photo_of = dict(zip(urls, photos, strict=True))
        points = []
        for i, text in zip(to_embed, texts, strict=True):
            vector = {"text": text}
            if photo := photo_of.get(new[i]["image_url"]):
                vector["image"] = photo
            points.append(models.PointStruct(id=i, vector=vector, payload=new[i]))
        await qdrant.upsert(COLLECTION, points=points)
    return len(to_embed)


async def sync_product(product_gid: str) -> None:
    """Fetch one product and index it; remove it if Shopify no longer has it."""
    product = (await graphql(PRODUCT_QUERY, id=product_gid))["product"]
    await index_products([product or {"id": product_gid, "status": "DELETED"}])
