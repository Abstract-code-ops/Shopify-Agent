"""Add clothes to the store from two open catalogs.

    uv run python -m pipelines.clothes --preview    # no changes: shows how products come out
    uv run python -m pipelines.clothes --limit 20   # a small first load
    uv run python -m pipelines.clothes              # the rest
    uv run python -m pipelines.ingest               # then make them searchable

- Livostyle: women's clothes, shoes and accessories, MIT licence, credited in the README.
  github.com/arturayupov/womens-fashion-catalog-open-data
- Shopify's theme demo data: women's and men's designer clothes. Its README says the
  images are for private use only, so these products get handles starting with "demo-"
  and `python -m pipelines.remove_demo` takes them out before the app is shared.
  github.com/shopifypartners/shopify-product-csvs-and-images

Swimwear and underwear are left out, and so is anything without a photo that loads.
Each product left out is listed with the reason in data/clothes/skipped.csv. Prices are
converted from US dollars to dirhams; stock is made up, the same way every time.
"""

import argparse
import asyncio
import csv
import html
import json
import random
import re
from collections import Counter
from pathlib import Path

import httpx

from pipelines.load_store import MAX_PHOTOS, create_all, location

DATA = Path("data/clothes")
SOURCES = {
    "livostyle.json": "https://raw.githubusercontent.com/arturayupov/"
    "womens-fashion-catalog-open-data/main/data/products.json",
    "demo.csv": "https://raw.githubusercontent.com/shopifypartners/"
    "shopify-product-csvs-and-images/master/csv-files/fashion.csv",
}
AED_PER_USD = 3.6725
LEFT_OUT = re.compile(
    r"swim|bikini|lingerie|underwear|undergarment|brief|bra\b|bralette|wig|keychain|body jewelry|"
    r"toiletr|home|candle",
    re.IGNORECASE,
)
# Livostyle's descriptions run their sections together: "...fabric. Fit & sizing Designed..."
SECTIONS = ("Why you'll reach for it", "Fabric & care", "Fit & sizing", "Wear it with")
SIZE_TABLE = re.compile(r"(?<=[.!?]) Size (?:(?! Wear it with).)*")
DETAILS = {"material": "Material", "fit": "Fit", "style": "Style", "season": "Season"}
PHOTO_CHECKS = 20  # at the same time
# One name for each type, so that a filter on "Dress" finds every dress. The first that fits wins.
TYPES = {
    name: re.compile(words, re.IGNORECASE)
    for name, words in {
        "Loungewear": r"lounge|pajama|night|robe|sleep|blanket",
        "Boots": r"\bboots?\b",
        "Sandals": r"sandal",
        "Sneakers": r"sneaker",
        "Loafers": r"loafer",
        "Heels": r"\bheels?\b|pumps?\b|wedge",
        "Flats": r"\bflats\b",
        "Jewelry set": r"ring and necklace|jewelry set",
        "Earrings": r"earring",
        "Bracelet": r"bracelet",
        "Necklace": r"necklace",
        "Belt": r"\bbelts?\b",
        "Ring": r"\brings?\b",
        "Sunglasses": r"sunglasses",
        "Hat": r"\b(hats?|caps?|beanies?|visor)\b|earmuff",
        "Scarf": r"scar(f|ves)",
        "Socks": r"socks?\b|stocking|leg warmer",
        "Bag": r"bags?\b|clutch",
        "Accessories": r"brooch|glove|headband|scrunch",
        "Matching set": r"\bset\b|track ?suit|sweatsuit|two-piece",
        "Bodysuit": r"bodysuit",
        "Romper": r"romper",
        "Jumpsuit": r"jumpsuit",
        "Overalls": r"overall",
        "Dress": r"\bdress(es)?\b",
        "Skirt": r"skirt|skort",
        "Shorts": r"shorts",
        "Jeans": r"\bjeans?\b|^denim$",
        "Leggings": r"legging|yoga pants",
        "Pants": r"pants?\b|trouser|jogger",
        "Vest": r"\bvests?\b",
        "Coats & jackets": r"jacket|coat|shacket|blazer|bomber|windbreaker|kimono|poncho",
        "Knitwear": r"sweater|cardigan|knitwear|knits|turtleneck|\bwrap\b",
        "Hoodie": r"hoodie",
        "Sweatshirt": r"sweatshirt",
        "T-shirt": r"t-shirt|\btee\b",
        "Tank top": r"\btank|\bcami|sleeveless top|halter",
        "Blouse": r"blouse",
        "Shirt": r"shirt|button.up",
        "Top": r"(?<!low )(?<!high )\btops?\b|tunic",
    }.items()
}


def download() -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    for name, url in SOURCES.items():
        if not (DATA / name).exists():
            print(f"Downloading {name}")
            response = httpx.get(url, timeout=120, follow_redirects=True)
            response.raise_for_status()
            (DATA / name).write_bytes(response.content)


