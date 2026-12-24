"""Create the selected ABO products in the Shopify store.

    uv run python -m pipelines.load_store --preview    # no changes: shows how products come out
    uv run python -m pipelines.load_store --limit 20   # a small first load
    uv run python -m pipelines.load_store              # the rest

Products already in the store are skipped, so it can be stopped and run again.
ABO has no prices or stock: both are made up here, the same way every time.
"""

import argparse
import asyncio
import json
import random
import re
from collections import Counter
from html import escape
from pathlib import Path

from backend.shopify import ShopifyError, graphql

SELECTED = Path("data/abo/selected.jsonl")
MAX_PHOTOS = 4
PARALLEL = 4

# Read top to bottom, first match wins, so specific words come first.
# (product type, Shopify category, words in the title)
JEWELRY = [
    ("Anklet", "aa-6-1", "anklets?|ankle bracelets?"),
    ("Bracelet", "aa-6-3", "bracelets?|bangles?|cuffs?"),
    ("Necklace", "aa-6-8", ""),
]
SHOES = [
    ("Boots", "aa-8-3", r"\w*boots?|booties?"),
    ("Flats", "aa-8-9", "loafers?|moccasins?|ballerinas?"),
    ("Sandals", "aa-8-6", r"\w*sandals?|slides?|sliders?|flip[- ]?flops?"),
    ("Slippers", "aa-8-7", "slippers?"),
    ("Athletic shoes", "aa-8-1", "running|training|sports?|gym|hiking|athletic|football|tennis"),
    ("Sneakers", "aa-8-8", "sneakers?|trainers?|(low|high)[- ]?tops?"),
    ("Heels", "aa-8-10", r"heels?|heeled|pumps?|stilettos?|court shoes?"),
    (
        "Flats",
        "aa-8-9",
        "flats?|ballet|oxfords?|brogues?|derby|derbies|espadrilles?|mules?|slip[- ]?ons?",
    ),
    ("Shoes", "aa-8", ""),
]
COLORS = [
    ("Multicolor", "multi|multicolou?r(ed)?"),
    ("Rose gold", "rose[- ]gold"),
    ("Gold", "yellow[- ]gold|gold|golden"),
    ("Silver", "silver|platinum|rhodium|white[- ]gold"),
    ("Black", "black|noir|schwarz"),
    ("White", "white"),
    ("Grey", "gr[ae]y|charcoal|graphite|gunmetal"),
    ("Blue", "blue|navy|denim|indigo|cobalt|teal|turquoise|aqua"),
    ("Red", "red|burgundy|wine|bordeaux|maroon|oxblood"),
    ("Pink", "pink|rose|blush|fuchsia|coral"),
    ("Green", "green|olive|khaki|mint|emerald"),
    ("Purple", "purple|violet|lilac|lavender|plum|mauve"),
    ("Brown", "brown|tan|camel|cognac|chocolate|chestnut|taupe|bronze"),
    ("Beige", "beige|nude|cream|ivory|sand"),
    ("Yellow", "yellow|mustard"),
    ("Orange", "orange|rust"),
]
SHOE_MATERIALS = [
    ("Faux leather", "(faux|vegan|synthetic|pu|imitation)[- ]leather|leatherette"),
    ("Suede", "suede|nubuck"),
    ("Leather", "leather"),
    ("Canvas", "canvas|cotton|textile|fabric|denim"),
    ("Synthetic", "synthetic|polyester|nylon|mesh|polyurethane|rubber|pvc|eva|pu"),
]
# Silver first: "platinum plated sterling silver" is silver.
JEWELRY_MATERIALS = [
    ("Sterling silver", "sterling[- ]silver|925"),
    ("Gold plated", "gold[- ](plated|tone|filled|flashed)|vermeil"),
    ("Platinum", "platinum"),
    ("Gold", r"\d+k|gold"),
    ("Stainless steel", "stainless[- ]steel|titanium"),
    ("Silver", "silver"),
    ("Metal", "brass|metal|alloy|copper"),
]
# ABO describes the metal: "yellow" means yellow gold.
METAL_COLORS = {"Yellow": "Gold", "White": "Silver", "Pink": "Rose gold"}
SHOPPERS = [
    ("Kids", "kids?|boys?|girls?|toddlers?|bab(y|ies)|infants?|child(ren)?('?s)?"),
    ("Women", "wom[ae]n'?s?|lad(y|ies)'?s?"),
    ("Men", "m[ae]n'?s?"),
]


def first_match(table: list[tuple], text: str) -> tuple | None:
    return next((row for row in table if re.search(rf"\b({row[-1]})\b", text, re.I)), None)


def main_color(text: str) -> str | None:
    """The color named first: "Navy/White" is blue."""
    found = [
        (m.start(), i)
        for i, (_, w) in enumerate(COLORS)
        if (m := re.search(rf"\b({w})\b", text, re.I))
    ]
    return COLORS[min(found)[1]][0] if found else None


