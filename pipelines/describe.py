"""Write each product's title, description and labels with Gemini, from its photos and ABO's text.

    uv run python -m pipelines.describe --compare   # 20 products, three setups, one page to judge
    uv run python -m pipelines.describe --limit 30  # the first 30
    uv run python -m pipelines.describe             # the rest

Every answer is saved as it arrives, in data/abo/described.jsonl, so nothing is
paid for twice and a run that hits the daily limit carries on the next day.
"""

import argparse
import asyncio
import json
import random
import re
from base64 import b64encode
from collections import Counter
from html import escape
from io import BytesIO
from pathlib import Path
from typing import Literal

import httpx
from PIL import Image
from pydantic import BaseModel, Field
from pydantic_ai import Agent, BinaryContent, ModelHTTPError, NativeOutput
from pydantic_ai.models import Model
from pydantic_ai.models.google import GoogleModel
from pydantic_ai.providers.google import GoogleProvider
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from backend.config import settings
from backend.vectors import gemini

DATA = Path("data/abo")
SELECTED = DATA / "selected.jsonl"
DESCRIBED = DATA / "described.jsonl"
PARALLEL = 4

LITE = settings.chat_model.removeprefix("google:")
PHOTOS = 3
# (model, photos per product)
COMPARE = [(LITE, 1), ("gemini-3.8-flash", 1), ("gemini-3.8-flash", 3)]

# Each product is written on its own, so nothing stops 3,000 texts from starting alike.
# Every product therefore gets one of these ways in.
OPENINGS = [
    "Open on one small detail someone would only notice up close, then step back.",
    "Open in the middle of a moment when it is being worn. Be specific about place and hour.",
    "Open with its outline or shape, and what that shape reminds you of.",
    "Open with color and light: how it catches, holds or swallows it.",
    "Open with the person who would pick this one over the others, without saying 'for those who'.",
    "Open with a contrast you can see in it: heavy and light, plain and loud, old and new.",
    "Open with how it would feel or move when worn: weight, swing, step, sound.",
    "Open with a very short sentence of two to five words. Let the next one explain it.",
    "Open with what the rest of the outfit is, and what this changes about it.",
    "Open with the mood of the photo, as if describing the first frame of a film.",
]


class Description(BaseModel):
    # The order matters: the model fills these in one after the other, so it looks and
    # thinks before it writes.
    look: str = Field(description="First, from the photos alone: what is there, in plain words")
    conveys: str = Field(description="The feeling or character it gives, and which detail does it")
    facts: str = Field(description="Then, from the seller's text alone: facts worth telling")
    description: str = Field(description="Now the product text, 50 to 90 words")
    title: str = Field(description="5 to 10 plain words: brand, what it is, what sets it apart")
    brand: str = Field(description="In Latin letters; empty if not given")
    product_type: Literal[
        "Necklace", "Bracelet", "Anklet",
        "Boots", "Sandals", "Slippers", "Athletic shoes", "Sneakers", "Heels", "Flats", "Shoes",
    ]  # fmt: skip
    color: Literal[
        "Yellow gold", "White gold", "Rose gold", "Gold", "Silver", "Black", "White", "Grey",
        "Blue", "Red", "Pink", "Green", "Purple", "Brown", "Beige", "Yellow", "Orange",
        "Multicolor",
    ]  # fmt: skip
    material: Literal[
        "Gold", "Gold plated", "Platinum", "Sterling silver", "Stainless steel", "Other metal",
        "Leather", "Faux leather", "Suede", "Canvas", "Synthetic", "Other", "Not stated",
    ]  # fmt: skip
    shopper: Literal["Women", "Men", "Kids", "Not stated"]


agent = Agent(
    output_type=NativeOutput(Description),
    model_settings={"thinking": False, "temperature": 1.0},
    instructions="""\
You write product texts for an online store: short pieces someone enjoys reading, each with its own
voice. You get photos of one product, the seller's text (which may be messy, in another language,
or Japanese spelled in Latin letters) and a way to open.

Work in this order. Look at the photos. Decide what the product conveys and which visible detail
does it. Only then read the seller's text for facts. Then write, building everything around that
one idea rather than listing features.

How to write
- Follow the given opening. Never open with the brand, the product's name, "This" or "These".
- Prefer one exact image to three adjectives. Vary sentence length. Leave the reader with a
  picture, not a summary.
- Somewhere in the text, say plainly what it is and its color, so it can be found by search.
- Weave facts into sentences. No lists, and no closing line that sells.
- These words are worn out, don't use them: elevate, effortless, timeless, versatile, sleek,
  stunning, perfect, must-have, statement, sophisticated, elegant, "adds a touch of",
  "whether you're", "from day to night", "any outfit", "every step".

What must stay true
- You may imagine a scene around the product. You may not invent anything about the product
  itself: no history, maker's story, handwork, comfort or quality claims.
- Material, gold purity, plating, gemstones and waterproofing come only from the seller's text. If
  it doesn't say, leave them out and answer "Not stated".
- When text and photo disagree on color, trust the photo.
- No sizes, model codes, prices or care advice.

Color of jewelry: "Yellow gold", "White gold" and "Rose gold" only when the text says gold or gold
plated. Otherwise use Silver or Gold for how it looks.
Shopper: from the text, or for shoes also from a clearly men's, women's or children's design.""",
)


