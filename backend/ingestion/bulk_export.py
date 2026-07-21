#!/usr/bin/env python3
"""
bulk_export.py — Shopify Bulk Operations API wrapper.

Uses bulkOperationRunQuery to export products/variants/inventory in one shot,
then polls currentBulkOperation until completion, and downloads the result.
"""

import json
import os
import time
import urllib.request
import urllib.error
import gzip
import io

# ── Config ─────────────────────────────────────────────────────────────
STORE_URL     = os.getenv("SHOPIFY_STORE_URL",     "test-store-sicheen.myshopify.com")
ADMIN_TOKEN   = os.getenv("SHOPIFY_ACCESS_TOKEN",  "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")
API_VERSION   = os.getenv("SHOPIFY_API_VERSION",   "2024-10")
API_ENDPOINT  = f"https://{STORE_URL}/admin/api/{API_VERSION}/graphql.json"
HEADERS       = {"Content-Type": "application/json", "X-Shopify-Access-Token": ADMIN_TOKEN}

POLL_INTERVAL = 5  # seconds between status checks


# ── GraphQL helper ─────────────────────────────────────────────────────
def _gql(query: str, description: str = ""):
    data = json.dumps({"query": query}).encode()
    req = urllib.request.Request(API_ENDPOINT, data=data, headers=HEADERS, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            result = json.loads(resp.read().decode())
            if result.get("errors"):
                raise RuntimeError(f"GraphQL errors [{description}]: {result['errors']}")
            return result.get("data")
    except urllib.error.HTTPError as e:
        body = e.read().decode()
        raise RuntimeError(f"HTTP {e.code} [{description}]: {body}")


# ── Bulk query ─────────────────────────────────────────────────────────
# The GraphQL query string embedded in the bulk operation.
# We select all static + identifier fields, plus snapshot of price fields.
BULK_QUERY = """
mutation {
  bulkOperationRunQuery(
    query: \"\"\"
      {
        products {
          edges {
            node {
              __parentId: __typename
              id
              handle
              title
              description
              descriptionHtml
              productType
              vendor
              tags
              status
              category {
                name
                fullName
              }
              hasOnlyDefaultVariant
              onlineStoreUrl
              seo {
                title
                description
              }
              options {
                id
                name
                position
                values
              }
              variants {
                edges {
                  node {
                    __parentId: __typename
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
                      inventoryLevels {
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
                    selectedOptions {
                      name
                      value
                    }
                    taxable
                    availableForSale
                    sellableOnlineQuantity
                  }
                }
              }
            }
          }
        }
      }
    \"\"\"
  ) {
    bulkOperation {
      id
      status
    }
    userErrors {
      field
      message
    }
  }
}
"""


# ── Public API ─────────────────────────────────────────────────────────
def run_bulk_export() -> list[dict]:
    """Run a full bulk export and return parsed results as a list of dicts."""
    # 1. Create the bulk operation
    print("🚀 Submitting bulkOperationRunQuery...")
    data = _gql(BULK_QUERY, "bulkOperationRunQuery")
    op_data = data.get("bulkOperationRunQuery", {})
    user_errors = op_data.get("userErrors", [])
    if user_errors:
        raise RuntimeError(f"Bulk operation creation failed: {user_errors}")
    bulk_op = op_data.get("bulkOperation", {})
    op_id = bulk_op.get("id")
    status = bulk_op.get("status")
    print(f"   Operation ID: {op_id}  |  initial status: {status}")

    # 2. Poll until completed
    POLL_QUERY = """
    query {
      currentBulkOperation {
        id
        status
        errorCode
        createdAt
        completedAt
        objectCount
        fileSize
        url
        query
      }
    }
    """
    while True:
        time.sleep(POLL_INTERVAL)
        cur = _gql(POLL_QUERY, "currentBulkOperation")
        op = cur.get("currentBulkOperation", {})
        s = op.get("status")
        print(f"   Status: {s}  |  objects: {op.get('objectCount')}  |  url: {'yes' if op.get('url') else 'no'}")
        if s == "COMPLETED":
            break
        if s == "FAILED":
            raise RuntimeError(f"Bulk operation FAILED: errorCode={op.get('errorCode')}")
        # CANCELED / RUNNING / CREATED — keep polling

    # 3. Download the result
    result_url = op.get("url")
    print(f"📥 Downloading from: {result_url}")
    req_dl = urllib.request.Request(result_url)
    with urllib.request.urlopen(req_dl, timeout=300) as resp:
        raw = resp.read()

    # 4. Decompress and parse (Shopify returns newline-delimited JSON, gzipped)
    buf = io.BytesIO(raw)
    try:
        decompressed = gzip.GzipFile(fileobj=buf).read().decode("utf-8")
    except Exception:
        # Might not be gzipped
        decompressed = raw.decode("utf-8")

    lines = [line for line in decompressed.strip().split("\n") if line.strip()]
    print(f"   {len(lines)} result lines received")

    # 5. Build structured records
    # Each line is a JSON object with structure like:
    #   {"id":"gid://shopify/Product/123","title":"...","__parentId":"..."}
    # Products have __parentId = "Product"
    # Variants have __parentId = "ProductVariant"
    # They appear in order: product, then its variants.
    records = []
    for line in lines:
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError as e:
            print(f"   ⚠  Skipping unparseable line: {e}")

    print(f"✅ Bulk export complete — {len(records)} raw records")
    return records


if __name__ == "__main__":
    results = run_bulk_export()
    print(json.dumps(results[:2], indent=2, default=str)[:2000])
