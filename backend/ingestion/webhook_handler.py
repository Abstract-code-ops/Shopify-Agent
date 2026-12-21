#!/usr/bin/env python3
"""
webhook_handler.py — Incremental sync via Shopify webhooks.

Listens for products/create, products/update, products/delete and
inventory_levels/update and keeps Qdrant in sync.

- Requests are verified (base64 HMAC-SHA256, as Shopify sends it) and
  acknowledged immediately; the Qdrant/embedding work runs in a background
  task so Shopify's 5-second delivery timeout is never hit.
- Embedded text changed (title, description, tags, options, ...) → re-embed.
- Anything else (price, inventory, status) → payload update only (fast path).
  The decision compares a hash of the embedded text with the hash stored on
  the point at ingestion time, because Shopify always sends the full product
  on products/update — checking which keys are present cannot tell them apart.
"""

import base64
import hashlib
import hmac
import json
import os
import sys

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request
from qdrant_client.http import models as qm

from . import transform
from . import embed as embed_mod
from . import qdrant_store

# search_products loads retrieval_bridge as a top-level module (ingestion dir on
# sys.path). Import it the same way so we invalidate the cache that queries use.
_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
if _THIS_DIR not in sys.path:
    sys.path.insert(0, _THIS_DIR)
from retrieval_bridge import invalidate_cache  # noqa: E402

# ── Config ─────────────────────────────────────────────────────────────
SHOPIFY_API_SECRET = os.getenv("SHOPIFY_API_SECRET", "")
# Unsigned webhooks are only accepted when explicitly allowed (local testing).
ALLOW_UNSIGNED_WEBHOOKS = os.getenv("ALLOW_UNSIGNED_WEBHOOKS", "").lower() in ("1", "true", "yes")


# ── HMAC verification ──────────────────────────────────────────────────

def verify_webhook(hmac_header: str, body: bytes, secret: str | None = None) -> bool:
    """Verify Shopify's X-Shopify-Hmac-Sha256 header (base64-encoded digest)."""
    secret = SHOPIFY_API_SECRET if secret is None else secret
    if not secret:
        if ALLOW_UNSIGNED_WEBHOOKS:
            print("   ⚠  SHOPIFY_API_SECRET not set — accepting unsigned webhook (ALLOW_UNSIGNED_WEBHOOKS)")
            return True
        print("   ⛔ SHOPIFY_API_SECRET not set — rejecting webhook")
        return False
    if not hmac_header:
        return False
    digest = hmac.new(secret.encode(), body, hashlib.sha256).digest()
    expected = base64.b64encode(digest).decode()
    return hmac.compare_digest(expected, hmac_header.strip())


# ── Qdrant lookups by payload (no dummy-vector search) ─────────────────

def _filter(key: str, value: str) -> qm.Filter:
    return qm.Filter(must=[qm.FieldCondition(key=key, match=qm.MatchValue(value=value))])


def _points_where(key: str, value: str) -> list:
    """All points whose payload[key] == value (paged scroll, no limit cap)."""
    points, offset = [], None
    while True:
        batch, offset = qdrant_store.client.scroll(
            collection_name=qdrant_store.COLLECTION_NAME,
            scroll_filter=_filter(key, value),
            limit=256,
            offset=offset,
            with_payload=True,
            with_vectors=False,
        )
        points.extend(batch)
        if offset is None:
            return points


# ── REST webhook payload → GraphQL-shaped dicts used by transform ──────

def _product_from_payload(payload: dict) -> dict:
    tags = payload.get("tags", "")
    return {
        "id": payload.get("admin_graphql_api_id"),
        "title": payload.get("title"),
        "description": transform.clean_html(payload.get("body_html") or ""),
        "productType": payload.get("product_type"),
        "vendor": payload.get("vendor"),
        "tags": [t.strip() for t in tags.split(",") if t.strip()] if isinstance(tags, str) else (tags or []),
        "handle": payload.get("handle"),
        "status": (payload.get("status") or "active").upper(),
        "hasOnlyDefaultVariant": len(payload.get("variants") or []) <= 1,
        "options": [
            {"name": o.get("name"), "values": o.get("values", [])}
            for o in payload.get("options", [])
        ],
    }


def _variant_from_payload(v: dict, product_options: list[dict]) -> dict:
    # REST variants carry option1/option2/option3, positionally matching the
    # product's options — map them to {name, value} pairs for this variant.
    selected = []
    for i, opt in enumerate(sorted(product_options, key=lambda o: o.get("position", 0)), start=1):
        value = v.get(f"option{i}")
        if value is not None:
            selected.append({"name": opt.get("name"), "value": value})
    inv_item_id = v.get("inventory_item_id")
    return {
        "id": v.get("admin_graphql_api_id"),
        "sku": v.get("sku"),
        "barcode": v.get("barcode"),
        "title": v.get("title"),
        "displayName": v.get("display_name"),
        "position": v.get("position"),
        "price": v.get("price"),
        "compareAtPrice": v.get("compare_at_price"),
        "inventoryQuantity": v.get("inventory_quantity"),
        "availableForSale": v.get("available"),
        "selectedOptions": selected,
        # Keep the inventory link so inventory_levels/update can find the point.
        "inventoryItem": {"id": f"gid://shopify/InventoryItem/{inv_item_id}"} if inv_item_id else {},
    }


