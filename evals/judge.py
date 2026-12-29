"""A page to add your own test photos and judge what the search finds for them.

    uv run python -m evals.judge                       # add photos on the page
    uv run python -m evals.judge ~/photos.zip          # or here: a zip, a folder or photos

In Cloud Shell, open it with Web Preview, on port 8080.

It also shows 50 of the real photos from Open Images, to check Gemini's judging against yours.

These shoes aren't in the store, so there is no one right answer to check against. Instead you say
which results are good matches. The page mixes the top 5 of every model and doesn't show which
model found what, so you can't favor one by accident.
"""

import argparse
import asyncio
import json
from pathlib import Path
from typing import Annotated

import numpy as np
import uvicorn
from fastapi import Body, FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse

from evals.data import (
    BY_HAND,
    DATA,
    JUDGED,
    MODELS,
    OWN,
    add,
    catalog,
    catalog_vectors,
    judged,
    own_photos,
    real_photos,
    to_judge,
)

app = FastAPI()
products: list[dict] = []
answers: dict[str, np.ndarray] = {}  # by model


@app.get("/")
def page() -> FileResponse:
    return FileResponse(Path(__file__).with_name("judge.html"))


@app.get("/misses")
def misses() -> HTMLResponse:
    file = DATA / "misses.html"
    return HTMLResponse(file.read_text() if file.exists() else "Run evals.run first.")


@app.post("/photos")
def upload(name: str, content: Annotated[bytes, Body(media_type="application/octet-stream")]):
    new, unreadable = add(name, content)
    return {"new": new, "unreadable": unreadable}


@app.get("/photos")
def questions() -> list[dict]:
    """Each photo with the products to judge."""
    files, past, result = all_photos(), judged(), []
    for file, rows in zip(files, to_judge(files, answers), strict=True):
        old = past.get(file.name, {"seen": [], "good": []})
        found = [products[row] for row in rows]
        result.append(
            {
                "name": file.name,
                "mine": file.parent == OWN,
                # A new model brings new results to judge.
                "judged": {p["handle"] for p in found} <= set(old["seen"]),
                "products": [
                    {k: p[k] for k in ("handle", "title", "image_url")}
                    | {"good": p["handle"] in old["good"]}
                    for p in found
                ],
            }
        )
    return result


def all_photos() -> list[Path]:
    return own_photos() + real_photos()[:BY_HAND]


def photo_file(name: str) -> Path:
    file = next((f for f in all_photos() if f.name == name), None)
    if not file:
        raise HTTPException(404)
    return file


@app.get("/photos/{name}")
def photo(name: str) -> FileResponse:
    return FileResponse(photo_file(name))


@app.put("/photos/{name}")
def judge(
    name: str, seen: Annotated[list[str], Body()], good: Annotated[list[str], Body()]
) -> None:
    save(judged() | {photo_file(name).name: {"seen": seen, "good": good}})


@app.delete("/photos/{name}")
def remove(name: str) -> None:
    file = photo_file(name)
    if file.parent != OWN:
        raise HTTPException(403)
    file.unlink()
    save({k: v for k, v in judged().items() if k != name})


def save(judgements: dict) -> None:
    JUDGED.write_text(json.dumps(judgements, indent=1))


def add_files(paths: list[Path]) -> None:
    for path in paths:
        files = sorted(f for f in path.rglob("*") if f.is_file()) if path.is_dir() else [path]
        for file in files:
            new, unreadable = add(file.name, file.read_bytes())
            print(f"{file.name}: {new} new" + f", not photos: {unreadable}" * bool(unreadable))


async def load() -> None:
    found, live = await catalog()
    products.extend(found)
    for model in MODELS:
        answers[model] = await catalog_vectors(model, products, live)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("photos", nargs="*", type=Path, help="a zip, a folder or photos")
    args = parser.parse_args()
    OWN.mkdir(parents=True, exist_ok=True)
    add_files(args.photos)
    print("Getting the catalog ready. The first time, each model reads every product photo.")
    asyncio.run(load())
    print("Ready. In Cloud Shell: Web Preview, Preview on port 8080. Ctrl+C stops it.")
    uvicorn.run(app, port=8080, log_level="warning")
