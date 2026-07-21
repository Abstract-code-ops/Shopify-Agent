"""
search_products.py — Tool for the chat agent to search products via vector DB + live bridge.

This is registered as a callable tool with the pydantic_ai agent.
The agent decides when to invoke it based on the conversation context.
"""

import json
import os
import sys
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

    # "from <brand>" or "by <vendor>" pattern
    for pattern in ["from ", "by ", "brand "]:
        idx = lower_msg.find(pattern)
        if idx >= 0:
            rest = user_message[idx + len(pattern):].strip().split()[0]
            # Strip punctuation
            rest = rest.strip(".,;:!?")
            if rest:
                filters["vendor"] = rest

    # "type <product_type>" pattern
    for pattern in ["type ", "category "]:
        idx = lower_msg.find(pattern)
        if idx >= 0:
            rest = user_message[idx + len(pattern):].strip().split()[0]
            rest = rest.strip(".,;:!?")
            if rest:
                # Check the word after "type" — if it's "of" or "is", skip
                if rest.lower() in ("of", "is", "=", ":"):
                    continue
                filters["product_type"] = rest

    return filters if filters else None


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
        filters = _parse_filters(query)
        
        # Call the retrieval bridge
        result = resolve_live_data(
            query_text=query,
            limit=min(limit, 20),
            filters=filters,
        )
        
        # Transform results for the agent — compact but complete
        products = []
        for r in result.get("results", []):
            products.append({
                "title": r.get("title", "Unknown"),
                "handle": r.get("handle"),
                "description": r.get("description", "")[:300],  # truncate for LLM context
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
        "Filters for vendor/brand or product type are extracted automatically."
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
