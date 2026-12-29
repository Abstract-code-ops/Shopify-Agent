"""Let Gemini judge the results for the 1,000 real photos, after checking it against you.

    uv run python -m evals.gemini --check    # only the photos you judged: how often does it agree?
    uv run python -m evals.gemini            # all of them, about $1.10

Every answer is saved with its cost, so nothing is paid for twice, a stopped run carries on, and
all runs together stop at BUDGET. Your own photos are never sent.
"""

import argparse
import asyncio
import json
from pathlib import Path

import numpy as np
from pydantic import BaseModel, Field
from pydantic_ai import Agent, BinaryContent, NativeOutput

from evals.data import DATA, MODELS, catalog, catalog_vectors, judged, real_photos, to_judge
from pipelines.describe import PARALLEL, DailyLimitReached, ask

VERDICTS = DATA / "gemini.jsonl"
BUDGET = 1.50  # US dollars


class Verdict(BaseModel):
    item: str = Field(description="First: the item in the shopper's photo, its shape and color")
    good: list[int] = Field(description="Then the numbers of the good matches, or none")


judge = Agent(
    output_type=NativeOutput(Verdict),
    model_settings={"thinking": False, "temperature": 0},
    instructions="""\
You check the results of a store's photo search. You get a shopper's photo and numbered products.
A product is a good match when it is the same kind of item, close in shape and color, so that a
shopper who sent this photo would be glad to see it. It doesn't have to be the very same item.
Judge each product on its own, from its photo. Often none is good, and sometimes all are. Ignore
the background, the light and anyone wearing the item.""",
)


def verdicts() -> dict[str, dict]:
    """By photo, like `judged`, with what it cost."""
    lines = VERDICTS.read_text().splitlines() if VERDICTS.exists() else []
    return {row["photo"]: row for row in map(json.loads, lines)}


def picture(photo: Path | bytes, detail: str) -> BinaryContent:
    return BinaryContent(
        photo.read_bytes() if isinstance(photo, Path) else photo,
        media_type="image/jpeg",
        vendor_metadata={"media_resolution": {"level": f"MEDIA_RESOLUTION_{detail}"}},
    )


async def ask_gemini(file: Path, found: list[dict]) -> dict:
    prompt = ["The shopper's photo:", picture(file, "MEDIUM")]
    for number, product in enumerate(found, 1):
        image = DATA / "catalog" / f"{product['handle']}.jpg"
        prompt += [f"Product {number}: {product['title']}", picture(image, "LOW")]
    answer, cost = await ask(judge, prompt)
    handles = [p["handle"] for p in found]
    good = [handles[n - 1] for n in sorted(set(answer.good)) if 1 <= n <= len(handles)]
    return {"photo": file.name, "seen": handles, "good": good, "item": answer.item, "cost": cost}


async def judge_all(questions: list[tuple[Path, list[dict]]]) -> None:
    done, count, stop = verdicts(), 0, ""
    todo = [
        (file, found)
        for file, found in questions
        if not {p["handle"] for p in found} <= set(done.get(file.name, {"seen": []})["seen"])
    ]
    print(f"{len(questions)} photos, {len(questions) - len(todo)} already judged by Gemini")
    # Every line counts, also a photo that was judged again.
    lines = VERDICTS.read_text().splitlines() if VERDICTS.exists() else []
    spent, slots = sum(json.loads(line)["cost"] for line in lines), asyncio.Semaphore(PARALLEL)

    async def one(file: Path, found: list[dict]) -> None:
        nonlocal spent, count, stop
        async with slots:
            if spent >= BUDGET:
                stop = f"Stopped at the ${BUDGET:.2f} budget."
            if stop:
                return
            try:
                row = await ask_gemini(file, found)
            except DailyLimitReached:
                stop = "Gemini's daily limit is reached. Run this again tomorrow to carry on."
                return
            except Exception as error:  # one photo must not stop the other 999
                print(f"{file.name}: {error!r}")
                return
            spent, count = spent + row["cost"], count + 1
            with VERDICTS.open("a") as f:
                f.write(json.dumps(row) + "\n")
            if count % 50 == 0:
                print(f"{count} of {len(todo)}, ${spent:.2f} so far")

    await asyncio.gather(*(one(*question) for question in todo))
    print(f"{count} judged now, ${spent:.3f} spent in total. {stop}")


def agreement() -> str:
    """How often Gemini and you give the same answer, for the photos you both judged."""
    mine, geminis = judged(), verdicts()
    pairs = [
        (handle in mine[photo]["good"], handle in geminis[photo]["good"])
        for photo in mine.keys() & geminis.keys()
        for handle in set(mine[photo]["seen"]) & set(geminis[photo]["seen"])
    ]
    if not pairs:
        return ""
    you, it = np.array(pairs).T
    same, chance = (you == it).mean(), you.mean() * it.mean() + (~you).mean() * (~it).mean()
    kappa = (same - chance) / (1 - chance) if chance < 1 else 1.0
    return (
        f"Gemini agrees with you on {same:.0%} of {len(pairs)} products. Kappa {kappa:.2f}: 0 is "
        f"guessing, 1 is perfect, above 0.6 is good. Good only for you: {(you & ~it).sum()}, "
        f"good only for Gemini: {(it & ~you).sum()}."
    )


async def main(check: bool) -> None:
    files = real_photos()
    if check:
        files = [f for f in files if f.name in judged()]
        if not files:
            raise SystemExit("Judge the real photos first: uv run python -m evals.judge")
    products, live = await catalog()
    answers = {model: await catalog_vectors(model, products, live) for model in MODELS}
    found = [[products[row] for row in rows] for rows in to_judge(files, answers)]
    await judge_all(list(zip(files, found, strict=True)))
    print(agreement())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="only the photos you judged")
    asyncio.run(main(parser.parse_args().check))
