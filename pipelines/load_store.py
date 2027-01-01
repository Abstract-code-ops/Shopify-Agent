"""Create the described products in the Shopify store.

    uv run python -m pipelines.load_store --preview    # no changes: shows how products come out
    uv run python -m pipelines.load_store --limit 20   # a small first load
    uv run python -m pipelines.load_store              # the rest

Products already in the store are skipped, so it can be stopped and run again.
ABO has no prices or stock: both are made up here, the same way every time.
"""

import argparse
import asyncio
import random
import re
from collections import Counter
from html import escape
from time import perf_counter

import httpx

from backend.shopify import ShopifyError, graphql
from pipelines.describe import saved, selected

MAX_PHOTOS = 4
PARALLEL = 4
UNKNOWN = ("Not stated", "Other")

CATEGORIES = {  # Shopify's own, github.com/Shopify/product-taxonomy
    "Anklet": "aa-6-1",
    "Bracelet": "aa-6-3",
    "Necklace": "aa-6-8",
    "Shoes": "aa-8",
    "Athletic shoes": "aa-8-1",
    "Boots": "aa-8-3",
    "Sandals": "aa-8-6",
    "Slippers": "aa-8-7",
    "Sneakers": "aa-8-8",
    "Flats": "aa-8-9",
    "Heels": "aa-8-10",
    "Loafers": "aa-8",  # Shopify has no category of their own for these two
    "Dress shoes": "aa-8",
}

# ABO files some earrings and rings under necklaces and bracelets.
RIGHT = re.compile(r"\b(necklace|pendant|chain|choker|bracelet|bangle|anklet)s?\b", re.IGNORECASE)
WRONG = re.compile(r"\b(earring|ring|stud|brooch|cufflink)s?\b", re.IGNORECASE)


def misfiled(abo: dict, text: dict) -> bool:
    title = text["title"]
    return abo["product_type"] != "SHOES" and bool(WRONG.search(title)) and not RIGHT.search(title)


def build_product(abo: dict, text: dict, location_id: str) -> dict:
    """`abo` is a line of selected.jsonl, `text` what describe.py wrote for it."""
    title, sizes = text["title"][:255], abo["sizes"]
    options = {k: text[k.lower()] for k in ("Color", "Material") if text[k.lower()] not in UNKNOWN}
    if options.get("Material") == "Faux leather":  # the same shoes are "Synthetic" elsewhere
        options["Material"] = "Synthetic"

    made_up = random.Random(abo["abo_id"])
    precious = text["material"] in ("Gold", "Platinum") or "diamond" in title.lower()
    is_shoe = abo["product_type"] == "SHOES"
    low, high = (150, 600) if is_shoe else (900, 4000) if precious else (90, 500)
    price = str(made_up.randrange(low, high, 5))

    listings = [({"Size": s["size"]}, s["abo_id"]) for s in sizes] or [({}, abo["abo_id"])]

    return {
        "handle": f"abo-{abo['abo_id'].lower()}",
        "title": title,
        "descriptionHtml": f"<p>{escape(text['description'])}</p>",
        "vendor": text["brand"] or "Unbranded",
        "productType": text["product_type"],
        "category": f"gid://shopify/TaxonomyCategory/{CATEGORIES[text['product_type']]}",
        "tags": [] if text["shopper"] in UNKNOWN else [text["shopper"]],
        "status": "ACTIVE",
        "files": [
            {"originalSource": url, "contentType": "IMAGE", "alt": title}
            for url in abo["images"][:MAX_PHOTOS]
        ],
        "productOptions": [{"name": k, "values": [{"name": v}]} for k, v in options.items()]
        + ([{"name": "Size", "values": [{"name": s["size"]} for s in sizes]}] if sizes else []),
        "variants": [
            {
                "sku": sku,
                "price": price,
                "optionValues": [{"optionName": k, "name": v} for k, v in (options | size).items()],
                "inventoryItem": {"tracked": True},
                "inventoryQuantities": [
                    {
                        "locationId": location_id,
                        "name": "available",
                        # A size can be sold out, but never the whole product.
                        "quantity": made_up.randint(0 if i else 1, 12),
                    }
                ],
            }
            for i, (size, sku) in enumerate(listings)
        ],
    }