# ── Handlers ───────────────────────────────────────────────────────────

def handle_product_update(payload: dict):
    """products/create + products/update: re-embed or payload-update each variant."""
    prod = _product_from_payload(payload)
    if not prod["id"]:
        print("   ⚠  No admin_graphql_api_id in webhook payload, skipping")
        return

    existing = {str(p.id): p.payload or {} for p in _points_where("product_gid", prod["id"])}
    variants = [_variant_from_payload(v, payload.get("options", [])) for v in payload.get("variants", [])]

    to_embed, seen_ids = [], set()
    for var in variants:
        gid = var.get("id") or prod["id"]
        point_id = transform.gid_to_uuid(gid)
        seen_ids.add(point_id)
        meta = transform.build_metadata(prod, var)
        old = existing.get(point_id)
        invalidate_cache(gid)

        if old is not None and old.get("embedding_text_hash") == meta["embedding_text_hash"]:
            print(f"   ⚡ Fast path: payload update for {gid}")
            qdrant_store.client.set_payload(
                collection_name=qdrant_store.COLLECTION_NAME,
                payload=meta,
                points=[point_id],
            )
        else:
            to_embed.append((point_id, meta, transform.build_embedding_text(prod, var)))

    if to_embed:
        print(f"   🔄 Re-embedding {len(to_embed)} variant(s) of {prod['id']}")
        vectors = embed_mod.embed_batch([t for _, _, t in to_embed])
        qdrant_store.upsert_points([
            {"id": pid, "vector": vec, "payload": meta}
            for (pid, meta, _), vec in zip(to_embed, vectors)
        ])

    # Variants removed in Shopify → remove their points.
    stale = [pid for pid in existing if pid not in seen_ids]
    if stale:
        qdrant_store.client.delete(
            collection_name=qdrant_store.COLLECTION_NAME,
            points_selector=qm.PointIdsList(points=stale),
        )
        print(f"   🗑  Removed {len(stale)} deleted variant point(s)")


def handle_product_delete(payload: dict):
    """products/delete: remove every point of the product in one call."""
    gid = payload.get("admin_graphql_api_id") or (
        f"gid://shopify/Product/{payload['id']}" if payload.get("id") else None
    )
    if not gid:
        return
    qdrant_store.client.delete(
        collection_name=qdrant_store.COLLECTION_NAME,
        points_selector=qm.FilterSelector(filter=_filter("product_gid", gid)),
    )
    invalidate_cache(gid)
    print(f"   🗑  Deleted points for product {gid}")


def handle_inventory_update(payload: dict):
    """inventory_levels/update: refresh the per-location snapshot.

    The webhook carries one location's quantity, so only the location
    snapshot is updated; the total is fetched live at query time anyway.
    """
    inv_item_id = payload.get("inventory_item_id")
    if not inv_item_id:
        return
    inv_gid = f"gid://shopify/InventoryItem/{inv_item_id}"
    points = _points_where("inventory_item_gid", inv_gid)
    if not points:
        return
    qdrant_store.client.set_payload(
        collection_name=qdrant_store.COLLECTION_NAME,
        payload={
            "location_quantity_snapshot": payload.get("available"),
            "location_id_snapshot": payload.get("location_id"),
        },
        points=[p.id for p in points],
    )
    for p in points:
        if (p.payload or {}).get("variant_gid"):
            invalidate_cache(p.payload["variant_gid"])
    print(f"   📦 Updated inventory snapshot on {len(points)} point(s)")


def _safe(handler, payload: dict):
    """Background-task wrapper: log failures instead of losing them silently."""
    try:
        handler(payload)
    except Exception as e:
        print(f"   ⚠  Webhook handler {handler.__name__} failed: {e}")


# ── FastAPI router ─────────────────────────────────────────────────────

router = APIRouter()


async def _accept(request: Request, background: BackgroundTasks, handler):
    body = await request.body()
    if not verify_webhook(request.headers.get("X-Shopify-Hmac-Sha256", ""), body):
        raise HTTPException(status_code=401, detail="Invalid HMAC")
    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="Invalid JSON")
    background.add_task(_safe, handler, payload)
    return {"ok": True}


@router.post("/webhook/products/create")
async def webhook_product_create(request: Request, background: BackgroundTasks):
    return await _accept(request, background, handle_product_update)


@router.post("/webhook/products/update")
async def webhook_product_update(request: Request, background: BackgroundTasks):
    return await _accept(request, background, handle_product_update)


@router.post("/webhook/products/delete")
async def webhook_product_delete(request: Request, background: BackgroundTasks):
    return await _accept(request, background, handle_product_delete)


@router.post("/webhook/inventory_levels/update")
async def webhook_inventory_update(request: Request, background: BackgroundTasks):
    return await _accept(request, background, handle_inventory_update)