def aed(usd: float) -> str:
    return f"{round(usd * AED_PER_USD)}.00"


def one_type(kind: str, title: str) -> str:
    """The type's one name. When the type says too little ("Shoes", "Denim"), the title decides."""
    for text in (kind, title):
        for name, words in TYPES.items():
            if words.search(text):
                return name
    return kind or "Clothing"


def product(
    handle: str,
    title: str,
    description: str,
    vendor: str,
    kind: str,
    shoppers: list[str],
    photos: list[str],
    variants: list[tuple[dict[str, str], str, bool]],
    location_id: str,
) -> dict:
    """`variants`: (options, price in US dollars, in stock) for each size and color."""
    made_up = random.Random(handle)
    names = list(dict.fromkeys(name for options, _, _ in variants for name in options))
    return {
        "handle": handle,
        "title": title[:255],
        "descriptionHtml": "".join(
            f"<p>{html.escape(part)}</p>" for part in description.split("\n\n")
        ),
        "vendor": vendor,
        "productType": one_type(kind, title),
        "tags": shoppers,
        "status": "ACTIVE",
        "files": [
            {"originalSource": url, "contentType": "IMAGE", "alt": title}
            for url in photos[:MAX_PHOTOS]
        ],
        "productOptions": [
            {
                "name": name,
                "values": [{"name": v} for v in dict.fromkeys(o[name] for o, _, _ in variants)],
            }
            for name in names
        ],
        "variants": [
            {
                "price": aed(usd),
                "optionValues": [{"optionName": k, "name": v} for k, v in options.items()],
                "inventoryItem": {"tracked": True},
                "inventoryQuantities": [
                    {
                        "locationId": location_id,
                        "name": "available",
                        "quantity": made_up.randint(1, 12) if in_stock else 0,
                    }
                ],
            }
            for options, usd, in_stock in variants
        ],
    }


def livostyle(item: dict, location_id: str) -> dict | str:
    """The product, or why it is left out."""
    path = (item.get("category") or {}).get("full_path") or ""
    if LEFT_OUT.search(f"{path} {item['product_type']}"):
        return "swimwear or underwear"
    variants = [
        ({k: v for k, v in x["options"].items() if v}, x["price_usd"], x["in_stock"])
        for x in item["variants"]
    ]
    if not any(in_stock for _, _, in_stock in variants):
        return "sold out"
    text = SIZE_TABLE.sub("", item["description"])
    for section in SECTIONS:
        text = text.replace(f" {section} ", f"\n\n{section}: ")
    facts = item.get("metafields") or {}
    details = ", ".join(f"{name}: {facts[key]}" for key, name in DETAILS.items() if facts.get(key))
    return product(
        handle=f"livo-{item['handle']}",
        title=item["title"],
        description=text + (f"\n\n{details}." if details else ""),
        vendor="Livostyle",
        kind=item["product_type"],
        shoppers=["Women"],
        photos=[image["url"] for image in item["images"]],
        variants=variants,
        location_id=location_id,
    )


def demo_rows(rows: list[dict]) -> dict[str, list[dict]]:
    """The CSV gives one line per variant or extra photo; the first line has the product."""
    grouped: dict[str, list[dict]] = {}
    for row in rows:
        grouped.setdefault(row["Handle"], []).append(row)
    return grouped


def plain(body: str) -> str:
    """The demo descriptions link to the shop they came from: those sentences go."""
    parts = re.findall(r"<p[^>]*>(.*?)</p>", body, re.DOTALL) or [body]
    texts = [html.unescape(re.sub(r"<[^>]+>", " ", p)) for p in parts]
    texts = [" ".join(t.split()) for t in texts]
    gone = ("demonstration store", "Shop our collection", "Also available", "Also Available")
    return "\n\n".join(t for t in texts if t and not any(g in t for g in gone))


def demo(rows: list[dict], location_id: str) -> dict | str:
    """The product, or why it is left out."""
    first = rows[0]
    if LEFT_OUT.search(first["Type"]) or any(
        "Scent" in first[f"Option{i} Name"] for i in (1, 2, 3)
    ):
        return "swimwear, underwear or not clothing"
    words = first["Type"].lower().replace("womens", "women's").replace("mens", "men's")
    kind = re.sub(r"^(women's|men's|unisex)\s*", "", words).strip().capitalize() or "Clothing"
    shopper = words.split(" ")[0] if words.startswith(("women", "men", "unisex")) else ""
    gender = first["Google Shopping / Gender"]
    if shopper.startswith("unisex") or gender == "unisex":
        shoppers = ["Women", "Men"]
    elif shopper.startswith("men") or gender == "male":
        shoppers = ["Men"]
    else:
        shoppers = ["Women"]
    names = [first[f"Option{i} Name"].strip().title() for i in (1, 2, 3)]
    variants, seen = [], set()
    for row in rows:
        if not row["Variant Price"]:
            continue
        options = {
            name: row[f"Option{i} Value"].strip()
            for i, name in enumerate(names, 1)
            if name and name != "Title" and row[f"Option{i} Value"].strip()
        }
        key = tuple(options.items())
        if key not in seen:
            seen.add(key)
            variants.append((options, float(row["Variant Price"]), True))
    photos = list(dict.fromkeys(r[c] for r in rows for c in ("Image Src", "Variant Image") if r[c]))
    if not variants or not photos:
        return "no sizes or no photo"
    return product(
        handle=f"demo-{first['Handle']}",
        title=first["Title"],
        description=plain(first["Body (HTML)"]),
        vendor=first["Vendor"] or "Unbranded",
        kind=kind,
        shoppers=shoppers,
        photos=photos,
        variants=variants,
        location_id=location_id,
    )


