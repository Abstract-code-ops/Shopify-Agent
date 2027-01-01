"""Shopify product → one Qdrant point, with its variants (sizes) inside.

Used by the full ingest (pipelines/ingest.py) and by webhooks, so both store
exactly the same thing.
"""

import asyncio
import hashlib
import uuid

from qdrant_client import models

from backend.photos import MODEL, embed_urls
from backend.shopify import graphql
from backend.timing import timed
from backend.vectors import COLLECTION, OPTION_FILTERS, embed, qdrant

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


def photo_url(product: dict) -> str | None:
    """None while Shopify is still fetching the photo."""
    image = ((product.get("featuredMedia") or {}).get("preview") or {}).get("image") or {}
    return image.get("url")


def build_payload(product: dict) -> dict:
    variants = [
        {
            "id": v["id"],
            "options": {
                o["name"].replace("Colour", "Color"): o["value"]
                for o in v["selectedOptions"]
                if o["value"] != "Default Title"
            },
            # Price and stock are a snapshot, used only when the live lookup fails.
            "price": v["price"],
            "compare_at_price": v["compareAtPrice"],
            "available_for_sale": v["availableForSale"],
            "inventory_quantity": v["inventoryQuantity"],
        }
        for v in product["variants"]["nodes"]
    ]
    payload = {
        "product_gid": product["id"],
        "handle": product["handle"],
        "title": product["title"],
        "description": product["description"],
        "product_type": product["productType"],
        "vendor": product["vendor"],
        "category": (product.get("category") or {}).get("fullName"),
        "tags": product["tags"],
        "image_url": photo_url(product),
        "variants": variants,
    }
    for name, values in all_options(variants).items():
        if name.lower() in OPTION_FILTERS:
            payload[name.lower()] = [part for value in values for part in split_option(value)]
    payload["content_hash"] = content_hash(payload)
    return payload


def content_hash(payload: dict) -> str:
    """Changes with everything the vectors are made from, the photo model included."""
    embedded = build_text(payload) + str(payload["image_url"]) + MODEL
    return hashlib.sha256(embedded.encode()).hexdigest()[:16]


def all_options(variants: list[dict]) -> dict[str, list[str]]:
    """{"Color": ["Black"], "Size": ["UK 7 / EU 41", "UK 8 / EU 42"]}"""
    options: dict[str, list[str]] = {}
    for variant in variants:
        for name, value in variant["options"].items():
            if value not in options.setdefault(name, []):
                options[name].append(value)
    return options


def split_option(value: str) -> list[str]:
    """ "UK 7 / EU 41" can be found as either size."""
    return value.split(" / ")


def build_text(p: dict) -> str:
    """The text that gets embedded."""
    lines = [
        p["title"],
        p["description"],
        f"Type: {p['product_type']}",
        f"Brand: {p['vendor']}",
        f"Category: {p['category'] or ''}",
        f"Tags: {', '.join(p['tags'])}",
        *(f"{name}: {', '.join(values)}" for name, values in all_options(p["variants"]).items()),
    ]
    return "\n".join(line for line in lines if line and not line.endswith(": "))


def point_id(product_gid: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, product_gid))


async def index_products(products: list[dict]) -> int:
    """Bring Qdrant in line with these products. Returns how many were embedded.

    Only products with new or changed text or a new main photo are embedded, so
    running it again is cheap and an interrupted ingest simply carries on.
    """
    new, gone = {}, []
    for product in products:
        if product["status"] == "ACTIVE" and product["variants"]["nodes"]:
            new[point_id(product["id"])] = build_payload(product)
        else:
            gone.append(point_id(product["id"]))
    if gone:
        await qdrant.delete(COLLECTION, points_selector=gone)

    with timed("Qdrant"):
        old = {str(p.id): p.payload for p in await qdrant.retrieve(COLLECTION, ids=list(new))}
    changed = {
        i: p for i, p in new.items() if i not in old or old[i]["content_hash"] != p["content_hash"]
    }
    for i, payload in new.items():
        if i not in changed and payload != old[i]:
            await qdrant.overwrite_payload(COLLECTION, payload=payload, points=[i])
    if changed:
        with_photo = [i for i, p in changed.items() if p["image_url"]]
        texts, photos = await asyncio.gather(
            embed([build_text(p) for p in changed.values()]),
            embed_urls([changed[i]["image_url"] for i in with_photo]),
        )
        vectors = {i: {"text": text} for i, text in zip(changed, texts, strict=True)}
        for i, photo in zip(with_photo, photos, strict=True):
            vectors[i]["image"] = photo
        points = [models.PointStruct(id=i, vector=vectors[i], payload=changed[i]) for i in changed]
        with timed("Qdrant"):
            await qdrant.upsert(COLLECTION, points=points, timeout=60)
    return len(changed)


async def sync_product(product_gid: str) -> None:
    """Fetch one product and index it; remove it if Shopify no longer has it."""
    product = (await graphql(PRODUCT_QUERY, id=product_gid))["product"]
    await index_products([product or {"id": product_gid, "status": "DELETED"}])
