"""Copy the whole Shopify catalog into Qdrant.

    uv run python -m pipelines.ingest

Stopped halfway (daily quota, closed terminal)? Run it again: products that are
already stored and unchanged are skipped.
"""

import asyncio

import httpx
import httpx2  # what Gemini's client uses
from qdrant_client.http.exceptions import ResponseHandlingException
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from backend.catalog import PRODUCT_FIELDS, index_products
from backend.shopify import graphql
from backend.vectors import ensure_collection

PAGE_SIZE = 10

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


# Repeating a page is safe: what is already stored is skipped.
index_page = retry(
    retry=retry_if_exception_type(
        (httpx.TransportError, httpx2.TransportError, ResponseHandlingException)
    ),
    wait=wait_exponential(max=30),
    stop=stop_after_attempt(6),
    reraise=True,
)(index_products)


async def main() -> None:
    await ensure_collection()
    cursor, seen, embedded, no_photo = None, 0, 0, 0
    while True:
        page = (await graphql(PRODUCTS_QUERY, cursor=cursor, size=PAGE_SIZE))["products"]
        count = await index_page(page["nodes"])
        seen, embedded = seen + len(page["nodes"]), embedded + count
        no_photo += sum(p["featuredMedia"] is None for p in page["nodes"])
        counts = f"{seen} products checked, {embedded} embedded, {no_photo} without a photo"
        if not page["pageInfo"]["hasNextPage"]:
            print(f"Result: {counts}")
            return
        print(counts)
        cursor = page["pageInfo"]["endCursor"]


if __name__ == "__main__":
    asyncio.run(main())