def build_all(location_id: str) -> tuple[list[dict], list[tuple[str, str, str]]]:
    """The products, and (handle, title, reason) for each one left out."""
    items = json.loads((DATA / "livostyle.json").read_text())
    with open(DATA / "demo.csv", encoding="utf-8") as f:
        grouped = demo_rows(list(csv.DictReader(f)))
    built = [(f"livo-{i['handle']}", i["title"], livostyle(i, location_id)) for i in items]
    built += [
        (f"demo-{h}", rows[0]["Title"], demo(rows, location_id)) for h, rows in grouped.items()
    ]
    products = [p for _, _, p in built if isinstance(p, dict)]
    skipped = [(handle, title, p) for handle, title, p in built if isinstance(p, str)]
    return products, skipped


async def keep_working_photos(products: list[dict]) -> list[dict]:
    """Drop photos that don't load; a product with none left is left out. Returns those."""
    slots = asyncio.Semaphore(PHOTO_CHECKS)

    async def loads(client: httpx.AsyncClient, url: str) -> bool:
        async with slots:
            for wait in (1, 5, 0):  # a busy server or a lost connection is not a dead photo
                try:
                    r = await client.head(url, follow_redirects=True, timeout=20)
                    if r.status_code != 429 and r.status_code < 500:
                        kind = r.headers.get("content-type", "")
                        return r.status_code == 200 and kind.startswith("image/")
                except httpx.TransportError:
                    pass
                await asyncio.sleep(wait)
        return False

    async with httpx.AsyncClient() as client:
        urls = list({f["originalSource"] for p in products for f in p["files"]})
        working = dict(
            zip(urls, await asyncio.gather(*(loads(client, u) for u in urls)), strict=True)
        )
    for p in products:
        p["files"] = [f for f in p["files"] if working[f["originalSource"]]]
    return [p for p in products if not p["files"]]


def write_skipped(skipped: list[tuple[str, str, str]]) -> None:
    with open(DATA / "skipped.csv", "w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows([("handle", "title", "reason"), *skipped])
    reasons = Counter(reason for _, _, reason in skipped).most_common()
    why = "; ".join(f"{reason} {n}" for reason, n in reasons)
    print(f"Result: {len(skipped)} skipped, listed in {DATA / 'skipped.csv'} ({why})")


def preview(products: list[dict]) -> None:
    for source in ("livo-", "demo-"):
        some = [p for p in products if p["handle"].startswith(source)]
        print(f"\n{source}: {len(some)} products")
        print(
            "  For: "
            + ", ".join(f"{k} {n}" for k, n in Counter("/".join(p["tags"]) for p in some).items())
        )
        kinds = Counter(p["productType"] for p in some).most_common(25)
        print("  Types: " + ", ".join(f"{k} {n}" for k, n in kinds))
    for p in random.Random(1).sample(products, min(8, len(products))):
        prices = sorted({float(v["price"]) for v in p["variants"]})
        options = {o["name"]: len(o["values"]) for o in p["productOptions"]}
        print(f"\n{p['title']} | {p['vendor']} | {p['productType']} | {'/'.join(p['tags'])}")
        print(f"    AED {prices[0]:.0f}-{prices[-1]:.0f} | {options} | {len(p['files'])} photos")
        print(f"    {re.sub(r'<[^>]+>', ' ', p['descriptionHtml'])[:300]}")


async def main(limit: int | None) -> None:
    products, skipped = build_all(await location())
    if limit:  # a mix of both catalogs, and photos are checked only for these
        products = random.Random(1).sample(products, min(limit, len(products)))
    no_photo = await keep_working_photos(products)
    skipped += [(p["handle"], p["title"], "no photo loads") for p in no_photo]
    write_skipped(skipped)
    await create_all([p for p in products if p["files"]], limit)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--preview", action="store_true")
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    download()
    if args.preview:  # photos are checked only by a real run
        products, skipped = build_all("location")
        write_skipped(skipped)
        preview(products)
    else:
        asyncio.run(main(args.limit))
