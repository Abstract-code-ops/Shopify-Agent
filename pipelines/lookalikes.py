"""List products whose main photos are nearly identical, as a page to look through.

    uv run python -m pipelines.lookalikes    # writes data/abo/lookalikes.html

Photo search can't tell such twins apart, so the evals must treat them as one
design. The page shows pairs from most to least alike, to pick the score where
"same design" ends.
"""

import asyncio
from html import escape
from pathlib import Path

from backend.vectors import COLLECTION, qdrant

OUT = Path("data/abo/lookalikes.html")
STEPS = [0.99, 0.98, 0.97, 0.96, 0.95, 0.93, 0.90]
PAIRS_PER_STEP = 12


async def build_page() -> str:
    total = (await qdrant.count(COLLECTION)).count
    matrix = await qdrant.search_matrix_pairs(
        COLLECTION, sample=total, limit=5, using="image", timeout=120
    )
    scores = {tuple(sorted((str(p.a), str(p.b)))): p.score for p in matrix.pairs}
    pairs = sorted(scores.items(), key=lambda item: -item[1])

    html, upper, shown = [], 1.01, []
    for step in STEPS:
        band = [pair for pair in pairs if step <= pair[1] < upper]
        print(f"{step:.2f} and up: {sum(score >= step for _, score in pairs)} pairs")
        shown.append((step, band[:: max(1, len(band) // PAIRS_PER_STEP)][:PAIRS_PER_STEP]))
        upper = step

    ids = list({i for _, band in shown for pair, _ in band for i in pair})
    products = {str(p.id): p.payload for p in await qdrant.retrieve(COLLECTION, ids=ids)}
    for step, band in shown:
        html.append(f"<h2>{step:.2f} and up</h2><div class=row>")
        for pair, score in band:
            cards = "".join(
                f"<figure><img src='{products[i]['image_url']}&width=200' loading=lazy>"
                f"<figcaption>{escape(products[i]['title'][:60])}</figcaption></figure>"
                for i in pair
            )
            html.append(f"<div class=pair><b>{score:.3f}</b>{cards}</div>")
        html.append("</div>")
    style = (
        "body{font:13px sans-serif}.row{display:flex;flex-wrap:wrap;gap:12px}"
        ".pair{border:1px solid #ccc;padding:8px;width:300px}"
        "figure{display:inline-block;width:145px;margin:0;vertical-align:top}img{width:140px}"
    )
    return f"<meta charset=utf-8><style>{style}</style>{''.join(html)}"


if __name__ == "__main__":
    OUT.write_text(asyncio.run(build_page()))
    print(f"Written: {OUT}")
