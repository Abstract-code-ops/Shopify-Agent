#!/usr/bin/env python3
"""
webhook_handler.py — Incremental sync via Shopify webhooks.

Listens for products/update, products/delete, inventory_levels/update
and keeps Qdrant in sync.

For static-field changes → full re-embed (slow path).
For price/inventory changes only → metadata update (fast path).
"""

import hashlib
import hmac
import json
import os
from typing import Callable

from fastapi import APIRouter, Request, HTTPException

from . import transform
from . import embed as embed_mod
from . import qdrant_store

# ── Config ─────────────────────────────────────────────────────────────
SHOPIFY_API_SECRET = os.getenv("SHOPIFY_API_SECRET")
if not SHOPIFY_API_SECRET:
    env_path = os.path.join(os.path.dirname(__file__), "..", "..", ".env")
    if os.path.exists(env_path):
        with open(env_path) as f:
            for line in f:
                line = line.strip()
                if line.startswith("SHOPIFY_API_SECRET="):
                    SHOPIFY_API_SECRET = line.split("=", 1)[1].strip().strip("\"'")

STATIC_FIELDS = {"title", "description", "descriptionHtml", "handle", "productType",
                 "vendor", "tags", "status", "category", "options"}


# ── HMAC verification ──────────────────────────────────────────────────

def verify_webhook(request: Request, body: bytes) -> bool:
    """Verify Shopify webhook HMAC signature."""
    if not SHOPIFY_API_SECRET:
        print("   ⚠  SHOPIFY_API_SECRET not set — skipping HMAC check")
        return True
    hmac_header = request.headers.get("X-Shopify-Hmac-Sha256", "")
    if not hmac_header:
        return False
    digest = hmac.new(SHOPIFY_API_SECRET.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(digest, hmac_header)


# ── Webhook handler ────────────────────────────────────────────────────

STATIC_FIELDS_SET = STATIC_FIELDS


def _fields_changed(payload: dict) -> bool:
    """Check if any static fields changed in this webhook payload."""
    changed_keys = set(payload.keys())
    return bool(changed_keys & STATIC_FIELDS_SET)


async def handle_product_update(payload: dict):
    """
    products/update webhook.
    Fast path: only update metadata if only price/inventory changed.
    Slow path: re-embed if any static field changed.
    """
    # Build a minimal point structure from webhook data
    prod = {
        "id": payload.get("admin_graphql_api_id"),
        "title": payload.get("title"),
        "description": payload.get("body_html", ""),
        "productType": payload.get("product_type"),
        "vendor": payload.get("vendor"),
        "tags": payload.get("tags", "").split(",") if isinstance(payload.get("tags"), str) else payload.get("tags", []),
        "handle": payload.get("handle"),
        "status": payload.get("status", "ACTIVE"),
        "hasOnlyDefaultVariant": payload.get("has_only_default_variant", True),
        "options": [
            {"name": o.get("name"), "values": o.get("values", [])}
            for o in payload.get("options", [])
        ],
        "seo": {"title": payload.get("seo_title"), "description": payload.get("seo_description")},
    }

    if not prod["id"]:
        print("   ⚠  No admin_graphql_api_id in webhook payload, skipping")
        return

    # Find existing point by product_gid
    search_result = qdrant_store.search(
        query_vector=[0.0] * embed_mod.get_embedding_dimension(),  # dummy vector, we just need filter
        limit=50,
        filter_dict={"product_gid": prod["id"]},
    )

    if not search_result:
        print(f"   ⚠  No existing point found for product {prod['id']}, skipping incremental update")
        return

    # Variants from the webhook payload (may be partial)
    variants_raw = payload.get("variants", [])
    variants = []
    for v in variants_raw:
        variants.append({
            "id": v.get("admin_graphql_api_id"),
            "sku": v.get("sku"),
            "title": v.get("title"),
            "displayName": v.get("display_name"),
            "position": v.get("position"),
            "price": v.get("price"),
            "compareAtPrice": v.get("compare_at_price"),
            "inventoryQuantity": v.get("inventory_quantity"),
            "availableForSale": v.get("available"),
            "selectedOptions": [
                {"name": o.get("name"), "value": o.get("value")}
                for o in payload.get("options", [])
            ],
        })

    changed = _fields_changed(payload)

    for var in variants:
        gid = var.get("id") or prod["id"]
        point_id = transform.gid_to_uuid(gid)
        payload_meta = transform.build_metadata(prod, var)

        if changed:
            # Slow path: re-embed
            print(f"   🔄 Re-embedding {gid} (static field changed)")
            text = transform.build_embedding_text(prod, var)
            vector = embed_mod.embed_text(text)
            qdrant_store.upsert_points([{
                "id": point_id,
                "vector": vector,
                "payload": payload_meta,
            }])
        else:
            # Fast path: update metadata only
            print(f"   ⚡ Fast-path: updating metadata for {gid}")
            qdrant_store.client.set_payload(
                collection_name=qdrant_store.COLLECTION_NAME,
                payload=payload_meta,
                points=[point_id],
            )


async def handle_product_delete(payload: dict):
    """products/delete webhook — remove point from Qdrant."""
    gid = payload.get("admin_graphql_api_id")
    if not gid:
        return
    # We need to find all variant points for this product
    search_result = qdrant_store.search(
        query_vector=[0.0] * embed_mod.get_embedding_dimension(),
        limit=100,
        filter_dict={"product_gid": gid},
    )
    for hit in search_result:
        qdrant_store.delete_point(hit["id"])
        print(f"   🗑  Deleted point {hit['id']} (product {gid})")


async def handle_inventory_update(payload: dict):
    """inventory_levels/update webhook — update inventory snapshot."""
    inv_item_id = payload.get("inventory_item_id")
    location_id = payload.get("location_id")
    new_quantity = payload.get("available")

    if not inv_item_id:
        return

    # Find points by inventory_item_gid
    inv_gid = f"gid://shopify/InventoryItem/{inv_item_id}"
    search_result = qdrant_store.search(
        query_vector=[0.0] * embed_mod.get_embedding_dimension(),
        limit=50,
        filter_dict={"inventory_item_gid": inv_gid},
    )
    for hit in search_result:
        updated_payload = dict(hit["payload"])
        updated_payload["inventory_quantity_snapshot"] = new_quantity
        updated_payload["location_quantity_snapshot"] = new_quantity
        qdrant_store.client.set_payload(
            collection_name=qdrant_store.COLLECTION_NAME,
            payload=updated_payload,
            points=[hit["id"]],
        )
        print(f"   📦 Updated inventory for {hit['id']}: {new_quantity}")


# ── FastAPI router ─────────────────────────────────────────────────────

router = APIRouter()


@router.post("/webhook/products/update")
async def webhook_product_update(request: Request):
    body = await request.body()
    if not verify_webhook(request, body):
        raise HTTPException(status_code=401, detail="Invalid HMAC")
    payload = json.loads(body)
    await handle_product_update(payload)
    return {"ok": True}


@router.post("/webhook/products/delete")
async def webhook_product_delete(request: Request):
    body = await request.body()
    if not verify_webhook(request, body):
        raise HTTPException(status_code=401, detail="Invalid HMAC")
    payload = json.loads(body)
    await handle_product_delete(payload)
    return {"ok": True}


@router.post("/webhook/inventory_levels/update")
async def webhook_inventory_update(request: Request):
    body = await request.body()
    if not verify_webhook(request, body):
        raise HTTPException(status_code=401, detail="Invalid HMAC")
    payload = json.loads(body)
    await handle_inventory_update(payload)
    return {"ok": True}
