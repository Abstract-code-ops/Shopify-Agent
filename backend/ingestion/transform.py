#!/usr/bin/env python3
"""
transform.py — Convert raw bulk-export records into embedding_text + metadata.

Field selections from user:
  Static (embedding): category, description, descriptionHtml, handle, hasOnlyDefaultVariant,
                      onlineStoreUrl, options, productType, productParents, tags, title, variants,
                      vendor, displayName, selectedOptions
  Volatile (live-fetch, snapshot in metadata): compareAtPriceRange, priceRangeV2, compareAtPrice,
                                               inventoryItem, inventoryQuantity, price
  Identifiers: id, sku, barcode, legacyResourceId
"""

import re
import html
import hashlib
import json
import uuid
from typing import Any


# ── Helpers ────────────────────────────────────────────────────────────

def clean_html(text: str) -> str:
    """Strip HTML tags and decode entities from a string."""
    if not text:
        return ""
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def gid_to_uuid(gid: str) -> str:
    """Deterministic UUID v5 from a Shopify GID."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, gid))


# ── Field-selection helpers ────────────────────────────────────────────

STATIC_PRODUCT_FIELDS = {
    "title", "description", "descriptionHtml", "handle", "productType", "vendor",
    "tags", "status", "category", "hasOnlyDefaultVariant", "onlineStoreUrl",
    "seo", "options",
}

STATIC_VARIANT_FIELDS = {
    "title", "displayName", "position", "selectedOptions", "taxable",
}

IDENTIFIER_FIELDS = {"id", "sku", "barcode", "legacyResourceId"}

# metadata snapshot fields (volatile at index time)
SNAPSHOT_FIELDS = {"price", "compareAtPrice", "inventoryQuantity", "availableForSale"}


# ── Build embedding text ───────────────────────────────────────────────

def build_embedding_text(product: dict, variant: dict | None = None) -> str:
    """Concatenate static/descriptive fields into a clean text blob for embedding."""
    parts = []

    # ── Product-level static fields ──
    if title := product.get("title"):
        parts.append(f"Product: {title}")

    if desc := product.get("description"):
        parts.append(clean_html(desc))

    if ptype := product.get("productType"):
        parts.append(f"Type: {ptype}")

    if vendor := product.get("vendor"):
        parts.append(f"Brand: {vendor}")

    if tags := product.get("tags"):
        if isinstance(tags, list):
            parts.append(f"Tags: {', '.join(tags)}")
        elif isinstance(tags, str):
            parts.append(f"Tags: {tags}")

    if handle := product.get("handle"):
        parts.append(f"Handle: {handle}")

    if category := product.get("category"):
        if isinstance(category, dict):
            parts.append(f"Category: {category.get('fullName', category.get('name', ''))}")

    if seo := product.get("seo"):
        if isinstance(seo, dict):
            if seo.get("title"):
                parts.append(f"SEO title: {seo['title']}")
            if seo.get("description"):
                parts.append(f"SEO description: {seo['description']}")

    # Product options
    if options := product.get("options"):
        if isinstance(options, list):
            opt_strs = []
            for opt in options:
                if isinstance(opt, dict):
                    vals = opt.get("values", [])
                    if isinstance(vals, list) and vals:
                        opt_strs.append(f"{opt.get('name', 'Option')}: {', '.join(vals)}")
            if opt_strs:
                parts.append("Options: " + " | ".join(opt_strs))

    # ── Variant-level static fields ──
    if variant:
        if v_title := variant.get("title"):
            parts.append(f"Variant: {v_title}")
        if dname := variant.get("displayName"):
            parts.append(f"Display name: {dname}")
        if sel_opts := variant.get("selectedOptions"):
            if isinstance(sel_opts, list):
                opt_strs = [f"{o.get('name', '')}: {o.get('value', '')}" for o in sel_opts if isinstance(o, dict)]
                if opt_strs:
                    parts.append(" | ".join(opt_strs))

    return "\n".join(parts)


def embedding_text_hash(product: dict, variant: dict | None = None) -> str:
    """Stable hash of the text we embed. Webhooks compare it to decide
    whether a change needs a re-embed (slow path) or only a payload update."""
    text = build_embedding_text(product, variant)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


# ── Build metadata payload ─────────────────────────────────────────────

def build_metadata(product: dict, variant: dict | None = None) -> dict[str, Any]:
    """Build the Qdrant payload (metadata) for a product/variant pair."""
    meta = {}

    # Identifiers
    meta["product_gid"] = product.get("id")
    meta["handle"] = product.get("handle")
    meta["product_type"] = product.get("productType")
    meta["vendor"] = product.get("vendor")
    meta["product_title"] = product.get("title")
    meta["status"] = product.get("status")

    # Tags as a list for filtering
    tags = product.get("tags", [])
    if isinstance(tags, str):
        tags = [t.strip() for t in tags.split(",") if t.strip()]
    meta["tags"] = tags if isinstance(tags, list) else []

    # Category
    cat = product.get("category", {})
    if isinstance(cat, dict):
        meta["category"] = cat.get("fullName") or cat.get("name") or ""

    # Has variants?
    meta["has_only_default_variant"] = product.get("hasOnlyDefaultVariant", True)

    # Hash of the embedded text — lets webhooks skip re-embedding when only
    # price / inventory / other non-embedded fields changed.
    meta["embedding_text_hash"] = embedding_text_hash(product, variant)

    # Variant fields
    if variant:
        meta["variant_gid"] = variant.get("id")
        meta["sku"] = variant.get("sku", "")
        meta["barcode"] = variant.get("barcode", "")
        meta["variant_title"] = variant.get("title", "")
        meta["display_name"] = variant.get("displayName", "")
        meta["variant_position"] = variant.get("position")

        # ⚡ Snapshot of volatile fields — NEVER use these as authoritative
        meta["price_snapshot"] = variant.get("price")
        meta["compare_at_price_snapshot"] = variant.get("compareAtPrice")
        meta["inventory_quantity_snapshot"] = variant.get("inventoryQuantity")
        meta["available_for_sale_snapshot"] = variant.get("availableForSale")

        # Selected option values (for filtering)
        sel_opts = variant.get("selectedOptions", [])
        if isinstance(sel_opts, list):
            for opt in sel_opts:
                if isinstance(opt, dict):
                    key = f"opt_{opt.get('name', '')}".lower().replace(" ", "_")
                    meta[key] = opt.get("value", "")

        # Inventory item info
        inv_item = variant.get("inventoryItem", {})
        if isinstance(inv_item, dict):
            meta["inventory_item_gid"] = inv_item.get("id")
            meta["tracked"] = inv_item.get("tracked")
            meta["requires_shipping"] = inv_item.get("requiresShipping")

            # Inventory levels
            inv_levels = inv_item.get("inventoryLevels", {})
            if isinstance(inv_levels, dict):
                edges = inv_levels.get("edges", [])
                if isinstance(edges, list) and edges:
                    # Take first location's available quantity
                    first = edges[0].get("node", {})
                    if isinstance(first, dict):
                        quantities = first.get("available", [])
                        if isinstance(quantities, list) and quantities:
                            meta["location_quantity_snapshot"] = quantities[0].get("quantity")

    return meta


# ── Build point for Qdrant upsert ──────────────────────────────────────

def build_point(product: dict, variant: dict | None = None) -> dict:
    """Build a single Qdrant point {id, payload, embedding_text}."""
    gid = variant.get("id") if variant else product.get("id")
    point_id = gid_to_uuid(gid)
    return {
        "id": point_id,
        "embedding_text": build_embedding_text(product, variant),
        "payload": build_metadata(product, variant),
        "source_gid": gid,
    }


# ── Parse bulk export results into product+variants ────────────────────

def parse_bulk_records(records: list[dict]) -> list[dict]:
    """
    Parse the flat list of bulk-export lines into structured product objects
    with nested variants.

    The bulk export returns records in order: product, then its variants.
    Products have __parentId = "Product"; variants have __parentId = "ProductVariant".
    """
    products = {}
    # Track the last seen product GID to associate variants
    current_product_id = None

    for rec in records:
        parent_id = rec.get("__parentId")
        if parent_id == "Product":
            # This is a product
            pid = rec.get("id")
            products[pid] = {"product": rec, "variants": []}
            current_product_id = pid
        elif parent_id == "ProductVariant":
            # This is a variant belonging to the current product
            if current_product_id and current_product_id in products:
                products[current_product_id]["variants"].append(rec)
        else:
            # Fallback: if no __parentId, it's a product
            pid = rec.get("id")
            if pid:
                products[pid] = {"product": rec, "variants": []}
                current_product_id = pid

    return list(products.values())


def build_points_from_export(records: list[dict]) -> list[dict]:
    """
    Full pipeline: parse raw records → build one Qdrant point per variant
    (inheriting product-level fields).
    If a product has only the default variant, that single variant point
    still captures everything.
    """
    structured = parse_bulk_records(records)
    points = []
    for entry in structured:
        prod = entry["product"]
        variants = entry["variants"]
        if not variants:
            # Edge case: no variants? Use a null variant
            points.append(build_point(prod, None))
        else:
            for var in variants:
                points.append(build_point(prod, var))
    return points


if __name__ == "__main__":
    # Quick test
    sample_prod = {
        "id": "gid://shopify/Product/123",
        "title": "Test Mattress",
        "description": "<p>Premium <b>foam</b> mattress</p>",
        "productType": "Mattress",
        "vendor": "SleepCo",
        "tags": ["foam", "queen"],
        "handle": "test-mattress",
        "status": "ACTIVE",
        "category": {"name": "Mattresses", "fullName": "Furniture > Mattresses"},
        "hasOnlyDefaultVariant": False,
        "onlineStoreUrl": "https://example.com/test-mattress",
        "options": [{"name": "Size", "values": ["Queen", "King"]}],
        "seo": {"title": "Test Mattress SEO", "description": "Best mattress ever"},
    }
    sample_var = {
        "id": "gid://shopify/ProductVariant/456",
        "sku": "MT-QUEEN-001",
        "title": "Queen",
        "displayName": "Test Mattress - Queen",
        "position": 1,
        "price": "499.00",
        "compareAtPrice": "599.00",
        "inventoryQuantity": 42,
        "availableForSale": True,
        "selectedOptions": [{"name": "Size", "value": "Queen"}],
    }
    pt = build_point(sample_prod, sample_var)
    print("--- Point ID ---")
    print(pt["id"])
    print("\n--- Embedding text ---")
    print(pt["embedding_text"][:500])
    print("\n--- Metadata ---")
    print(json.dumps(pt["payload"], indent=2, default=str))
