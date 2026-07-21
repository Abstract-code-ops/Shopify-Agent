#!/usr/bin/env python3
"""
Shopify Admin GraphQL API Introspection Script
Discovers all queryable fields on Product and its nested types.
"""

import json
import os
import sys
import urllib.request
import urllib.error
from collections import OrderedDict

# ── Config from .env ──────────────────────────────────────────────────
STORE_URL = os.getenv("SHOPIFY_STORE_URL") or open("../.env").read().split("SHOPIFY_STORE_URL=")[1].split("\n")[0].strip()
ADMIN_TOKEN = os.getenv("SHOPIFY_ACCESS_TOKEN") or open("../.env").read().split("SHOPIFY_ACCESS_TOKEN=")[1].split("\n")[0].strip()
API_VERSION = os.getenv("SHOPIFY_API_VERSION", "2024-10")

API_ENDPOINT = f"https://{STORE_URL}/admin/api/{API_VERSION}/graphql.json"

HEADERS = {
    "Content-Type": "application/json",
    "X-Shopify-Access-Token": ADMIN_TOKEN,
}

# ── Introspection Queries ─────────────────────────────────────────────

# Full GraphQL introspection: dump the entire schema
INTROSPECTION_QUERY = """
query IntrospectionQuery {
  __schema {
    types {
      name
      kind
      description
      fields {
        name
        description
        type {
          name
          kind
          ofType {
            name
            kind
            ofType {
              name
              kind
              ofType {
                name
                kind
              }
            }
          }
        }
      }
    }
  }
}
"""

# Metafield definitions queries
METAFIELD_DEFS_PRODUCT = """
query MetafieldDefsProduct {
  metafieldDefinitions(ownerType: PRODUCT, first: 50) {
    nodes {
      id
      name
      key
      namespace
      type {
        name
      }
      description
    }
  }
}
"""

METAFIELD_DEFS_VARIANT = """
query MetafieldDefsVariant {
  metafieldDefinitions(ownerType: PRODUCTVARIANT, first: 50) {
    nodes {
      id
      name
      key
      namespace
      type {
        name
      }
      description
    }
  }
}
"""


