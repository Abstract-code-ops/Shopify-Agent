"""Give clothes already in the store one name per type: "Dresses" and "Midi Dress" become "Dress".

    uv run python -m pipelines.merge_types --preview   # no changes: shows what would become what
    uv run python -m pipelines.merge_types
    uv run python -m pipelines.ingest                  # then bring the search up to date

New loads get these names from the start (pipelines/clothes.py).
"""

import argparse
import asyncio
from collections import Counter, defaultdict

from backend.shopify import graphql
from pipelines.clothes import one_type
from pipelines.load_store import PARALLEL

PRODUCTS = """
query ($cursor: String, $size: Int!) {
  products(first: $size, after: $cursor) {
    nodes { id handle title productType }
    pageInfo { hasNextPage endCursor }
  }
}
"""
UPDATE = """
mutation ($product: ProductUpdateInput!) {
  productUpdate(product: $product) { userErrors { message } }
}
"""


async def to_change() -> list[tuple[dict, str]]:
    """Each product whose type gets another name, with that name."""
    found, cursor, more = [], None, True
    while more:
        page = (await graphql(PRODUCTS, cursor=cursor, size=250))["products"]
        for p in page["nodes"]:
            new = one_type(p["productType"], p["title"])
            if p["handle"].startswith(("livo-", "demo-")) and new != p["productType"]:
                found.append((p, new))
        cursor, more = page["pageInfo"]["endCursor"], page["pageInfo"]["hasNextPage"]
    return found


async def main(preview: bool) -> None:
    changes = await to_change()
    names: dict[str, Counter] = defaultdict(Counter)
    for p, new in changes:
        names[new][p["productType"] or "(none)"] += 1
    for new, old in sorted(names.items()):
        print(f"{new}: " + ", ".join(f"{name} {n}" for name, n in old.most_common()))
    if preview:
        print(f"{len(changes)} products would change")
        return

    slots, failed = asyncio.Semaphore(PARALLEL), []

    async def update(p: dict, new: str) -> None:
        async with slots:
            result = await graphql(UPDATE, product={"id": p["id"], "productType": new})
        if errors := result["productUpdate"]["userErrors"]:
            failed.append(p)
            print(f"{p['handle']}: {errors}")

    await asyncio.gather(*(update(*change) for change in changes))
    print(f"Result: {len(changes) - len(failed)} types changed, {len(failed)} failed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--preview", action="store_true")
    asyncio.run(main(parser.parse_args().preview))
