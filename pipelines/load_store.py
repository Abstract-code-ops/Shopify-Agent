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

# Read top to bottom, first match wins, so specific words come first. The last row is
# for products that match nothing.
# (product type, Shopify category, words in the title)
JEWELRY = [
    ("Anklet", "aa-6-1", "anklets?|ankle bracelets?"),
    ("Bracelet", "aa-6-3", "bracelets?|bangles?|cuffs?"),
    ("Necklace", "aa-6-8", "necklaces?|pendants?|chains?|chokers?|lockets?"),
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
    ("Gold", r"\d+k|k\d+|gold"),
    ("Stainless steel", "stainless[- ]steel|titanium"),
    ("Silver", "silver"),
    ("Metal", "brass|metal|alloy|copper"),
]
# For jewelry ABO often says just "yellow" or "white". What it is comes from the title,
# or else the description. Nothing there (a white pearl): the plain color stays.
YELLOW = [("Yellow gold", "gold")]
WHITE = [("White gold", "white[- ]gold"), ("Silver", "silver|platinum|rhodium|steel")]
METAL_COLORS = {
    "Yellow": YELLOW,
    "Gold": YELLOW,
    "White": WHITE,
    "Silver": WHITE,
    "Pink": [("Rose gold", "(rose|pink)[- ]gold")],
}
# Words worth having in a title written from the description.
DETAILS = (
    "diamond|pearl|sapphire|ruby|emerald|garnet|topaz|amethyst|aquamarine|opal|tourmaline"
    "|peridot|citrine|morganite|zirconia|crystal|heart|cross|star|moon|flower|butterfly|initial"
)
PLAIN = ("Yellow", "White", "Pink")
SHOPPERS = [
    ("Kids", "kids?|boys?|girls?|toddlers?|bab(y|ies)|infants?|child(ren)?('?s)?"),
    ("Women", "wom[ae]n'?s?|lad(y|ies)'?s?"),
    ("Men", "m[ae]n'?s?"),
]


def first_match(table: list[tuple], *texts: str) -> tuple | None:
    """Looks through the first text, and only then through the next."""
    for text in texts:
        for row in table:
            if row[-1] and re.search(rf"\b({row[-1]})\b", text, re.I):
                return row
    return None


def main_color(*texts: str) -> str | None:
    """The color named first: "Navy/White" is blue."""
    for text in texts:
        found = [
            (m.start(), i)
            for i, (_, words) in enumerate(COLORS)
            if (m := re.search(rf"\b({words})\b", text, re.I))
        ]
        if found:
            return COLORS[min(found)[1]][0]
    return None


def jewelry_color(*texts: str) -> str | None:
    color = main_color(*texts)
    metal = first_match(METAL_COLORS.get(color, []), *texts)
    return metal[0] if metal else color


def write_title(abo: dict, about: list[str | None], description: str) -> str:
    """For Japanese listings, whose own title is unreadable."""
    details = re.findall(rf"\b({DETAILS})s?\b", description.lower())
    words = [abo["brand"], *about[:-1], *list(dict.fromkeys(details))[:2], about[-1]]
    return " ".join(w if w == abo["brand"] else w.capitalize() for w in words if w)


def build_product(abo: dict, location_id: str) -> dict:
    is_shoe = abo["product_type"] == "SHOES"
    title, description = abo["title"], " ".join(abo["description"])
    # Without this, "Heel type: flat" would make every flat shoe a heel.
    hints = re.sub(r"\bheel[ -](type|height|shape|style)", "", description, flags=re.I)
    department = abo["category"].split("/")[-1]

    types = SHOES if is_shoe else JEWELRY
    product_type, category, _ = first_match(types, title, department, hints) or types[-1]
    if is_shoe:
        color = main_color(f"{abo['color']} {title}", description)
        material = first_match(SHOE_MATERIALS, f"{abo['material']} {title}", description)
        shopper = first_match(SHOPPERS, title, abo["category"], description)
    else:
        color = jewelry_color(f"{abo['color']} {title}", description)
        material = first_match(JEWELRY_MATERIALS, f"{abo['material']} {title}", description)
        shopper = first_match(SHOPPERS, title)  # "for women who love..." says little
    material, shopper = material and material[0], shopper and shopper[0]

    if not title:
        about = [shopper, color, product_type] if is_shoe else [material, product_type]
        title = write_title(abo, about, description)
    title = title[:255]

    made_up = random.Random(abo["abo_id"])
    precious = material in ("Gold", "Platinum") or "diamond" in title.lower()
    low, high = (150, 600) if is_shoe else (900, 4000) if precious else (90, 500)
    price = str(made_up.randrange(low, high, 5))

    options = {k: v for k, v in {"Color": color, "Material": material}.items() if v}
    sizes = abo["sizes"]
    if not options and not sizes:
        options = {"Title": "Default Title"}  # Shopify wants at least one option
    listings = [({"Size": s["size"]}, s["abo_id"]) for s in sizes] or [({}, abo["abo_id"])]

    return {
        "handle": f"abo-{abo['abo_id'].lower()}",
        "title": title,
        "descriptionHtml": "".join(f"<p>{escape(p)}</p>" for p in abo["description"]),
        "vendor": abo["brand"] or "Unbranded",
        "productType": product_type,
        "category": f"gid://shopify/TaxonomyCategory/{category}",
        "tags": [shopper] if shopper else [],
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
        "Colors": [option(p, "Color") for p in products],
        "Materials": [option(p, "Material") for p in products],
        "Shoes with several sizes": [len(p["variants"]) for p in products if p["variants"][1:]],
    }.items():
        print(f"{name}: " + ", ".join(f"{k} {n}" for k, n in Counter(values).most_common()))

    jewelry = [p for a, p in zip(selected, products, strict=True) if a["product_type"] != "SHOES"]
    show("Shoes", [p for p in products if p not in jewelry])
    show("Jewelry", jewelry)
    show("Still just yellow, white or pink", [p for p in jewelry if option(p, "Color") in PLAIN])
    show(
        "Title written from the description",
        [p for a, p in zip(selected, products, strict=True) if not a["title"]],
        description=True,
    )
    show("Shoes of no known type", [p for p in products if p["productType"] == "Shoes"])
    show("No color found", [p for p in products if option(p, "Color") == "not stated"])


def show(heading: str, products: list[dict], description: bool = False) -> None:
    print(f"\n── {heading} ({len(products)})")
    for p in random.Random(1).sample(products, min(12, len(products))):
        details = [p["productType"], option(p, "Color"), option(p, "Material"), *p["tags"]]
        price = p["variants"][0]["price"]
        print(f"{' / '.join(details)} | AED {price} | {p['vendor']} | {p['title'][:90]}")
        if len(p["variants"]) > 1:
            print(f"    sizes: {option(p, 'Size')}")
        if description:
            print(f"    from: {re.sub('<[^>]+>', ' ', p['descriptionHtml']).strip()[:160]}")


def option(product: dict, name: str) -> str:
    options = {o["name"]: [v["name"] for v in o["values"]] for o in product["productOptions"]}
    return ", ".join(options.get(name, [])) or "not stated"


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
