"""Write each product's title, description and labels with Gemini, from its photo and ABO's text.

    uv run python -m pipelines.describe --limit 30  # a first mixed 30 to read
    uv run python -m pipelines.describe             # the rest

Every answer is saved as it arrives, in data/abo/described.jsonl, with what it
cost. Nothing is paid for twice, a stopped run carries on, and all runs together
stop at BUDGET. To write everything again, delete that file.
"""

import argparse
import asyncio
import json
import random
import re
from collections import Counter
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

MODEL = settings.chat_model.removeprefix("google:")
BUDGET = 4.0  # US dollars for all texts; leaves $1 of a $5 budget for embeddings and chat

# Each product is written on its own, so nothing stops 3,000 texts from starting alike.
# Every product therefore starts from a different kind of feature.
OPENINGS = [
    "the smallest detail worth noticing, such as a stitch, clasp, eyelet or edge",
    "its outline, and what that shape resembles",
    "two parts that contrast, and how they meet",
    "the surface: its texture, grain, weave or finish",
    "how it is put together: the closure, straps, links or panels, and what they do",
    "what sits lowest: the sole and heel, or the pendant and charm",
    "the color, named exactly, and where it changes or stops",
    "the feature that sets it apart, in a sentence of at most six words",
    "its proportions: what is wide, narrow, thick, fine, high or low",
    "the pattern or motif, and how it is arranged",
]

# Gemini slips these in even when told not to, so the editor below takes out the rest.
WORN_OUT = """elevate effortless timeless versatile sleek stunning perfect must-have statement
sophisticated elegant silhouette stride echo anchor clean crisp sturdy vibrant everyday daily catch
skin""".split()


class Description(BaseModel):
    # The order matters: the model fills these in one after the other, so it looks and
    # thinks before it writes.
    look: str = Field(description="First, from the photo alone: what is there, in plain words")
    standout: str = Field(description="The feature to build on, and an image that explains it")
    facts: str = Field(description="Then, from the seller's text alone: facts worth telling")
    description: str = Field(description="Now the product text, 45 to 75 words")
    title: str = Field(description="5 to 10 plain words: brand, what it is, what sets it apart")
    brand: str = Field(description="In Latin letters; empty if not given")
    product_type: Literal[
        "Necklace", "Bracelet", "Anklet",
        "Boots", "Sandals", "Slippers", "Athletic shoes", "Sneakers", "Heels", "Flats", "Loafers",
        "Dress shoes", "Shoes",
    ]  # fmt: skip
    color: Literal[
        "Yellow gold", "White gold", "Rose gold", "Gold", "Silver", "Black", "White", "Grey",
        "Blue", "Red", "Pink", "Green", "Purple", "Brown", "Beige", "Yellow", "Orange",
        "Multicolor",
    ]  # fmt: skip
    material: Literal[
        "Gold", "Gold plated", "Platinum", "Sterling silver", "Stainless steel", "Other metal",
        "Leather", "Faux leather", "Suede", "Canvas", "Fabric", "Synthetic", "Other", "Not stated",
    ]  # fmt: skip
    shopper: Literal["Women", "Men", "Kids", "Not stated"]


agent = Agent(
    output_type=NativeOutput(Description),
    model_settings={"thinking": False, "temperature": 1.0},
    instructions=f"""\
You write product texts for an online store. The voice is a professional copywriter's: precise about
the product, with enough imagination that each feature is a pleasure to read about. You get a photo
of one product, the seller's text (which may be messy, in another language, or Japanese spelled in
Latin letters) and a feature to start from.

Work in this order. Look at the photo. Choose the feature that stands out and an image that makes
it clear. Only then read the seller's text for facts. Then write.

How to write
- Imagination explains features. Compare a part to something, or say what it does to the look of
  the whole. The product or one of its parts is the subject of nearly every sentence.
- No scenes. No weather, season, time of day, street, room, journey or imagined person, and no
  "you" doing something. Start with the given feature, not with a mood.
- Every text has one image, two at most. "Like a ..." is only one way to make one: a well-chosen
  verb does the same. Say the rest exactly and simply, and cut what only praises the shape.
- By the second sentence it is clear what the product is and what color it has.
- Don't open with the brand, the product's name, "This" or "These". Weave facts into sentences.
  End on a feature, not on a wish, an outfit or a promise.
- Worn out, don't use: {", ".join(WORN_OUT)}.

The right amount, for a satchel
- Too dry: "Brown leather satchel with two brass buckles and a front pocket."
- Too much story: "Rain taps the window of the last tram as you reach for your satchel."
- Right: "Two brass buckles hold the flap down like a pair of paperweights. It drops almost to the
  base of this brown leather satchel, so the front reads as one unbroken sheet, and the pocket
  underneath shows only as a faint ridge."
Match that balance, not its words.

What must stay true
- An image may compare, never claim. Don't invent history, handwork, fit, comfort, sturdiness,
  quality or occasions to wear it.
- Material, gold purity, plating, gemstones and waterproofing come only from the seller's text. If
  it doesn't say, leave them out and answer "Not stated".
- Keep the words that say a thing is not the natural or solid one: created, lab-grown, simulated,
  artificial, faux, plated, filled, tone. A "created sapphire" is never just a sapphire.
- What the text doesn't name is described by its look: "a pink stone", never glass or a gem you
  guessed; a "wood-colored" heel, never a wooden one.
- When text and photo disagree on color, trust the photo.
- Don't count laces, stones or stitches. No shoe sizes, model codes, prices or care advice. A
  chain's length and a stone's size are welcome.

The labels
- Color of jewelry is the color of its metal, also when a colored stone leads; the stone's color
  goes in the title and description. "Yellow gold", "White gold" and "Rose gold" only when the text
  says gold or gold plated. Otherwise Silver or Gold for how it looks.
- Material of shoes is what the upper is made of. "Fabric" is denim, mesh, knit, velvet, satin,
  silk, cotton and the like. "Suede-look" and "leather-look" are Synthetic. The label never
  disagrees with the description.
- "Athletic shoes" are for running or sport, also when they look casual; "Sneakers" are the casual
  ones. "Dress shoes" are oxfords, derbies, brogues and monk straps. "Shoes" only if nothing fits.
- Shopper: from the text, or for shoes also from a clearly men's, women's or children's
  design.""",
)

