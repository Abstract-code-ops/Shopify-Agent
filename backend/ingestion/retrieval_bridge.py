#!/usr/bin/env python3
"""
retrieval_bridge.py — The query-time bridge between Qdrant vector search and live Shopify data.

Design (per Instructions.md):
  1. Query Qdrant with vector + payload filters in one call
  2. Extract variant_gid / product_gid from hits
  3. Batch live-fetch via Shopify's `nodes(ids: [...])` GraphQL field
  4. Prefer Storefront API (separate token) for customer-facing reads
  5. In-memory LRU cache with 5-30s TTL in front of live fetch
  6. Fail-open: fall back to Qdrant snapshot with stale flag
  7. Return merged result with semantic rank + live data
"""

import json
import os
import time
import urllib.request
import urllib.error
from collections import OrderedDict
from typing import Any

import sys
import os
# Ensure sibling modules are importable when run as script
_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
if _THIS_DIR not in sys.path:
    sys.path.insert(0, _THIS_DIR)

import embed as embed_mod
import qdrant_store

try:
    from backend.tracing import trace
except Exception:  # standalone usage — tracing is best-effort
    def trace(stage: str, **data):
        pass

# ── Config ─────────────────────────────────────────────────────────────
STORE_URL = os.getenv("SHOPIFY_STORE_URL", "test-store-sicheen.myshopify.com")
ADMIN_TOKEN = os.getenv("SHOPIFY_ACCESS_TOKEN")
STOREFRONT_TOKEN = os.getenv("SHOPIFY_STOREFRONT_TOKEN", "")
API_VERSION = os.getenv("SHOPIFY_API_VERSION", "2024-10")
ADMIN_API = f"https://{STORE_URL}/admin/api/{API_VERSION}/graphql.json"
STOREFRONT_API = f"https://{STORE_URL}/api/{API_VERSION}/graphql.json"

HEADERS_ADMIN = {"Content-Type": "application/json", "X-Shopify-Access-Token": ADMIN_TOKEN}
HEADERS_STOREFRONT = {"Content-Type": "application/json", "X-Shopify-Storefront-Access-Token": STOREFRONT_TOKEN}

CACHE_TTL = int(os.getenv("BRIDGE_CACHE_TTL", "15"))  # seconds
CACHE_MAX_SIZE = int(os.getenv("BRIDGE_CACHE_MAX", "500"))


# ── LRU Cache ──────────────────────────────────────────────────────────

class LRUCache:
    """Simple in-memory LRU cache with TTL."""

    def __init__(self, maxsize: int = CACHE_MAX_SIZE, ttl: int = CACHE_TTL):
        self._maxsize = maxsize
        self._ttl = ttl
        self._store: OrderedDict[str, tuple[float, Any]] = OrderedDict()

    def get(self, key: str) -> Any | None:
        if key not in self._store:
            return None
        ts, value = self._store[key]
        if time.time() - ts > self._ttl:
            del self._store[key]
            return None
        self._store.move_to_end(key)
        return value

    def set(self, key: str, value: Any):
        self._store[key] = (time.time(), value)
        self._store.move_to_end(key)
        while len(self._store) > self._maxsize:
            self._store.popitem(last=False)

    def invalidate(self, key: str):
        self._store.pop(key, None)


_live_cache = LRUCache()


# ── GraphQL helpers ────────────────────────────────────────────────────