def graphql_request(query, description=""):
    """Execute a GraphQL query against the Admin API."""
    data = json.dumps({"query": query}).encode("utf-8")
    req = urllib.request.Request(API_ENDPOINT, data=data, headers=HEADERS, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            result = json.loads(resp.read().decode("utf-8"))
            if "errors" in result:
                print(f"  ⚠  GraphQL errors for {description}: {result['errors']}", file=sys.stderr)
            return result.get("data")
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8")
        print(f"  ❌ HTTP {e.code} for {description}: {body}", file=sys.stderr)
        return None
    except Exception as e:
        print(f"  ❌ Error for {description}: {e}", file=sys.stderr)
        return None


def unwrap_type(t):
    """Unwrap non-null/list wrappers to get the base named type."""
    if t is None:
        return "Unknown", "SCALAR"
    name = t.get("name")
    kind = t.get("kind")
    of_type = t.get("ofType")
    if of_type:
        return unwrap_type(of_type)
    return name, kind


def is_list_type(t):
    """Check if a type is a LIST or wraps a LIST."""
    if t is None:
        return False
    kind = t.get("kind")
    of_type = t.get("ofType")
    if kind == "LIST":
        return True
    if of_type:
        return is_list_type(of_type)
    return False


def format_type(t):
    """Return a readable type string like '[String!]!' or 'Int'."""
    if t is None:
        return "Unknown"
    kind = t["kind"]
    name = t.get("name")
    of_type = t.get("ofType")

    non_null_suffix = "!" if kind == "NON_NULL" else ""
    list_prefix = ""
    list_suffix = ""

    if kind == "NON_NULL":
        inner = format_type(of_type)
        return f"{inner}!"
    elif kind == "LIST":
        inner = format_type(of_type)
        return f"[{inner}]"
    else:
        return name or "Unknown"


def find_type(schema, type_name):
    """Find a type by name in the schema types list."""
    for t in schema.get("__schema", {}).get("types", []):
        if t["name"] == type_name:
            return t
    return None


def collect_fields(schema, type_name, visited=None, depth=0, max_depth=4):
    """
    Recursively collect fields from a type and its nested object types.
    Returns a dict: type_name -> list of field dicts.
    """
    if visited is None:
        visited = set()
    if type_name in visited or depth > max_depth:
        return {}
    visited.add(type_name)

    type_obj = find_type(schema, type_name)
    if not type_obj or not type_obj.get("fields"):
        return {}

    result = OrderedDict()
    fields = []
    for f in type_obj["fields"]:
        base_name, base_kind = unwrap_type(f["type"])
        is_list = is_list_type(f["type"])
        fields.append({
            "name": f["name"],
            "type": format_type(f["type"]),
            "base_type": base_name,
            "base_kind": base_kind,
            "is_list": is_list,
            "description": (f.get("description") or "").strip(),
        })
    result[type_name] = fields

    # Recurse into nested object/connection types (those we care about)
    nested_targets = {
        "ProductVariant", "InventoryItem", "InventoryLevel",
        "SelectedOption", "Image", "MediaImage", "Metafield",
        "SEO", "ProductOption", "Media", "MediaContentType",
        "MoneyV2", "CurrencyCode",
    }

    for f in type_obj["fields"]:
        base_name, base_kind = unwrap_type(f["type"])
        if base_kind == "OBJECT" and base_name in nested_targets and base_name not in visited:
            sub = collect_fields(schema, base_name, visited, depth + 1, max_depth)
            result.update(sub)
        # Also follow connections (e.g. [ProductVariant!]!)
        if base_kind in ("OBJECT", "INTERFACE") and base_name not in visited:
            # Check if this is a named OBJECT type we care about
            if base_name in nested_targets:
                sub = collect_fields(schema, base_name, visited, depth + 1, max_depth)
                result.update(sub)

    return result


def classify_field(name, base_type, description):
    """Classify a field as static/descriptive, volatile/live, or identifier."""
    name_lower = name.lower()
    desc_lower = description.lower()

    # Identifiers
    if name in ("id", "gid", "legacyResourceId") or name.endswith("Id") or name in ("sku", "barcode", "upc", "ean", "isbn"):
        return "identifier"

    # Volatile / live (price, inventory, availability)
    if any(k in name_lower for k in ("price", "inventory", "available", "stock", "quantity")):
        return "volatile"
    if any(k in name_lower for k in ("displayName",)):  # displayName might be user-facing computed
        if "price" in name_lower or "inventory" in name_lower:
            return "volatile"

    # Static / descriptive — default for most fields
    return "static"


def main():
    print("=" * 72)
    print("  Shopify Admin API Introspection — Product Schema Report")
    print(f"  Store: {STORE_URL}  |  API: {API_VERSION}")
    print("=" * 72)

    # Step 1: Full schema introspection
    print("\n📡 Fetching full GraphQL schema...")
    schema = graphql_request(INTROSPECTION_QUERY, "full schema introspection")
    if not schema:
        print("❌ Failed to fetch schema. Check credentials and endpoint.")
        sys.exit(1)
    print("✅ Schema received.")

    # Step 2: Collect fields for Product and nested types
    print("\n🔍 Extracting fields for Product and nested types...")
    type_map = collect_fields(schema, "Product")

    # Step 3: Fetch metafield definitions
    print("\n📡 Fetching metafield definitions...")
    mf_product = graphql_request(METAFIELD_DEFS_PRODUCT, "metafieldDefinitions(PRODUCT)")
    mf_variant = graphql_request(METAFIELD_DEFS_VARIANT, "metafieldDefinitions(PRODUCTVARIANT)")

    # ── Generate Report ───────────────────────────────────────────────

    def print_field_table(title, fields, indent=""):
        """Print fields in a markdown table row format grouped by classification."""
        if not fields:
            print(f"{indent}_No fields found._\n")
            return
        # Header
        print(f"{indent}| Field | Type | Classification | Description |")
        print(f"{indent}|------|------|---------------|-------------|")
        for f in sorted(fields, key=lambda x: (classify_field(x["name"], x["base_type"], x["description"]), x["name"])):
            cls = classify_field(f["name"], f["base_type"], f["description"])
            # Emoji markers
            marker = {"static": "📄", "volatile": "⚡", "identifier": "🔑"}
            cls_label = {"static": "static (embed)", "volatile": "volatile (live fetch)", "identifier": "identifier (join key)"}
            print(f"{indent}| {marker[cls]} `{f['name']}` | `{f['type']}` | {cls_label[cls]} | {f['description'][:90] or '—'} |")

    print("\n\n" + "─" * 72)
    print("📋  FIELD REPORT")
    print("─" * 72)

    # Product fields
    print("\n## Product Fields\n")
    product_fields = type_map.get("Product", [])
    print_field_table("Product", product_fields)

    # ProductVariant fields
    print("\n## ProductVariant Fields\n")
    variant_fields = type_map.get("ProductVariant", [])
    print_field_table("ProductVariant", variant_fields)

    # InventoryItem fields
    print("\n## InventoryItem Fields\n")
    inv_item_fields = type_map.get("InventoryItem", [])
    print_field_table("InventoryItem", inv_item_fields)

    # InventoryLevel fields
    print("\n## InventoryLevel Fields\n")
    inv_level_fields = type_map.get("InventoryLevel", [])
    print_field_table("InventoryLevel", inv_level_fields)

    # Image fields
    print("\n## Image / MediaImage Fields\n")
    image_fields = type_map.get("Image", []) + type_map.get("MediaImage", [])
    print_field_table("Image / MediaImage", image_fields)

    # Metafield fields
    print("\n## Metafield Fields\n")
    metafield_fields = type_map.get("Metafield", [])
    print_field_table("Metafield", metafield_fields)

    # SelectedOption fields
    print("\n## SelectedOption Fields\n")
    option_fields = type_map.get("SelectedOption", [])
    print_field_table("SelectedOption", option_fields)

    # ProductOption fields
    print("\n## ProductOption Fields\n")
    product_option_fields = type_map.get("ProductOption", [])
    print_field_table("ProductOption", product_option_fields)

    # SEO fields
    print("\n## SEO Fields\n")
    seo_fields = type_map.get("SEO", [])
    print_field_table("SEO", seo_fields)

    # Metafield Definitions
    print("\n" + "─" * 72)
    print("📋  CUSTOM METAFIELD DEFINITIONS")
    print("─" * 72)

    print("\n### Product Metafield Definitions\n")
    if mf_product:
        nodes = mf_product.get("metafieldDefinitions", {}).get("nodes", [])
        if nodes:
            print("| Namespace | Key | Name | Type | Description |")
            print("|-----------|-----|------|------|-------------|")
            for mf in nodes:
                print(f"| {mf['namespace']} | `{mf['key']}` | {mf['name']} | {mf['type']['name']} | {mf.get('description') or '—'} |")
        else:
            print("_No custom metafield definitions found for Product._")
    else:
        print("_Query failed or no data._")

    print("\n### ProductVariant Metafield Definitions\n")
    if mf_variant:
        nodes = mf_variant.get("metafieldDefinitions", {}).get("nodes", [])
        if nodes:
            print("| Namespace | Key | Name | Type | Description |")
            print("|-----------|-----|------|------|-------------|")
            for mf in nodes:
                print(f"| {mf['namespace']} | `{mf['key']}` | {mf['name']} | {mf['type']['name']} | {mf.get('description') or '—'} |")
        else:
            print("_No custom metafield definitions found for ProductVariant._")
    else:
        print("_Query failed or no data._")

    print("\n\n" + "=" * 72)
    print("  REPORT COMPLETE")
    print("  Legend:  📄 = static/descriptive (good for embeddings)")
    print("           ⚡ = volatile/live (fetch on demand—don't embed)")
    print("           🔑 = identifier (used as join keys)")
    print("=" * 72)


if __name__ == "__main__":
    main()
