"""Copy the whole Shopify catalog into Qdrant.

    uv run python -m pipelines.ingest

Stopped halfway (daily quota, closed terminal)? Run it again: products that are
already stored and unchanged are skipped.

Products go through in groups of 50, two groups at a time: while the photo model works on
one, the next group's photos and text vectors are fetched. Products whose photo Shopify is
still fetching wait until the end.
"""

import asyncio
from time import perf_counter

import httpx
import httpx2  # what Gemini's client uses
from qdrant_client.http.exceptions import ResponseHandlingException
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from backend.catalog import PRODUCT_FIELDS, index_products, photo_url
from backend.shopify import graphql
from backend.timing import report, timed
from backend.vectors import ensure_collection

GROUP = 50
CHECK_EVERY = 30  # seconds
GIVE_UP_AFTER = 10  # checks in a row without a new photo: five minutes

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
PHOTOS_QUERY = """
query ($ids: [ID!]!) {
  nodes(ids: $ids) { ... on Product { id featuredMedia { preview { image { url } } } } }
}
"""


# Repeating a group is safe: what is already stored is skipped.
index_group = retry(
    retry=retry_if_exception_type(
        (httpx.TransportError, httpx2.TransportError, ResponseHandlingException)
    ),
    wait=wait_exponential(max=30),
    stop=stop_after_attempt(6),
    reraise=True,
)(index_products)


async def store_pages():
    cursor, more = None, True
    while more:
        with timed("Shopify"):
            page = (await graphql(PRODUCTS_QUERY, cursor=cursor, size=GROUP))["products"]
        yield page["nodes"]
        cursor, more = page["pageInfo"]["endCursor"], page["pageInfo"]["hasNextPage"]


async def add_photos(products: list[dict]) -> None:
    """Look again for the photos Shopify was still fetching."""
    for start in range(0, len(products), 100):
        group = {p["id"]: p for p in products[start : start + 100]}
        for node in (await graphql(PHOTOS_QUERY, ids=list(group)))["nodes"]:
            if node:  # None: deleted meanwhile
                group[node["id"]]["featuredMedia"] = node["featuredMedia"]


async def main() -> None:
    started = perf_counter()
    await ensure_collection()
    seen, embedded, late = 0, 0, []
    slots = asyncio.Semaphore(2)

    async def index(products: list[dict]) -> None:
        nonlocal embedded
        count = await index_group(products)
        embedded += count
        slots.release()

    async with asyncio.TaskGroup() as tasks:
        async for products in store_pages():
            await slots.acquire()
            tasks.create_task(index([p for p in products if photo_url(p)]))
            seen += len(products)
            late += [p for p in products if not photo_url(p)]
            print(f"{seen} products read, {embedded} embedded, {len(late)} waiting for a photo")

    checks = 0
    while late and checks < GIVE_UP_AFTER:
        await asyncio.sleep(CHECK_EVERY)
        await add_photos(late)
        ready = [p for p in late if photo_url(p)]
        late = [p for p in late if not photo_url(p)]
        checks = 0 if ready else checks + 1
        for start in range(0, len(ready), GROUP):
            embedded += await index_group(ready[start : start + GROUP])
        print(f"{len(ready)} photos arrived, {len(late)} still to come")
    for start in range(0, len(late), GROUP):  # searchable by words at least
        embedded += await index_group(late[start : start + GROUP])

    minutes = (perf_counter() - started) / 60
    print(f"Result: {seen} products checked, {embedded} embedded, {len(late)} without a photo")
    print(f"Result: searchable after {minutes:.1f} min. Time per step: {report()}")


if __name__ == "__main__":
    asyncio.run(main())