# Fixing a text without the photo costs far less than writing it again.
editor = Agent(
    output_type=str,
    model_settings={"thinking": False},
    instructions="""\
You edit product texts. Rephrase each sentence that has a word you are asked to take out, so that it
reads naturally without it or a near synonym. To take out "This" or "These", start with a part of
the product instead. Leave every other sentence as it is. Add no facts and lose none. Answer with
the text only.""",
)


def gemini_model() -> Model:
    return GoogleModel(MODEL, provider=GoogleProvider(client=gemini))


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


async def ask(agent: Agent, prompt: str | list) -> tuple:
    """The answer and what it costs in US dollars at paid prices."""
    while True:
        try:
            result = await agent.run(prompt, model=gemini_model())
            break
        except ModelHTTPError as error:
            if error.status_code != 429:
                raise
            if "PerDay" in str(error.body):
                raise DailyLimitReached from error
            wait = error.retry_after or 30
            print(f"Gemini's limit per minute is reached, waiting {wait:.0f} seconds")
            await asyncio.sleep(wait)
    responses = [m for m in result.all_messages() if m.kind == "response"]
    return result.output, float(sum(r.cost().total_price for r in responses))


def faults(text: str) -> list[str]:
    """Worn-out words in the text, and "This" or "These" as its first word."""
    words = "|".join(word.removesuffix("e") for word in WORN_OUT)
    found = re.findall(rf"\b(?:{words})\w*", text, re.IGNORECASE)
    return found + re.findall(r"^(?:This|These)\b", text)


async def describe(abo: dict, photo: bytes) -> tuple[Description, float]:
    fields = ("title", "brand", "model", "color", "material", "category", "description")
    text = {f: abo[f] for f in fields if abo.get(f)}
    detail = {"media_resolution": {"level": "MEDIA_RESOLUTION_MEDIUM"}}
    image = BinaryContent(photo, media_type="image/jpeg", vendor_metadata=detail)
    opening = random.Random(abo["abo_id"]).choice(OPENINGS)
    seller = f"Seller's text: {json.dumps(text, ensure_ascii=False)}"
    result, cost = await ask(agent, ["Photo:", image, seller, f"Start from: {opening}"])
    if found := faults(result.description):
        task = f"Take out: {', '.join(found)}\n\n{result.description}"
        result.description, extra = await ask(editor, task)
        cost += extra
    return result, cost


def rows(path: Path) -> dict[str, dict]:
    """A file's lines by product. Amazon lists some products in several countries under one id."""
    lines = path.read_text().splitlines() if path.exists() else []
    return {row["abo_id"]: row for row in map(json.loads, lines)}


def selected() -> list[dict]:
    return list(rows(SELECTED).values())


def saved() -> dict[str, dict]:
    return rows(DESCRIBED)


async def run(selected: list[dict], limit: int | None) -> None:
    done = saved()
    todo = [abo for abo in selected if abo["abo_id"] not in done]
    random.Random(1).shuffle(todo)  # so that a first few are a mix of jewelry and shoes
    todo = todo[:limit]
    print(f"{len(selected)} selected, {len(done)} already described, writing {len(todo)}")
    slots, count, stop = asyncio.Semaphore(PARALLEL), 0, ""
    spent = sum(row["cost"] for row in done.values())

    async def one(abo: dict) -> None:
        nonlocal spent, count, stop
        async with slots:
            if spent >= BUDGET:
                stop = f"Stopped at the ${BUDGET:.2f} budget."
            if stop:
                return
            try:
                result, cost = await describe(abo, await fetch_photo(http, abo["images"][0]))
            except DailyLimitReached:
                stop = "Gemini's daily limit is reached. Run this again tomorrow to carry on."
                return
            except Exception as error:  # one bad photo must not stop the other 2,999
                print(f"{abo['abo_id']}: {error!r}")
                return
            spent, count = spent + cost, count + 1
        with DESCRIBED.open("a") as f:
            row = {"abo_id": abo["abo_id"], "cost": cost, **result.model_dump()}
            f.write(json.dumps(row) + "\n")
        if count % 50 == 0:
            print(f"{count} of {len(todo)}, ${spent:.2f} so far")

    async with photo_client() as http:
        await asyncio.gather(*(one(abo) for abo in todo))
    texts = [row["description"] for row in saved().values()]
    total = spent / max(len(texts), 1) * len(selected)
    print(f"{count} written, {len(texts)} in total. {stop}")
    print(f"Cost so far ${spent:.3f}, at this rate ${total:.2f} for all {len(selected)}")
    print(f"Still with a worn-out word or opening: {sum(bool(faults(t)) for t in texts)}")
    print(f"Phrases used most: {', '.join(repeated(texts)) or 'none in three texts or more'}")


def repeated(texts: list[str]) -> list[str]:
    """Three-word phrases found in three texts or more: a sign that they sound alike."""
    counts = Counter()
    for text in texts:
        words = re.findall(r"[a-z']+", text.lower())
        counts.update({" ".join(words[i : i + 3]) for i in range(len(words) - 2)})
    return [f'"{phrase}" {n}x' for phrase, n in counts.most_common(8) if n >= 3]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    asyncio.run(run(selected(), args.limit))
