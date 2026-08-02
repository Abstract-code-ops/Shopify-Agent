"""
search_products.py — Tool for the chat agent to search products via vector DB + live bridge.

This is registered as a callable tool with the pydantic_ai agent.
The agent decides when to invoke it based on the conversation context.
"""

import json
import os
import re
import sys
import time
from typing import Any

# Ensure ingestion modules are importable
_INGESTION_DIR = os.path.join(os.path.dirname(__file__), "..", "ingestion")
if _INGESTION_DIR not in sys.path:
    sys.path.insert(0, _INGESTION_DIR)

from retrieval_bridge import resolve_live_data


# ── Natural-language filter parser ──────────────────────────────────────

# Common filter keywords mapped to Qdrant payload field names
_FILTER_MAP = {
    "product_type": "productType",
    "product type": "productType",
    "product-type": "productType",
    "type": "productType",
    "vendor": "vendor",
    "brand": "vendor",
    "category": "category",
    "tag": "tags",
    "tags": "tags",
    "status": "status",
    "sku": "sku",
}

# Value normalizers (lowercase keyword fields)
_KEYWORD_FIELDS = {"product_type", "vendor", "category", "status"}


# Words that can follow "from/by/brand" in a query without being a vendor name
_VENDOR_STOPWORDS = {
    "price", "prices", "pricing", "sale", "sales", "stock", "the", "a", "an",
    "us", "me", "you", "your", "wool", "cotton", "linen", "leather", "silk",
    "cashmere", "polyester", "hemp", "what", "which", "where", "how",
}


def _parse_filters(user_message: str) -> dict[str, str] | None:
    """
    Attempt to extract filter conditions from natural language.
    Very simple keyword-based parser. Patterns like:
      "mattresses from brand SleepCo" → {"vendor": "SleepCo"}
      "queen size foam mattress" → no filter (all semantic)
      "products of type Mattress" → {"productType": "Mattress"}
    Returns None if no filters detected.
    """
    # Look for "from <vendor/brand>" pattern
    lower_msg = user_message.lower()
    filters = {}

    def _next_word(idx: int) -> str:
        """Word right after the pattern match, or '' if the message ends there."""
        rest = user_message[idx:].strip().split()
        if not rest:
            return ""
        return rest[0].strip(".,;:!?")

    # "from <brand>" or "by <vendor>" pattern
    for pattern in ["from ", "by ", "brand "]:
        idx = lower_msg.find(pattern)
        if idx < 0:
            continue
        word = _next_word(idx + len(pattern)).lower()
        # "sorted by price", "made from wool" etc. are not vendor mentions
        if word and word not in _VENDOR_STOPWORDS:
            filters["vendor"] = _normalize_field_value("vendor", word)

    # "type <product_type>" pattern
    for pattern in ["type ", "category "]:
        idx = lower_msg.find(pattern)
        if idx < 0:
            continue
        word = _next_word(idx + len(pattern))
        # Check the word after "type" — if it's "of" or "is", skip
        if word and word.lower() not in ("of", "is", "=", ":", "and", "the"):
            filters["product_type"] = _normalize_field_value("product_type", word)

    return filters if filters else None


# ── Option-value filter extraction ──────────────────────────────────────

_OPTION_VOCAB_TTL = 600  # seconds — re-check vocabulary when data changes
# Option keys that are NOT attribute filters (e.g. variant titles like "Black")
_OPTION_VOCAB_EXCLUDE = ("title",)
# Option values that are also common English words — too ambiguous to filter on
_OPTION_VALUE_STOPLIST = {"check"}

_option_vocab_cache: tuple[float, dict[str, list[str]]] | None = None


def _get_option_vocab() -> dict[str, list[str]]:
    """
    Distinct option values currently stored in Qdrant, keyed by payload field.

    Returns e.g. {"opt_color": ["Black", "Navy", ...], "opt_size": ["Medium", ...],
    "vendor": ["Marsell", ...], "product_type": ["women's dresses", ...]}.
    opt_* entries drive attribute-filter extraction; vendor/product_type are used
    to normalize explicit "from/by/type" mentions to the casing Qdrant stores.
    """
    global _option_vocab_cache
    now = time.time()
    if _option_vocab_cache and now - _option_vocab_cache[0] < _OPTION_VOCAB_TTL:
        return _option_vocab_cache[1]

    import qdrant_store

    vocab: dict[str, set[str]] = {}
    try:
        offset = None
        while True:
            points, offset = qdrant_store.client.scroll(
                collection_name=qdrant_store.COLLECTION_NAME,
                limit=1000,
                offset=offset,
                with_payload=True,
                with_vectors=False,
            )
            for p in points:
                payload = p.payload or {}
                for key, value in payload.items():
                    if not isinstance(value, str) or not value.strip():
                        continue
                    # Options are attribute filters (color, size, ...) — except
                    # variant-title options, which aren't attributes.
                    if key.startswith("opt_"):
                        if any(ex in key for ex in _OPTION_VOCAB_EXCLUDE):
                            continue
                    # vendor/product_type are also attribute-like filters.
                    elif key not in ("vendor", "product_type"):
                        continue
                    vocab.setdefault(key, set()).add(value.strip())
            if offset is None:
                break
    except Exception as e:
        print(f"   ⚠  Could not load option vocabulary: {e}")
        vocab = {}

    _option_vocab_cache = (now, {k: list(v) for k, v in vocab.items()})
    return _option_vocab_cache[1]