def google(model: str) -> GoogleModel:
    return GoogleModel(model, provider=GoogleProvider(client=gemini))


def photo_client() -> httpx.AsyncClient:
    # A few connections at a time: Cloud Shell's name lookup fails when flooded.
    return httpx.AsyncClient(timeout=60, limits=httpx.Limits(max_connections=6))


@retry(
    retry=retry_if_exception_type(httpx.TransportError),
    wait=wait_exponential(max=20),
    stop=stop_after_attempt(5),
    reraise=True,
)
async def fetch_photo(http: httpx.AsyncClient, url: str) -> bytes:
    response = await http.get(url)
    response.raise_for_status()
    image = Image.open(BytesIO(response.content)).convert("RGB")
    image.thumbnail((768, 768))
    small = BytesIO()
    image.save(small, "JPEG", quality=85)
    return small.getvalue()


class DailyLimitReached(Exception):
    pass


async def describe(abo: dict, photos: list[bytes], model: Model) -> tuple[Description, float]:
    """The description and what it cost in US dollars."""
    fields = ("title", "brand", "color", "material", "category", "description")
    text = {f: abo[f] for f in fields if abo[f]}
    detail = {"media_resolution": {"level": "MEDIA_RESOLUTION_MEDIUM"}}
    images = [BinaryContent(p, media_type="image/jpeg", vendor_metadata=detail) for p in photos]
    opening = random.Random(abo["abo_id"]).choice(OPENINGS)
    seller = f"Seller's text: {json.dumps(text, ensure_ascii=False)}"
    prompt = ["Photos:", *images, seller, f"Way to open: {opening}"]
    while True:
        try:
            result = await agent.run(prompt, model=model)
            break
        except ModelHTTPError as error:
            if error.status_code != 429:
                raise
            if "PerDay" in str(error.body):
                raise DailyLimitReached from error
            wait = error.retry_after or 30
            print(f"Gemini's limit per minute is reached, waiting {wait:.0f} seconds")
            await asyncio.sleep(wait)
    try:
        cost = sum(r.cost().total_price for r in result.all_messages() if r.kind == "response")
    except LookupError:  # a model newer than the price list
        cost = 0
    return result.output, float(cost)


def saved() -> dict[str, dict]:
    if not DESCRIBED.exists():
        return {}
    rows = [json.loads(line) for line in DESCRIBED.read_text().splitlines()]
    return {row["abo_id"]: row for row in rows}


async def run(selected: list[dict], limit: int | None, model: str, photos: int) -> None:
    done = saved()
    todo = [abo for abo in selected if abo["abo_id"] not in done][:limit]
    print(f"{len(selected)} selected, {len(done)} already described, writing {len(todo)}")
    slots, spent, count, stop = asyncio.Semaphore(PARALLEL), 0.0, 0, ""

    async def one(abo: dict) -> None:
        nonlocal spent, count, stop
        async with slots:
            if stop:
                return
            try:
                images = await asyncio.gather(
                    *(fetch_photo(http, url) for url in abo["images"][:photos])
                )
                result, cost = await describe(abo, images, google(model))
            except DailyLimitReached:
                stop = "Gemini's daily limit is reached. Run this again tomorrow to carry on."
                return
            except Exception as error:  # one bad photo must not stop the other 2,999
                print(f"{abo['abo_id']}: {error!r}")
                return
        with DESCRIBED.open("a") as f:
            f.write(json.dumps({"abo_id": abo["abo_id"], **result.model_dump()}) + "\n")
        spent, count = spent + cost, count + 1
        if count % 50 == 0:
            print(f"{count} of {len(todo)}, ${spent:.2f} at paid prices")

    async with photo_client() as http:
        await asyncio.gather(*(one(abo) for abo in todo))
    print(f"{count} written, ${spent:.2f} at paid prices (free tier: $0). {stop}")


