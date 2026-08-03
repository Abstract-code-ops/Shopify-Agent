"""
search_products.py — Tool for the chat agent to search products via vector DB + live bridge.

This is registered as a callable tool with the pydantic_ai agent.
The agent decides when to invoke it based on the conversation context and
extracts structured `filters` from the user's natural-language query — the
available filter fields/values are listed in the agent's system prompt
(see format_filter_vocab), so filtering reflects the LLM's understanding of
the query instead of keyword heuristics.
"""

import os
import sys
import time
from typing import Any

# Ensure ingestion modules are importable
_INGESTION_DIR = os.path.join(os.path.dirname(__file__), "..", "ingestion")
if _INGESTION_DIR not in sys.path:
    sys.path.insert(0, _INGESTION_DIR)

from retrieval_bridge import resolve_live_data

try:
    from backend.tracing import trace
except Exception:  # standalone usage — tracing is best-effort
    def trace(stage: str, **data):
        pass


# ── Filter vocabulary (drives both the tool prompt and sanitization) ─────

# Static payload fields the agent may filter on. `opt_*` variant option
# fields (color, size, material, ...) are discovered dynamically from the
# catalog since they vary per store.
_FILTER_FIELDS = ("vendor", "product_type", "category", "status", "sku", "tags")

# Agent-facing synonyms → actual Qdrant payload field names.
_FILTER_ALIASES = {
    "brand": "vendor",
    "type": "product_type",
    "producttype": "product_type",
    "product type": "product_type",
    "product-type": "product_type",
    "tag": "tags",
    "availability": "status",
    "lifecycle": "status",
}

_OPTION_VOCAB_TTL = 600  # seconds — re-check vocabulary when data changes
# Option keys that are NOT attribute filters (e.g. variant titles like "Black")
# — excluded by exact key, not substring, so e.g. opt_subtitle stays valid.
_OPTION_VOCAB_EXCLUDE = ("opt_title",)

_vocab_cache: tuple[float, dict[str, list[str]]] | None = None


def get_filter_vocab() -> dict[str, list[str]]:
    """
    Distinct filter values currently stored in Qdrant, keyed by payload field.

    Returns e.g. {"opt_color": ["Black", "Navy", ...], "opt_size": ["Medium", ...],
    "vendor": ["Marsell", ...], "product_type": ["women's dresses", ...],
    "status": ["ACTIVE"], "category": [...], "tags": [...], "sku": [...]}.

    Drives (a) the agent prompt — which filters exist and which values are
    valid — and (b) filter sanitization in search_products. Cached for
    _OPTION_VOCAB_TTL seconds; fails open (empty dict) when Qdrant is down.
    """
    global _vocab_cache
    now = time.time()
    if _vocab_cache and now - _vocab_cache[0] < _OPTION_VOCAB_TTL:
        return _vocab_cache[1]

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
                    if key.startswith("opt_"):
                        # Options are attribute filters (color, size, ...) — except
                        # variant-title options, which aren't attributes.
                        if key in _OPTION_VOCAB_EXCLUDE:
                            continue
                        if isinstance(value, str) and value.strip():
                            vocab.setdefault(key, set()).add(value.strip())
                    elif key in _FILTER_FIELDS:
                        if isinstance(value, list):
                            for v in value:
                                if isinstance(v, str) and v.strip():
                                    vocab.setdefault(key, set()).add(v.strip())
                        elif isinstance(value, str) and value.strip():
                            vocab.setdefault(key, set()).add(value.strip())
            if offset is None:
                break
    except Exception as e:
        # Fail open — but do NOT cache the failure, otherwise the prompt says
        # "no filters" and opt_* filters are dropped for the full TTL after
        # Qdrant recovers.
        print(f"   ⚠  Could not load filter vocabulary: {e}")
        return {}

    _vocab_cache = (now, {k: sorted(v) for k, v in vocab.items()})
    return _vocab_cache[1]


def format_filter_vocab(vocab: dict[str, list[str]] | None = None) -> str:
    """
    Render the available-filter vocabulary as a prompt section telling the
    agent which `filters` it may pass to search_products and which values
    are valid for each field.
    """
    vocab = vocab if vocab is not None else get_filter_vocab()
    if not vocab:
        return (
            "Available filters: none currently known (catalog vocabulary "
            "unavailable) — search without filters."
        )

    lines = [
        "Available filters for search_products — pass them in the `filters` "
        "argument. Each filter is an exact-match condition ANDed with the others.",
    ]
    order = ["product_type", "vendor", "category", "status", "tags", "sku"]
    seen = set(order)
    keys = order + sorted(k for k in vocab if k not in seen)

    labels = {
        "product_type": "product_type (product type/category of the item)",
        "vendor": "vendor (brand)",
        "status": "status (product lifecycle status)",
        "category": "category (merchandising category path)",
        "tags": "tags (product tags; matches any product carrying this tag)",
        "sku": "sku (stock-keeping unit)",
    }

    for key in keys:
        values = vocab.get(key)
        if not values:
            continue
        if len(values) > 30:
            shown = ", ".join(repr(v) for v in values[:30]) + f", ... ({len(values)} total)"
        else:
            shown = ", ".join(repr(v) for v in values)
        label = labels.get(key, f"{key} (variant option: color, size, material, ...)")
        lines.append(f"- {label}: {shown}")

    lines.append(
        "Rules: only use fields and values listed above; never invent a value. "
        "Leave `filters` empty ({}) when the query is purely semantic."
    )
    return "\n".join(lines)


