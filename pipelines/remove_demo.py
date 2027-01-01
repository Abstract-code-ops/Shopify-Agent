"""Take the Shopify theme demo products out of the store and the search index.

    uv run python -m pipelines.remove_demo

Their images are for private use only (see pipelines/clothes.py), so run this before
the app is shared. Only products whose handle starts with "demo-" are touched.
"""

import asyncio

from backend.catalog import point_id
from backend.shopify import graphql
from backend.vectors import COLLECTION, qdrant
from pipelines.load_store import PARALLEL, store_products

PREFIX = "demo-"
DELETE = """
mutation ($id: ID!) {
  productDelete(input: { id: $id }) { userErrors { message } }
}
"""


async def main() -> None:
    ids = [gid for handle, gid in (await store_products()).items() if handle.startswith(PREFIX)]
    print(f"Removing {len(ids)} demo products")
    slots, failed = asyncio.Semaphore(PARALLEL), []

    async def delete(gid: str) -> None:
        async with slots:
            errors = (await graphql(DELETE, id=gid))["productDelete"]["userErrors"]
        if errors:
            failed.append(gid)
            print(f"{gid}: {errors}")

    await asyncio.gather(*(delete(gid) for gid in ids))
    # The delete webhook does this too, but only when the live app is running.
    removed = [gid for gid in ids if gid not in failed]
    await qdrant.delete(COLLECTION, points_selector=[point_id(gid) for gid in removed])
    print(f"Result: {len(removed)} removed, {len(failed)} failed")


if __name__ == "__main__":
    asyncio.run(main())