async def compare(selected: list[dict], number: int, setups: list[tuple[str, int]]) -> str:
    """A page with every setup's answer for the same products, names hidden until the end."""
    pick = random.Random(7)
    several = [abo for abo in selected if len(abo["images"]) > 1]
    shoes = [abo for abo in several if abo["product_type"] == "SHOES"]
    jewelry = [abo for abo in several if abo["product_type"] != "SHOES"]
    sample = pick.sample(shoes, min(number // 2, len(shoes)))
    sample += pick.sample(jewelry, min(number - len(sample), len(jewelry)))
    names = [f"{model}, {n} photo{'s' if n > 1 else ''}" for model, n in setups]
    slots, costs = asyncio.Semaphore(PARALLEL), [[] for _ in setups]
    texts: list[list[str]] = [[] for _ in setups]

    async def answer(abo: dict, photos: list[bytes], i: int) -> Description | str:
        model, n = setups[i]
        async with slots:
            try:
                result, cost = await describe(abo, photos[:n], google(model))
            except Exception as error:
                print(f"{names[i]}: {error!r}")
                return "No answer"
        costs[i].append(cost)
        texts[i].append(result.description)
        print(f"{sum(map(len, costs))} of {len(sample) * len(setups)} answers")
        return result

    async def product(abo: dict, row: int) -> str:
        try:
            photos = await asyncio.gather(*(fetch_photo(http, u) for u in abo["images"][:PHOTOS]))
        except Exception as error:
            print(f"{abo['abo_id']}: {error!r}")
            return ""
        answers = await asyncio.gather(*(answer(abo, photos, i) for i in range(len(setups))))
        cards = list(enumerate(answers))
        random.Random(row).shuffle(cards)
        images = "".join(
            f"<img src='data:image/jpeg;base64,{b64encode(p).decode()}'>" for p in photos
        )
        seller = escape(f"{abo['title']} — {' '.join(abo['description'])}")[:600]
        return (
            f"<section><div class=photos>{images}</div><details><summary>Seller's text</summary>"
            f"{seller}</details><div class=row>"
            + "".join(card(a, row, i) for i, a in cards)
            + f"<label class=tie><input type=radio name=p{row} value=-1> No difference</label>"
            "</div></section>"
        )

    async with photo_client() as http:
        sections = await asyncio.gather(*(product(abo, i) for i, abo in enumerate(sample)))
    for name, paid, written in zip(names, costs, texts, strict=True):
        each = sum(paid) / max(len(paid), 1)
        print(f"{name}: {len(paid)} answers, ${each * 3000:.2f} for 3,000 products")
        print(f"    used in several texts: {', '.join(repeated(written)) or 'nothing'}")
    return PAGE.replace("SECTIONS", "".join(sections)).replace("NAMES", json.dumps(names))


def repeated(texts: list[str]) -> list[str]:
    """Three-word phrases found in three texts or more: a sign that they sound alike."""
    counts = Counter()
    for text in texts:
        words = re.findall(r"[a-z']+", text.lower())
        counts.update({" ".join(words[i : i + 3]) for i in range(len(words) - 2)})
    return [f'"{phrase}" {n}x' for phrase, n in counts.most_common(8) if n >= 3]


def card(answer: Description | str, row: int, setup: int) -> str:
    if isinstance(answer, str):
        return f"<label class=card>{escape(answer)}</label>"
    title, about = escape(answer.title), escape(answer.description)
    labels = [answer.product_type, answer.color, answer.material, answer.shopper]
    return (
        f"<label class=card><input type=radio name=p{row} value={setup}> <b>{title}</b>"
        f"<p>{about}</p><small>{escape(' / '.join(labels))}</small></label>"
    )


PAGE = """<!doctype html><meta charset=utf-8><title>Which description is best?</title><style>
body{font:15px/1.5 system-ui;max-width:1200px;margin:auto;padding:1rem}
section{border-top:1px solid #ccc;padding:1rem 0}.photos img{height:190px;margin-right:8px}
.row{display:flex;gap:12px;flex-wrap:wrap;margin-top:8px}.tie{flex-basis:100%}
.card{flex:1;min-width:260px;border:1px solid #ccc;padding:12px;cursor:pointer}
.card:has(:checked){outline:3px solid #2457c5}small,summary{color:#666}
button{font:inherit;padding:.6rem 1.2rem}pre{font-size:1rem}</style>
<h1>Which description is best?</h1>
<p>Which one would you enjoy reading, and is everything in it true? Pick one per product.
The order is shuffled, and the names appear when you press the button at the end.</p>
SECTIONS<button>Show result</button><pre></pre><script>
const names = NAMES;
document.querySelector('button').onclick = () => {
  const picks = [...document.querySelectorAll('input:checked')].map(i => +i.value);
  const lines = names.map((n, i) => `${n}: ${picks.filter(p => p === i).length}`);
  lines.push(`No difference: ${picks.filter(p => p === -1).length}`);
  document.querySelector('pre').textContent = lines.join('\\n');
};</script>"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--compare", nargs="?", type=int, const=20, metavar="PRODUCTS")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--model", default=LITE)
    parser.add_argument("--photos", type=int, default=PHOTOS)
    args = parser.parse_args()
    abo_products = [json.loads(line) for line in SELECTED.read_text().splitlines()]
    if args.compare:
        page = asyncio.run(compare(abo_products, args.compare, COMPARE))
        (DATA / "compare.html").write_text(page)
        print(f"Written: {DATA / 'compare.html'}")
    else:
        asyncio.run(run(abo_products, args.limit, args.model, args.photos))