def _normalize_field_value(field: str, word: str) -> str:
    """
    Return `word` in the casing Qdrant actually stores, so case-sensitive
    keyword matches succeed. Falls back to the raw word when unknown.
    """
    vocab = _get_option_vocab()
    word_lower = word.lower()
    for stored in vocab.get(field, []):
        if stored.lower() == word_lower:
            return stored
    return word


def _extract_option_filters(user_message: str) -> dict[str, str]:
    """
    Detect option values (color, size, material, ...) mentioned in the query.

    Examples: "what dresses they have in red" → {"opt_color": "Red"}
              "red dress size medium"        → {"opt_size": "Medium", "opt_color": "Red"}
              "off white top"                → {"opt_color": "Off White"}
    Only matches values that actually exist in the catalog. Single-character
    values (e.g. size "S") are skipped — "women's" would otherwise match "S".
    Phrases matching multiple option fields (e.g. "leather" is both a color
    and a material) are skipped as ambiguous; longer phrases win over
    sub-phrases ("off white" over "white").
    """
    vocab = _get_option_vocab()
    if not vocab:
        return {}
    lower_msg = f" {re.sub(r'\s+', ' ', user_message.lower()).strip()} "

    # phrase -> [(key, value), ...] for every stored value whose text appears in the query
    matches: dict[str, list[tuple[str, str]]] = {}
    for key, values in vocab.items():
        if not key.startswith("opt_"):
            continue  # vendor/product_type handled by _parse_filters instead
        for value in values:
            v_lower = " ".join(value.lower().split())
            if len(v_lower) < 2 or v_lower in _OPTION_VALUE_STOPLIST:
                continue
            if re.search(rf"(?<![a-z0-9]){re.escape(v_lower)}(?![a-z0-9])", lower_msg):
                matches.setdefault(v_lower, []).append((key, value))

    filters: dict[str, str] = {}
    for phrase in sorted(matches, key=len, reverse=True):
        candidates = matches[phrase]
        # Ambiguous phrase (one value, several option fields) — skip, let the
        # vector search decide.
        if len({key for key, _ in candidates}) > 1:
            continue
        key, value = candidates[0]
        filters.setdefault(key, value)  # most specific (longest) phrase wins per key
    return filters


# ── Category refinement ─────────────────────────────────────────────────

# Product-category words we can spot in a query and use to prefer matching results
_CATEGORY_TOKENS = frozenset({
    "dress", "dresses", "top", "tops", "pant", "pants", "trouser", "trousers",
    "shoe", "shoes", "boot", "boots", "sandal", "sandals", "heel", "heels",
    "coat", "coats", "jacket", "jackets", "skirt", "skirts", "knit", "knits",
    "knitwear", "shirt", "shirts", "sweater", "sweaters", "jean", "jeans",
    "bag", "bags", "necklace", "necklaces", "ring", "rings", "earring",
    "earrings", "scarf", "scarves", "hat", "hats", "glove", "gloves",
    "sock", "socks", "lingerie", "swim", "swimwear", "short", "shorts",
    "jumper", "jumpers", "hoodie", "hoodies", "tee", "tees", "t-shirt",
    "t-shirts", "blouse", "blouses", "cardigan", "cardigans", "gown", "gowns",
    "jumpsuit", "jumpsuits", "suit", "suits", "vest", "vests", "tank", "tanks",
    "camisole", "camisoles", "legging", "leggings", "belt", "belts", "wallet",
    "wallets", "watch", "watches", "accessory", "accessories", "footwear",
    "button-up", "button-ups", "oxford", "oxfords",
})


def _category_words(query: str) -> set[str]:
    """Product-category words mentioned in the query (e.g. {'dress'})."""
    return {w for w in re.findall(r"[a-z0-9-]+", query.lower()) if w in _CATEGORY_TOKENS}


