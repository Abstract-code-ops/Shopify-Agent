"""What the photo evals work with: the catalog, the test photos and every model's vectors.

Everything is kept in data/evals, which git ignores: your own photos stay on this machine.
"""

from __future__ import annotations

import asyncio
import csv
import hashlib
import json
import random
import zlib
from collections.abc import Callable
from functools import cache
from io import BytesIO
from pathlib import Path
from zipfile import BadZipFile, ZipFile, is_zipfile

import httpx
import numpy as np
from fastembed import ImageEmbedding
from fastembed.common.model_description import DenseModelDescription, ModelSource
from fastembed.image.onnx_embedding import OnnxImageEmbedding
from PIL import Image
from pillow_heif import register_heif_opener

from backend import photos
from backend.vectors import COLLECTION, qdrant
from pipelines.describe import selected

register_heif_opener()  # iPhone photos

DATA = Path("data/evals")
OWN = DATA / "own"
REAL = DATA / "real"
JUDGED = DATA / "judged.json"
TOP = 5
BY_HAND = 50  # of the real photos, to check Gemini's judging against yours

LIVE = "SigLIP 2"  # what the app uses
MODELS = {
    LIVE: photos.MODEL,
    "CLIP": "Qdrant/clip-ViT-B-32-vision",
    "Fashion SigLIP": "Marqo/marqo-fashionSigLIP",
}


class FashionSiglip(OnnxImageEmbedding):
    """SigLIP trained further on fashion photos. FastEmbed can run it but doesn't list it."""

    ONNX_OUTPUT_NAMES = ["image_embeds"]

    @classmethod
    def _list_supported_models(cls) -> list[DenseModelDescription]:
        return [
            DenseModelDescription(
                model=MODELS["Fashion SigLIP"],
                sources=ModelSource(hf=MODELS["Fashion SigLIP"]),
                model_file="onnx/vision_model.onnx",
                description="",
                license="apache-2.0",
                size_in_GB=0.37,
                dim=768,
            )
        ]


ImageEmbedding.EMBEDDINGS_REGISTRY.append(FashionSiglip)


# ── Your own photos ───────────────────────────────────────────────────


def add(name: str, content: bytes) -> tuple[int, list[str]]:
    """Save a photo, or every photo in a zip. Returns how many were new, and what isn't a photo.

    They are stored the way the app would see them: upright, at most 768 pixels, no location.
    """
    try:
        files = unzip(content) if is_zipfile(BytesIO(content)) else [(name, content)]
    except (BadZipFile, RuntimeError, ValueError, zlib.error):  # damaged, or has a password
        return 0, [name]
    OWN.mkdir(parents=True, exist_ok=True)
    new, unreadable = 0, []
    for file, data in files:
        try:
            photo = photos.shrink(data)
        except (OSError, ValueError, Image.DecompressionBombError):
            unreadable.append(file)
            continue
        path = OWN / f"{hashlib.sha256(photo).hexdigest()[:12]}.jpg"  # the same photo only once
        new += not path.exists()
        path.write_bytes(photo)
    return new, unreadable


def unzip(content: bytes) -> list[tuple[str, bytes]]:
    with ZipFile(BytesIO(content)) as z:
        names = [i.filename for i in z.infolist() if not i.is_dir()]
        # Macs add a hidden "__MACOSX/._photo.jpg" for each photo.
        return [(n, z.read(n)) for n in names if not Path(n).name.startswith(".")]


def own_photos() -> list[Path]:
    return sorted(OWN.glob("*.jpg"), key=lambda p: (p.stat().st_mtime, p.name))


def judged() -> dict[str, dict]:
    """By photo: the products shown for it, and which of them you called a good match."""
    return json.loads(JUDGED.read_text()) if JUDGED.exists() else {}


# ── Real photos from Open Images ──────────────────────────────────────


def real_photos() -> list[Path]:
    """In the order of the list, which is mixed: the first 50 are a fair sample."""
    return [f for row in credits() if (f := REAL / f"{row['id']}.jpg").exists()]


def credits() -> list[dict]:
    with Path(__file__).with_name("real_photos.csv").open() as f:
        return list(csv.DictReader(f))


async def download_real() -> None:
    """Each photo, cut to the shoe or necklace: a shopper points the camera at the item."""
    rows = {REAL / f"{row['id']}.jpg": row for row in credits()}

    def cut(path: Path, content: bytes) -> bytes:
        with Image.open(BytesIO(content)) as image:
            box = [float(rows[path][side]) for side in ("left", "top", "right", "bottom")]
            size = [image.width, image.height] * 2
            item = BytesIO()
            image.convert("RGB").crop([b * s for b, s in zip(box, size, strict=True)]).save(
                item, "JPEG", quality=95
            )
        return photos.shrink(item.getvalue())

    host = "https://open-images-dataset.s3.amazonaws.com"
    await download({f: f"{host}/{row['split']}/{row['id']}.jpg" for f, row in rows.items()}, cut)
    print(f"{len(real_photos())} of {len(rows)} real photos are here")