def build_product(abo: dict, location_id: str) -> dict:
    title = abo["title"][:255]
    is_shoe = abo["product_type"] == "SHOES"
    product_type, category, _ = first_match(SHOES if is_shoe else JEWELRY, title)
    color = main_color(f"{abo['color']} {title}")
    materials = SHOE_MATERIALS if is_shoe else JEWELRY_MATERIALS
    material = first_match(materials, f"{abo['material']} {title}")
    options = {
        "Color": color if is_shoe else METAL_COLORS.get(color, color),
        "Material": material[0] if material else None,
    }
    # A product without options still needs Shopify's placeholder.
    options = {k: v for k, v in options.items() if v} or {"Title": "Default Title"}
    shopper = first_match(SHOPPERS, title)

    made_up = random.Random(abo["abo_id"])
    precious = options.get("Material") in ("Gold", "Platinum") or "diamond" in title.lower()
    low, high = (150, 600) if is_shoe else (900, 4000) if precious else (90, 500)

    return {
        "handle": f"abo-{abo['abo_id'].lower()}",
        "title": title,
        "descriptionHtml": "<ul>"
        + "".join(f"<li>{escape(b)}</li>" for b in abo["bullets"])
        + "</ul>",
        "vendor": abo["brand"] or "Unbranded",
        "productType": product_type,
        "category": f"gid://shopify/TaxonomyCategory/{category}",
        "tags": [shopper[0]] if shopper else [],
        "status": "ACTIVE",
        "files": [
            {"originalSource": url, "contentType": "IMAGE", "alt": title}
            for url in abo["images"][:MAX_PHOTOS]
        ],
        "productOptions": [{"name": k, "values": [{"name": v}]} for k, v in options.items()],
        "variants": [
            {
                "sku": abo["abo_id"],
                "price": str(made_up.randrange(low, high, 5)),
                "optionValues": [{"optionName": k, "name": v} for k, v in options.items()],
                "inventoryItem": {"tracked": True},
                "inventoryQuantities": [
                    {
                        "locationId": location_id,
                        "name": "available",
                        "quantity": made_up.randint(1, 40),
                    }
                ],
            }
        ],
    }


HANDLES = """
query ($cursor: String) {
  products(first: 250, after: $cursor) {
    nodes { handle }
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


async def existing_handles() -> set[str]:
    handles, cursor, more = set(), None, True
    while more:
        page = (await graphql(HANDLES, cursor=cursor))["products"]
        handles |= {p["handle"] for p in page["nodes"]}
        cursor, more = page["pageInfo"]["endCursor"], page["pageInfo"]["hasNextPage"]
    return handles


async def load(selected: list[dict], limit: int | None) -> None:
    locations = await graphql("{ locations(first: 1) { nodes { id } } }")
    location_id = locations["locations"]["nodes"][0]["id"]
    done = await existing_handles()
    products = [build_product(abo, location_id) for abo in selected]
    todo = [p for p in products if p["handle"] not in done][:limit]
    print(f"{len(products)} selected, creating {len(todo)}")

    slots = asyncio.Semaphore(PARALLEL)
    results = Counter()

    async def create(product: dict) -> None:
        async with slots:
            try:
                result = await graphql(CREATE, handle=product["handle"], input=product)
                errors = result["productSet"]["userErrors"]
            except ShopifyError as error:
                errors = error
        results["failed" if errors else "created"] += 1
        if errors:
            print(f"{product['handle']}: {errors}")
        if results.total() % 50 == 0:
            print(f"{results.total()} of {len(todo)}")

    await asyncio.gather(*(create(p) for p in todo))
    print(dict(results))


def preview(selected: list[dict]) -> None:
    products = [build_product(abo, "location") for abo in selected]
    for name, values in {
        "Types": [p["productType"] for p in products],
        "For": [(p["tags"] or ["not stated"])[0] for p in products],
        "Colors": [o for p in products for o in option(p, "Color")],
        "Materials": [o for p in products for o in option(p, "Material")],
    }.items():
        print(f"{name}: " + ", ".join(f"{k} {n}" for k, n in Counter(values).most_common()))
    show("Examples", products)
    show("Shoes of no known type", [p for p in products if p["productType"] == "Shoes"])
    show("No color found", [p for p in products if option(p, "Color") == ["not stated"]])


def show(heading: str, products: list[dict]) -> None:
    print(f"\n── {heading} ({len(products)})")
    for p in random.Random(1).sample(products, min(20, len(products))):
        details = [p["productType"], *option(p, "Color"), *option(p, "Material"), *p["tags"]]
        price = p["variants"][0]["price"]
        print(f"{' / '.join(details)} | AED {price} | {p['vendor']} | {p['title'][:90]}")


def option(product: dict, name: str) -> list[str]:
    values = [o["values"][0]["name"] for o in product["productOptions"] if o["name"] == name]
    return values or ["not stated"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--preview", action="store_true")
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    abo_products = [json.loads(line) for line in SELECTED.read_text().splitlines()]
    if args.preview:
        preview(abo_products)
    else:
        asyncio.run(load(abo_products, args.limit))
