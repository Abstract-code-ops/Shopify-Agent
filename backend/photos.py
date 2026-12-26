"""Photo embeddings, computed on our own CPU with SigLIP 2."""

import asyncio
from functools import cache
from io import BytesIO

import httpx
from fastembed import ImageEmbedding
from PIL import Image
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

MODEL = "google/siglip2-base-patch16-224"
DIM = 768

# A few connections at a time: Cloud Shell's name lookup fails when flooded.
http = httpx.AsyncClient(timeout=60, follow_redirects=True, limits=httpx.Limits(max_connections=4))


@retry(
    retry=retry_if_exception_type(httpx.TransportError),
    wait=wait_exponential(max=20),
    stop=stop_after_attempt(6),
    reraise=True,
)
async def fetch(url: str, **params) -> bytes:
    response = await http.get(httpx.URL(url).copy_merge_params(params))
    response.raise_for_status()
    return response.content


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
    if not urls:
        return []
    # Shopify resizes on request: the model only looks at 224 pixels.
    return await embed_photos(await asyncio.gather(*(fetch(url, width=448) for url in urls)))