# ── The catalog, and photos of its products that the app has never seen ─


async def catalog() -> tuple[list[dict], np.ndarray]:
    """Every product with a photo, and the photo vectors the app searches."""
    products, vectors, offset = [], [], None
    while True:
        points, offset = await qdrant.scroll(
            COLLECTION, limit=500, offset=offset, with_vectors=["image"]
        )
        for point in points:
            if point.vector:
                products.append(point.payload)
                vectors.append(point.vector["image"])
        if offset is None:
            return products, np.array(vectors, dtype=np.float32)


async def other_angles(products: list[dict], count: int) -> list[dict]:
    """Another photo of a product is the question, the product itself the answer."""
    row = {p["handle"]: i for i, p in enumerate(products)}
    chosen = [
        (handle, abo)
        for abo in selected()
        if (handle := f"abo-{abo['abo_id'].lower()}") in row and len(abo["images"]) > 1
    ]
    chosen = random.Random(7).sample(chosen, min(count, len(chosen)))
    cases = [
        {"row": row[handle], "file": DATA / "angles" / f"{handle}-{n}.jpg"}
        | {"url": abo["images"][n], "small": abo["images_small"][n]}
        for handle, abo in chosen
        for n in range(1, min(len(abo["images"]), 4))
    ]
    await download({c["file"]: c["url"] for c in cases}, lambda _, photo: photos.shrink(photo))
    usable = {}  # the first good photo of each product
    for case in cases:
        if case["row"] not in usable and case["file"].exists() and not silhouette(case["file"]):
            usable[case["row"]] = case
    return list(usable.values())


def silhouette(file: Path) -> bool:
    """Amazon shows the size of jewelry on a flat grey figure, where it is only a few pixels."""
    with Image.open(file) as image:
        pixels = np.asarray(image.convert("RGB"))
    return bool((abs(pixels.astype(int) - 98) <= 3).all(axis=2).mean() > 0.2)


async def download(files: dict[Path, str], change: Callable[[Path, bytes], bytes], **params):
    async def one(path: Path, url: str) -> None:
        try:
            photo = await photos.fetch(url, **params)
        except httpx.HTTPStatusError as error:  # one that is gone must not stop the rest
            print(f"\n{path.stem} left out: {error.response.status_code}")
            return
        await asyncio.to_thread(path.write_bytes, change(path, photo))

    todo = [(path, url) for path, url in files.items() if not path.exists()]
    for i in range(0, len(todo), 40):
        todo[i][0].parent.mkdir(parents=True, exist_ok=True)
        await asyncio.gather(*(one(*file) for file in todo[i : i + 40]))
        print(f"\r{min(i + 40, len(todo))} of {len(todo)} photos downloaded", end="", flush=True)
    if todo:
        print()


# ── Vectors ───────────────────────────────────────────────────────────


@cache
def load_model(name: str) -> ImageEmbedding:
    return photos.image_model() if name == LIVE else ImageEmbedding(MODELS[name])


def embed(name: str, files: list[Path]) -> np.ndarray:
    """One row per photo. Rows are saved as they come, so a stopped run carries on."""
    store = DATA / "vectors" / f"{name}.npz"
    store.parent.mkdir(parents=True, exist_ok=True)
    done = dict(np.load(store)) if store.exists() else {}
    keys = [f"{file.parent.name}-{file.stem}" for file in files]
    todo = [(key, file) for key, file in zip(keys, files, strict=True) if key not in done]
    for i in range(0, len(todo), 100):
        batch = todo[i : i + 100]
        rows = load_model(name).embed([str(file) for _, file in batch])
        done |= {key: row for (key, _), row in zip(batch, rows, strict=True)}
        np.savez(store, **done)
        print(f"\r{name}: {i + len(batch)} of {len(todo)} photos read", end="", flush=True)
    if todo:
        print()
    return np.stack([done[key] for key in keys]) if files else np.empty((0, 1), np.float32)


async def catalog_vectors(name: str, products: list[dict], live: np.ndarray) -> np.ndarray:
    """The app's own vectors, or for another model the same photos read by that model."""
    if name == LIVE:
        return live
    files = {DATA / "catalog" / f"{p['handle']}.jpg": p["image_url"] for p in products}
    await download(files, lambda _, photo: photo, width=448)  # the size the ingest uses
    return embed(name, list(files))


def closest(questions: np.ndarray, answers: np.ndarray) -> np.ndarray:
    """For each question, the rows of the closest answers, best first."""
    return np.argsort(-(questions @ answers.T), axis=1, kind="stable")[:, :TOP]


def to_judge(files: list[Path], answers: dict[str, np.ndarray]) -> list[list[int]]:
    """For each photo, the top 5 of every model, mixed so that nobody can tell whose they are."""
    top = [closest(embed(model, files), answers[model]) for model in answers] if files else []
    mixed = []
    for i, file in enumerate(files):
        found = sorted({int(row) for rows in top for row in rows[i]})
        random.Random(file.name).shuffle(found)
        mixed.append(found)
    return mixed


if __name__ == "__main__":
    asyncio.run(download_real())