def _gql(endpoint: str, headers: dict, query: str, description: str = ""):
    data = json.dumps({"query": query}).encode()
    req = urllib.request.Request(endpoint, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            result = json.loads(resp.read().decode())
            if result.get("errors"):
                raise RuntimeError(f"GraphQL errors [{description}]: {result['errors']}")
            return result.get("data")
    except urllib.error.HTTPError as e:
        body = e.read().decode()
        raise RuntimeError(f"HTTP {e.code} [{description}]: {body}")


def _gql_admin(query: str, desc: str = ""):
    return _gql(ADMIN_API, HEADERS_ADMIN, query, desc)


def _gql_storefront(query: str, desc: str = ""):
    headers = HEADERS_STOREFRONT if STOREFRONT_TOKEN else HEADERS_ADMIN
    api = STOREFRONT_API if STOREFRONT_TOKEN else ADMIN_API
    return _gql(api, headers, query, desc)


# ── Live data fetch (batch via nodes) ──────────────────────────────────

LIVE_QUERY = """
query LiveData($ids: [ID!]!) {
  nodes(ids: $ids) {
    ... on ProductVariant {
      id
      title
      displayName
      price
      compareAtPrice
      availableForSale
      inventoryQuantity
      sellableOnlineQuantity
      sku
      barcode
      selectedOptions {
        name
        value
      }
      product {
        id
        title
        handle
        description
        productType
        vendor
        tags
        onlineStoreUrl
        featuredMedia {
          ... on MediaImage {
            image {
              url
              altText
              width
              height
            }
          }
        }
        seo {
          title
          description
        }
        options {
          name
          values
        }
      }
    }
    ... on Product {
      id
      title
      handle
      description
      productType
      vendor
      tags
      onlineStoreUrl
      totalInventory
      featuredMedia {
        ... on MediaImage {
          image {
            url
            altText
            width
            height
          }
        }
      }
      seo {
        title
        description
      }
      options {
        name
        values
      }
    }
  }
}
"""


def _gql_with_vars(endpoint: str, headers: dict, query: str, variables: dict, description: str = ""):
    """Execute a GraphQL query with variables."""
    payload = json.dumps({"query": query, "variables": variables}).encode()
    req = urllib.request.Request(endpoint, data=payload, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            result = json.loads(resp.read().decode())
            if result.get("errors"):
                raise RuntimeError(f"GraphQL errors [{description}]: {result['errors']}")
            return result.get("data")
    except urllib.error.HTTPError as e:
        body = e.read().decode()
        raise RuntimeError(f"HTTP {e.code} [{description}]: {body}")


def fetch_live_data(gids: list[str], use_storefront: bool = False) -> dict[str, Any]:
    """
    Batch-fetch live data for a list of GIDs using Shopify's nodes() field.
    Returns dict mapping GID → live data dict.
    Uses cache for recently-fetched items.
    """
    # Check cache first
    uncached = []
    result = {}
    for gid in gids:
        cached = _live_cache.get(gid)
        if cached is not None:
            result[gid] = cached
        else:
            uncached.append(gid)

    if not uncached:
        return result

    # Batch fetch uncached GIDs
    if use_storefront and STOREFRONT_TOKEN:
        api = STOREFRONT_API
        headers = HEADERS_STOREFRONT
        api_name = "Storefront"
    else:
        api = ADMIN_API
        headers = HEADERS_ADMIN
        api_name = "Admin"
    print(f"   🔍 Fetching {len(uncached)} GIDs via {api_name} API nodes()...")

    # Shopify's nodes field accepts up to 250 IDs per query
    BATCH = 250
    for i in range(0, len(uncached), BATCH):
        batch_ids = uncached[i : i + BATCH]
        variables = {"ids": batch_ids}
        data = _gql_with_vars(
            api, headers,
            LIVE_QUERY, variables,
            f"nodes({len(batch_ids)} GIDs)"
        )
        if not data:
            print(f"   ⚠  Live fetch returned null for batch {i // BATCH}")
            continue
        nodes = data.get("nodes", [])
        for node in nodes:
            if node and node.get("id"):
                _live_cache.set(node["id"], node)
                result[node["id"]] = node

    return result


# ── Main bridge function ───────────────────────────────────────────────

def resolve_live_data(
    query_text: str,
    *,
    limit: int = 10,
    filters: dict[str, str] | None = None,
    use_storefront: bool = False,
) -> dict:
    """
    Main retrieval bridge.

    1. Embed the query text
    2. Search Qdrant with vector + optional payload filters
    3. Extract GIDs from hits
    4. Batch live-fetch
    5. Merge results with stale fallback

    Returns:
    {
      "results": [
        {
          "score": 0.92,
          "gid": "gid://shopify/ProductVariant/...",
          "product_gid": "...",
          "handle": "...",
          "title": "...",
          "description": "...",
          "price": "49.99",          # LIVE
          "compare_at_price": "...",  # LIVE
          "inventory_quantity": 42,   # LIVE
          "available_for_sale": True, # LIVE
          "image_url": "...",
          "seo_title": "...",
          "seo_description": "...",
          "options": [...],
          "selected_options": [...],
          "tags": [...],
          "product_type": "...",
          "vendor": "...",
          "sku": "...",
          "price_is_stale": False,    # False when live fetch succeeds
        },
        ...
      ],
      "meta": {
        "total_hits": 10,
        "live_fetch_success": True,
        "cache_hits": 0,
      }
    }
    """
    # 1. Embed the query
    query_vector = embed_mod.embed_text(query_text)

    # 2. Search Qdrant — fetch extra candidates so filtering out
    #    out-of-stock products (step 4) still leaves up to `limit` results.
    candidate_limit = min(max(limit * 2, limit + 5), 40)
    hits = qdrant_store.search(query_vector, limit=candidate_limit, filter_dict=filters)
    trace(
        "qdrant.hits",
        candidate_limit=candidate_limit,
        hit_count=len(hits),
        hits=[
            {
                "id": h["id"],
                "score": round(h["score"], 4),
                "title": h["payload"].get("product_title"),
                "product_type": h["payload"].get("product_type"),
            }
            for h in hits
        ],
    )
    candidate_gids = []
    for hit in hits:
        gid = hit["payload"].get("variant_gid") or hit["payload"].get("product_gid")
        if gid:
            candidate_gids.append(gid)

    # 3. Batch live fetch
    live_data = {}
    live_success = True
    try:
        live_data = fetch_live_data(candidate_gids, use_storefront=use_storefront)
    except Exception as e:
        print(f"   ⚠  Live fetch failed: {e}")
        live_success = False

    # 4. Merge
    results = []
    cache_hits = 0
    dropped_out_of_stock = 0
    for hit in hits:
        payload = hit["payload"]
        gid = payload.get("variant_gid") or payload.get("product_gid", "")
        live = live_data.get(gid, {})
        is_stale = gid not in live_data

        if not is_stale:
            cache_hits += 1

        # Determine if live result is a ProductVariant (has "product" field) or Product
        is_variant = bool(live.get("product")) if live else False

        # Extract product-level fields from correct location
        prod = live.get("product", live) if live else {}

        image_url = None
        if live:
            media = prod.get("featuredMedia") or live.get("featuredMedia")
            if isinstance(media, dict) and media.get("image"):
                image_url = media["image"].get("url")

        result = {
            "score": hit["score"],
            "gid": gid,
            "is_variant": is_variant,
            "product_gid": (prod.get("id") if is_variant else live.get("id")) if live else payload.get("product_gid"),
            "variant_gid": live.get("id") if (live and is_variant) else payload.get("variant_gid"),
            "handle": prod.get("handle") if live else payload.get("handle"),
            "title": prod.get("title") if live else payload.get("product_title"),
            "display_name": live.get("displayName") if live else payload.get("display_name"),
            "variant_title": live.get("title") if live else payload.get("variant_title"),
            "description": prod.get("description") if live else None,
            "price": live.get("price") if live else payload.get("price_snapshot"),
            "compare_at_price": live.get("compareAtPrice") if live else payload.get("compare_at_price_snapshot"),
            "inventory_quantity": live.get("inventoryQuantity") if live else payload.get("inventory_quantity_snapshot"),
            "available_for_sale": live.get("availableForSale") if live else payload.get("available_for_sale_snapshot"),
            "sku": live.get("sku") if live else payload.get("sku"),
            "image_url": image_url,
            "product_type": prod.get("productType") if live else payload.get("product_type"),
            "vendor": prod.get("vendor") if live else payload.get("vendor"),
            "tags": prod.get("tags") if live else payload.get("tags"),
            "options": prod.get("options") if live else None,
            "selected_options": live.get("selectedOptions") if live else None,
            "seo_title": (prod.get("seo") or {}).get("title") if live else None,
            "seo_description": (prod.get("seo") or {}).get("description") if live else None,
            "online_store_url": prod.get("onlineStoreUrl") if live else None,
            # ⚠️  Stale flags
            "price_is_stale": is_stale,
            "inventory_is_stale": is_stale,
            "snapshot_at_index_time": not is_stale,
            # Payload metadata pass-through
            "category": payload.get("category"),
            "inventory_item_gid": payload.get("inventory_item_gid"),
            "requires_shipping": payload.get("requires_shipping"),
        }

        # Build storefront URL if we have the handle
        if result["handle"]:
            result["storefront_url"] = f"https://{STORE_URL}/products/{result['handle']}"

        # Never surface out-of-stock products: drop results Shopify reports
        # as unavailable. Unknown availability (stale fallback without a
        # snapshot) is kept — we can't confirm it's out of stock.
        if result["available_for_sale"] is False:
            dropped_out_of_stock += 1
            continue

        results.append(result)

    # Cap to the requested number of in-stock results.
    results = results[:limit]

    # ── Observability: what survived the merge ─────────────────────────
    trace(
        "qdrant.merged",
        kept=len(results),
        dropped_out_of_stock=dropped_out_of_stock,
        live_fetch_success=live_success,
        cache_hits=cache_hits,
        hits_requested=limit,
    )

    return {
        "results": results,
        "meta": {
            "total_hits": len(results),
            "live_fetch_success": live_success,
            "cache_hits": cache_hits,
            "query_text": query_text[:100],
        },
    }


# ── Utility: invalidate cache for a specific GID ───────────────────────

def invalidate_cache(gid: str):
    """Call this from webhook handler when a product updates."""
    _live_cache.invalidate(gid)


if __name__ == "__main__":
    # Quick test
    import sys
    query = " ".join(sys.argv[1:]) or "foam mattress queen size"
    print(f"🔍 Query: '{query}'")
    result = resolve_live_data(query, limit=3)
    print(json.dumps(result, indent=2, default=str)[:3000])
