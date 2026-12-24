"""Copy the whole Shopify catalog into Qdrant.

    uv run python -m pipelines.ingest

Stopped halfway (daily quota, closed terminal)? Run it again: products that are
already stored and unchanged are skipped.
"""

import asyncio

from backend.catalog import PRODUCT_FIELDS, index_products
from backend.shopify import graphql
from backend.vectors import ensure_collection

PAGE_SIZE = 10
PAUSE = 5  # seconds after each embedding call: stays under Gemini's free 30k tokens a minute

PRODUCTS_QUERY = (
    """
query ($cursor: String, $size: Int!) {
  products(first: $size, after: $cursor, query: "status:active") {
    nodes { ...ProductFields }
    pageInfo { hasNextPage endCursor }
  }
}
"""
    + PRODUCT_FIELDS
)


async def main() -> None:
    await ensure_collection()
    cursor, seen, embedded = None, 0, 0
    while True:
        page = (await graphql(PRODUCTS_QUERY, cursor=cursor, size=PAGE_SIZE))["products"]
        count = await index_products(page["nodes"])
        seen, embedded = seen + len(page["nodes"]), embedded + count
        print(f"{seen} products checked, {embedded} texts embedded")
        if not page["pageInfo"]["hasNextPage"]:
            return
        cursor = page["pageInfo"]["endCursor"]
        if count:
            await asyncio.sleep(PAUSE)


if __name__ == "__main__":
    asyncio.run(main())
