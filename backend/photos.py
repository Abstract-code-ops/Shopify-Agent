"""Photo embeddings, computed on our own CPU with SigLIP 2."""

import asyncio
from functools import cache
from io import BytesIO

import httpx
from fastembed import ImageEmbedding
from PIL import Image

MODEL = "google/siglip2-base-patch16-224"
DIM = 768

http = httpx.AsyncClient(timeout=30, follow_redirects=True)


@cache
def image_model() -> ImageEmbedding:
    """Loaded on first use. The Dockerfile downloads the files while building."""
    return ImageEmbedding(MODEL)


async def embed_photos(photos: list[bytes]) -> list[list[float]]:
    def run() -> list[list[float]]:
        images = [Image.open(BytesIO(p)).convert("RGB") for p in photos]
        return [vector.tolist() for vector in image_model().embed(images)]

    return await asyncio.to_thread(run)  # keeps the event loop free


async def embed_urls(urls: list[str]) -> list[list[float]]:
    async def fetch(url: str) -> bytes:
        # Shopify resizes on request: the model only looks at 224 pixels.
        response = await http.get(url, params={"width": 448})
        response.raise_for_status()
        return response.content

    return await embed_photos(await asyncio.gather(*map(fetch, urls))) if urls else []