# ── Tool implementation ─────────────────────────────────────────────────

def search_products(query: str, limit: int = 8) -> list[dict[str, Any]]:
    """
    Search Shopify products using semantic vector search.
    
    The query is embedded and matched against the Qdrant vector database.
    Results are enriched with live (authoritative) price/availability data
    from Shopify.
    
    Args:
        query: Natural language search query (e.g. "foam mattress queen size")
        limit: Maximum number of results to return (default 8, max 20)
    
    Returns:
        A list of product result dicts with keys:
        - title, description, price, compare_at_price, inventory_quantity,
          available_for_sale, image_url, storefront_url, product_type, vendor,
          tags, score, sku, handle, options, selected_options
        - price_is_stale: bool (True means live fetch failed)
        - inventory_is_stale: bool
    """
    try:
        filters = _parse_filters(query) or {}
        filters.update(_extract_option_filters(query))
        limit = max(1, min(int(limit), 20))

        # Call the retrieval bridge
        result = resolve_live_data(
            query_text=query,
            limit=min(limit, 20),
            filters=filters or None,
        )

        # Fallback: the filters matched nothing in the catalog (e.g. a color
        # the store doesn't sell). Retry unfiltered so the user still gets
        # semantically-relevant results instead of an empty list.
        if not result.get("results") and filters:
            print(f"   ⚠  Filtered search returned 0 hits ({filters}); retrying unfiltered")
            result = resolve_live_data(
                query_text=query,
                limit=min(limit, 20),
                filters=None,
            )

        # Category refinement: if the query names a product category (e.g.
        # "dresses"), keep only results whose title/product_type match it, so a
        # "red dresses" query doesn't surface red shoes or accessories. If no
        # result matches the category (e.g. "dress shirts" stored as button-ups),
        # keep the original list rather than returning nothing.
        category_words = _category_words(query)
        if category_words and result.get("results"):
            kept = []
            for r in result["results"]:
                type_text = (r.get("product_type") or "").lower()
                title_text = (r.get("title") or "").lower()
                if any(
                    re.search(rf"(?<![a-z0-9]){re.escape(w)}(?![a-z0-9])", type_text)
                    or re.search(rf"(?<![a-z0-9]){re.escape(w)}(?![a-z0-9])", title_text)
                    for w in category_words
                ):
                    kept.append(r)
            if kept:
                result["results"] = kept
        
        # Transform results for the agent — compact but complete
        products = []
        for r in result.get("results", []):
            products.append({
                "title": r.get("title", "Unknown"),
                "handle": r.get("handle"),
                "description": (r.get("description") or "")[:300],  # truncate for LLM context
                "price": r.get("price"),
                "compare_at_price": r.get("compare_at_price"),
                "inventory_quantity": r.get("inventory_quantity"),
                "available_for_sale": r.get("available_for_sale"),
                "sku": r.get("sku"),
                "image_url": r.get("image_url"),
                "storefront_url": r.get("storefront_url"),
                "product_type": r.get("product_type"),
                "vendor": r.get("vendor"),
                "tags": r.get("tags"),
                "score": round(r.get("score", 0), 4),
                "gid": r.get("gid"),
                "variant_gid": r.get("variant_gid"),
                "product_gid": r.get("product_gid"),
                "options": r.get("options"),
                "selected_options": r.get("selected_options"),
                "price_is_stale": r.get("price_is_stale", False),
                "inventory_is_stale": r.get("inventory_is_stale", False),
            })
        
        return products
    
    except Exception as e:
        # Log the error and return a user-friendly message via the tool result
        print(f"   ⚠  search_products error: {e}")
        return [{"error": f"Search failed: {str(e)}"}]


# Typical filter structure for the LLM tool description:
# Filters (optional) can be extracted from natural language:
# - vendor/brand
# - product type / category
# Example: "queen mattresses from SleepCo" → filters vendor=SleepCo

TOOL_DEFINITION = {
    "name": "search_products",
    "description": (
        "Search Shopify products using semantic (vector) search. "
        "Use this when the user asks about products, wants recommendations, "
        "or needs product information (pricing, availability, details). "
        "Natural language queries work best (e.g. 'foam mattress queen size'). "
        "Filters for vendor/brand, product type, color, size, and other option "
        "values are extracted automatically when the user mentions them."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "query": {
                "type": "string",
                "description": "Natural language search query",
            },
            "limit": {
                "type": "integer",
                "description": "Maximum results (1-20, default 8)",
                "default": 8,
            },
        },
        "required": ["query"],
    },
}
