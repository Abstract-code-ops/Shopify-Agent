"""Score the photo search. Free: no Gemini.

    uv run python -m evals.run                 # all three photo models
    uv run python -m evals.run --only-live     # just the one the app uses

Three tests:
- Other angle: another photo of a product, which the app has never seen. Is that product found?
- Real photos from Open Images, judged by Gemini with `python -m evals.gemini`: good results?
- Your own photos: the same, judged by you with `python -m evals.judge`.

It prints the tables and writes data/evals/misses.html, the photos where the right product wasn't
in the top 5.
"""

import argparse
import asyncio
from html import escape
from time import perf_counter

import numpy as np

from evals.data import (
    DATA,
    LIVE,
    MODELS,
    TOP,
    catalog,
    catalog_vectors,
    closest,
    embed,
    judged,
    load_model,
    other_angles,
    own_photos,
    real_photos,
)
from evals.gemini import agreement, verdicts

SAME_DESIGN = 0.98  # main photos at least this alike; see pipelines/lookalikes.py
SAME_PICTURE = 0.99  # not another angle, but the main photo again: no test at all


def share(hits: np.ndarray) -> str:
    """ "82% (80–84)": the share, and where it would land 95 times out of 100 (Wilson)."""
    n, p, z = len(hits), float(np.mean(hits)), 1.96
    middle = (p + z * z / (2 * n)) / (1 + z * z / n)
    margin = z / (1 + z * z / n) * (p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5
    return f"{p:.0%} ({(middle - margin) * 100:.0f}–{(middle + margin) * 100:.0f})"


def ranks(questions: np.ndarray, answers: np.ndarray, right: np.ndarray) -> np.ndarray:
    """The place, from 1, of the best right answer. `right` marks them: question × answer."""
    scores = questions @ answers.T
    best = np.where(right, scores, -np.inf).max(axis=1, keepdims=True)
    return (scores > best).sum(axis=1) + 1


def speed(name: str, files: list) -> str:
    """Milliseconds for one photo at a time, as in the app."""
    model, times = load_model(name), []
    for file in files[:21]:
        started = perf_counter()
        list(model.embed(str(file)))
        times.append(perf_counter() - started)
    return f"{np.median(times) * 1000:.0f} ms"


def table(header: list[str], rows: list[list[str]]) -> str:
    return "\n".join(f"| {' | '.join(row)} |" for row in [header, ["---"] * len(header), *rows])


def judged_scores(name: str, files: list, answers, handles, verdicts: dict) -> list[str]:
    """What the judge said about this model's top 5 for each photo."""
    good, new = [], 0
    for file, rows in zip(files, closest(embed(name, files), answers), strict=True):
        found, verdict = handles[rows], verdicts[file.name]
        good.append(np.isin(found, verdict["good"]))
        new += not set(found) <= set(verdict["seen"])
    if new:
        print(f"{name}: {new} photos have new results. Judge again, or the score is too low.")
    good = np.array(good)
    return [share(good[:, 0]), share(good.any(axis=1)), f"{good.sum(axis=1).mean():.1f} of {TOP}"]


async def main(count: int, names: list[str]) -> None:
    products, live = await catalog()
    handles = np.array([p["handle"] for p in products])
    shoes = np.array(
        [p["product_type"] not in ("Necklace", "Bracelet", "Anklet") for p in products]
    )

    cases = await other_angles(products, count)
    questions = embed(LIVE, [c["file"] for c in cases])
    copies = (questions * live[[c["row"] for c in cases]]).sum(axis=1) >= SAME_PICTURE
    cases = [c for c, copy in zip(cases, copies, strict=True) if not copy]
    row = np.array([c["row"] for c in cases])
    exact = row[:, None] == np.arange(len(products))
    same_design = exact | (live[row] @ live.T >= SAME_DESIGN)

    tests = [
        ("Real photos, judged by Gemini", real_photos(), verdicts()),
        ("My own photos, judged by hand", own_photos(), judged()),
    ]
    tests = [(title, [f for f in files if f.name in said], said) for title, files, said in tests]
    tests = [test for test in tests if test[1]]

    angle_rows, judged_rows = [], [[] for _ in tests]
    for name in names:
        answers = await catalog_vectors(name, products, live)
        questions = embed(name, [c["file"] for c in cases])
        place, design = ranks(questions, answers, exact), ranks(questions, answers, same_design)
        found = place <= TOP
        angle_rows.append(
            [
                name + (" (in the app)" if name == LIVE else ""),
                share(place == 1),
                share(found),
                share(design <= TOP),
                share(found[shoes[row]]),
                share(found[~shoes[row]]),
                speed(name, [c["file"] for c in cases]),
            ]
        )
        if name == LIVE:
            write_misses(products, cases, place, closest(questions, answers))
        for (_, files, said), rows in zip(tests, judged_rows, strict=True):
            scores = judged_scores(name, files, answers, handles, said)
            rows.append([angle_rows[-1][0], *scores])

    print(f"\n### Other angle: {len(cases)} unseen photos, {len(products)} products\n")
    print(f"{shoes[row].sum()} are shoes and {(~shoes[row]).sum()} jewelry.\n")
    if copies.any():
        print(f"{copies.sum()} more left out: the same picture as the main photo.\n")
    header = ["Model", "Right product first", f"In the top {TOP}", f"Same design in the top {TOP}"]
    header += [f"Shoes, top {TOP}", f"Jewelry, top {TOP}", "Reading one photo"]
    print(table(header, angle_rows))
    header = ["Model", "First result is good", f"A good one in the top {TOP}", "Good results"]
    for (title, files, said), rows in zip(tests, judged_rows, strict=True):
        print(f"\n### {title}: {len(files)} photos\n")
        if nothing := sum(not said[f.name]["good"] for f in files):
            print(f"For {nothing} of them no model found a good match.\n")
        print(table(header, rows))
    if text := agreement():
        print(f"\n{text}")
    print("\nIn brackets: the range the true number is in, 95 times out of 100.")
    print(f"Written: {DATA / 'misses.html'}")


def write_misses(products: list[dict], cases: list[dict], place: np.ndarray, top) -> None:
    def card(url: str, text: str) -> str:
        return f"<figure><img src='{url}' loading=lazy>{escape(text)}</figure>"

    def product(i: int, label: str = "") -> str:
        p = products[i]
        return card(f"{p['image_url']}&width=200", label + p["title"][:60])

    missed = [i for i in np.argsort(-place, kind="stable") if place[i] > TOP]
    rows = "".join(
        f"<div class=row>{card(cases[i]['small'], 'The photo')}"
        f"{product(cases[i]['row'], f'Right answer, place {place[i]}: ')}<b>Found:</b>"
        f"{''.join(product(j) for j in top[i])}</div>"
        for i in missed[:60]
    )
    style = (
        "body{font:13px sans-serif}.row{display:flex;gap:12px;padding:12px 0;"
        "border-bottom:1px solid #ccc}figure{width:130px;margin:0}"
        "img{width:130px;height:130px;object-fit:contain}"
    )
    (DATA / "misses.html").write_text(
        f"<!doctype html><meta charset=utf-8><title>Misses</title><style>{style}</style>"
        f"<h1>{len(missed)} of {len(cases)} not in the top {TOP}</h1>{rows}"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--count", type=int, default=1000, help="products to test with another photo"
    )
    parser.add_argument("--only-live", action="store_true")
    args = parser.parse_args()
    asyncio.run(main(args.count, [LIVE] if args.only_live else list(MODELS)))