HANDLES = """
query ($cursor: String) {
  products(first: 250, after: $cursor) {
    nodes { id handle }
    pageInfo { hasNextPage endCursor }
  }
}
"""
CREATE = """
mutation ($handle: String!, $input: ProductSetInput!) {
  productSet(identifier: { handle: $handle }, input: $input, synchronous: true) {
    product { id }
    userErrors { field message }
  }
}
"""


async def store_products() -> dict[str, str]:
    """Handle → product ID of everything in the store."""
    found, cursor, more = {}, None, True
    while more:
        page = (await graphql(HANDLES, cursor=cursor))["products"]
        found |= {p["handle"]: p["id"] for p in page["nodes"]}
        cursor, more = page["pageInfo"]["endCursor"], page["pageInfo"]["hasNextPage"]
    return found


async def location() -> str:
    locations = await graphql("{ locations(first: 1) { nodes { id } } }")
    return locations["locations"]["nodes"][0]["id"]


async def load(described: list[tuple[dict, dict]], limit: int | None) -> None:
    location_id = await location()
    await create_all([build_product(abo, text, location_id) for abo, text in described], limit)


async def create_all(products: list[dict], limit: int | None) -> None:
    """Create the products the store doesn't have yet, at most `limit` of them."""
    done = await store_products()
    missing = [p for p in products if p["handle"] not in done]
    random.Random(1).shuffle(missing)  # so that a first few are a mix of kinds
    todo = missing[:limit]
    loaded = len(products) - len(missing)
    print(f"{len(products)} products, {loaded} already in the store, creating {len(todo)}")

    slots = asyncio.Semaphore(PARALLEL)
    results, started = Counter(), perf_counter()

    async def create(product: dict) -> None:
        async with slots:
            try:
                result = await graphql(CREATE, handle=product["handle"], input=product)
                errors = result["productSet"]["userErrors"]
            except (ShopifyError, httpx.TransportError) as error:  # one must not stop the rest
                errors = repr(error)
        results["failed" if errors else "created"] += 1
        if errors:
            print(f"{product['handle']}: {errors}")
        if results.total() % 50 == 0:
            print(f"{results.total()} of {len(todo)}")

    await asyncio.gather(*(create(p) for p in todo))
    minutes = (perf_counter() - started) / 60
    print(
        f"Result: {results['created']} created in {minutes:.1f} min, {results['failed']} failed, "
        f"{loaded} already there"
    )


def preview(described: list[tuple[dict, dict]]) -> None:
    products = [build_product(abo, text, "location") for abo, text in described]
    for name, values in {
        "Types": [p["productType"] for p in products],
        "For": [(p["tags"] or ["not stated"])[0] for p in products],
        "Colors": [option(p, "Color") for p in products],
        "Materials": [option(p, "Material") for p in products],
        "Sizes per product": [len(p["variants"]) for p in products],
    }.items():
        print(f"{name}: " + ", ".join(f"{k} {n}" for k, n in Counter(values).most_common()))
    pairs = list(zip(described, products, strict=True))
    for (abo, text), p in random.Random(1).sample(pairs, min(20, len(pairs))):
        details = [p["productType"], option(p, "Color"), option(p, "Material"), *p["tags"]]
        print(f"\n{p['title']}\n    {' / '.join(details)} | AED {p['variants'][0]['price']}")
        print(f"    {text['description']}\n    seller: {abo['title'][:110]}")
        if len(p["variants"]) > 1:
            print(f"    sizes: {option(p, 'Size')}")


def option(product: dict, name: str) -> str:
    options = {o["name"]: [v["name"] for v in o["values"]] for o in product["productOptions"]}
    return ", ".join(options.get(name, [])) or "not stated"


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--preview", action="store_true")
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    texts = saved()
    pairs = [(abo, texts[abo["abo_id"]]) for abo in selected() if abo["abo_id"] in texts]
    left_out = [text["title"] for abo, text in pairs if misfiled(abo, text)]
    pairs = [(abo, text) for abo, text in pairs if not misfiled(abo, text)]
    print(f"{len(left_out)} left out, not a necklace, bracelet or anklet")
    if args.preview:
        print("".join(f"    {title}\n" for title in left_out))
        preview(pairs)
    else:
        asyncio.run(load(pairs, args.limit))
