#!/usr/bin/env python3
"""
direct_export.py — Direct GraphQL fetch of all products + variants.
Skip the async Bulk Operations API — for small stores this is much faster.
"""

import json
import os
import urllib.request
import urllib.error

STORE_URL     = os.getenv("SHOPIFY_STORE_URL",     "test-store-sicheen.myshopify.com")
ADMIN_TOKEN   = os.getenv("SHOPIFY_ACCESS_TOKEN",  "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")
API_VERSION   = os.getenv("SHOPIFY_API_VERSION",   "2024-10")
API_ENDPOINT  = f"https://{STORE_URL}/admin/api/{API_VERSION}/graphql.json"
HEADERS       = {"Content-Type": "application/json", "X-Shopify-Access-Token": ADMIN_TOKEN}

PRODUCTS_QUERY = """
query($cursor: String) {
  products(first: 50, after: $cursor) {
    edges {
      cursor
      node {
        id
        handle
        title
        description
        descriptionHtml
        productType
        vendor
        tags
        status
        category { name fullName }
        hasOnlyDefaultVariant
        onlineStoreUrl
        seo { title description }
        options { id name position values }
        variants(first: 50) {
          edges {
            node {
              id
              sku
              barcode
              title
              displayName
              position
              price
              compareAtPrice
              inventoryQuantity
              inventoryItem {
                id
                sku
                tracked
                requiresShipping
                inventoryLevels(first: 5) {
                  edges {
                    node {
                      id
                      available: quantities(names: ["available"]) {
                        name
                        quantity
                      }
                    }
                  }
                }
              }
              selectedOptions { name value }
              taxable
              availableForSale
              sellableOnlineQuantity
            }
          }
        }
      }
    }
    pageInfo { hasNextPage endCursor }
  }
}
"""


def _gql(query: str, variables: dict = None, desc: str = ""):
    payload = json.dumps({"query": query, "variables": variables or {}}).encode()
    req = urllib.request.Request(API_ENDPOINT, data=payload, headers=HEADERS, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            result = json.loads(resp.read().decode())
            if result.get("errors"):
                raise RuntimeError(f"GraphQL errors [{desc}]: {result['errors']}")
            return result.get("data")
    except urllib.error.HTTPError as e:
        body = e.read().decode()
        raise RuntimeError(f"HTTP {e.code} [{desc}]: {body}")


def run_direct_export() -> list[dict]:
    """Fetch all products + variants directly via GraphQL pagination."""
    records = []
    cursor = None
    page = 0

    while True:
        page += 1
        print(f"   Fetching page {page}...")
        data = _gql(PRODUCTS_QUERY, {"cursor": cursor}, f"products page {page}")
        products_data = data.get("products", {})
        edges = products_data.get("edges", [])
        page_info = products_data.get("pageInfo", {})

        for edge in edges:
            node = edge.get("node", {})
            # Add __parentId for compatibility with existing transform
            product_rec = dict(node)
            product_rec["__parentId"] = "Product"

            variants = product_rec.pop("variants", {}).get("edges", [])
            records.append(product_rec)

            for ve in variants:
                var_node = ve.get("node", {})
                var_rec = dict(var_node)
                var_rec["__parentId"] = "ProductVariant"
                records.append(var_rec)

        if not page_info.get("hasNextPage"):
            break
        cursor = page_info.get("endCursor")

    print(f"   → {len(records)} total records ({page} page(s))")
    return records


if __name__ == "__main__":
    import dotenv
    dotenv.load_dotenv()
    rows = run_direct_export()
    print(f"\nExported {len(rows)} records")
    # Show first product
    for r in rows:
        if r.get("__parentId") == "Product":
            print(f"  Product: {r.get('title')} | Type: {r.get('productType')} | Vendor: {r.get('vendor')}")
            print(f"    Variants: {sum(1 for x in rows if x.get('__parentId') == 'ProductVariant')}")
            break