def _match_vocab_value(vocab: dict[str, list[str]], field: str, value: str) -> str | None:
    """Return `value` in the casing Qdrant stores (case-insensitive), or None."""
    target = value.strip().lower()
    for stored in vocab.get(field, []):
        if stored.lower() == target:
            return stored
    return None


def _sanitize_filters(filters: dict[str, str] | None) -> dict[str, str] | None:
    """
    Normalize agent-supplied filters before handing them to the vector search:
    - map synonyms (brand → vendor, type → product_type)
    - drop unknown fields (the agent can only filter on catalog fields)
    - case-normalize values to the casing Qdrant stores, so exact matches hit

    Returns None when no usable filters remain. Unknown values are kept as-is
    (they may be legitimate new catalog entries); the unfiltered-retry fallback
    in search_products covers values that match nothing.
    """
    if not filters:
        return None

    vocab = get_filter_vocab()
    # Static fields are always admissible; opt_* only if seen in the catalog.
    known_fields = set(_FILTER_FIELDS) | set(vocab)

    cleaned: dict[str, str] = {}
    for key, value in filters.items():
        if not isinstance(key, str) or not isinstance(value, str) or not value.strip():
            continue
        field = _FILTER_ALIASES.get(key.strip().lower(), key.strip().lower())
        if field not in known_fields:
            continue  # unknown field — the agent invented it; ignore rather than fail
        stored = _match_vocab_value(vocab, field, value)
        cleaned[field] = stored or value.strip()

    return cleaned or None


# ── Tool implementation ─────────────────────────────────────────────────

def search_products(
    query: str,
    limit: int = 8,
    filters: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    """
    Search Shopify products using semantic vector search, optionally filtered.

    The query is embedded and matched against the Qdrant vector database,
    combined with exact-match payload filters (vendor, product_type, status,
    category, sku, tags, and variant options like opt_color/opt_size) supplied
    by the caller. Results are enriched with live (authoritative) price and
    availability data from Shopify.

    Args:
        query: Natural language search query (e.g. "foam mattress queen size").
        limit: Maximum number of results to return (default 8, max 20).
        filters: Optional exact-match payload filters, e.g.
            {"product_type": "women's dresses", "opt_color": "Red"}.
            Field names and values should come from the available-filters
            list in the system prompt. Conditions are ANDed together.

    Returns:
        A list of product result dicts with keys:
        - title, description, price, compare_at_price, inventory_quantity,
          available_for_sale, image_url, storefront_url, product_type, vendor,
          tags, score, sku, handle, options, selected_options
        - price_is_stale: bool (True means live fetch failed)
        - inventory_is_stale: bool
        - filters_dropped + filter_note: set on every result when the requested
          filters matched nothing and the search was retried unfiltered —
          caveat that these are similar, not filter-exact, products.
    """
    try:
        limit = max(1, min(int(limit), 20))
        filters = _sanitize_filters(filters)

        # ── Observability: what the agent actually searched with ───────
        trace(
            "tool.search_products",
            query=query[:300],
            limit=limit,
            filters=filters,
        )

        # Call the retrieval bridge
        result = resolve_live_data(
            query_text=query,
            limit=limit,
            filters=filters,
        )

        # Fallback: the filters matched nothing in the catalog (e.g. a value
        # the store doesn't sell). Retry unfiltered so the user still gets
        # semantically-relevant results instead of an empty list — and flag the
        # drop so the LLM can caveat that the requested filters didn't match.
        filters_dropped = False
        if not result.get("results") and filters:
            print(f"   ⚠  Filtered search returned 0 hits ({filters}); retrying unfiltered")
            filters_dropped = True
            result = resolve_live_data(
                query_text=query,
                limit=limit,
                filters=None,
            )

        # Transform results for the agent — compact but complete
        products = []
        for r in result.get("results", []):
            product = {
                "title": r.get("title", "Unknown"),
                "handle": r.get("handle"),
                "description": (r.get("description") or "")[:120],  # short snippet — small, not detailed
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
            }
            if filters_dropped:
                product["filters_dropped"] = True
                product["filter_note"] = (
                    f"No products matched the requested filters {filters}; "
                    "these are semantically similar products instead."
                )
            products.append(product)

        # ── Observability: what the search returned ────────────────────
        trace(
            "tool.search_products.result",
            n=len(products),
            titles=[p.get("title") for p in products],
            scores=[p.get("score") for p in products],
            filters_dropped=filters_dropped,
        )

        return products

    except Exception as e:
        # Log the error and return a user-friendly message via the tool result
        print(f"   ⚠  search_products error: {e}")
        return [{"error": f"Search failed: {str(e)}"}]


TOOL_DEFINITION = {
    "name": "search_products",
    "description": (
        "Search Shopify products using semantic (vector) search, optionally "
        "narrowed by exact-match filters. Use this when the user asks about "
        "products, wants recommendations, or needs product information "
        "(pricing, availability, details). Natural language queries work best "
        "(e.g. 'foam mattress queen size'). Extract structured `filters` from "
        "the user's question (vendor/brand, product type, color, size, "
        "material, tags, status, category) using only the fields and values "
        "listed in the system prompt's available-filters section; leave "
        "`filters` empty when the query is purely semantic. If a result carries "
        "filters_dropped=true, the requested filters matched nothing and the "
        "results are semantically similar instead — say so to the user."
    ),
    # NOTE: pydantic_ai builds the callable's JSON schema from the function
    # signature + docstring (agents.py); only `name`/`description` are consumed.
}
