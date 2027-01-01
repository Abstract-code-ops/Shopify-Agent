"""Photo embeddings, computed on our own CPU with Fashion SigLIP."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from functools import cache
from io import BytesIO

import httpx
from fastembed.common.model_description import DenseModelDescription, ModelSource
from fastembed.image.onnx_embedding import OnnxImageEmbedding
from PIL import Image, ImageOps
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential

from backend.timing import timed

# Won our comparison with SigLIP 2 and CLIP (evals/run.py). After changing it, run the ingest.
MODEL = "Marqo/marqo-fashionSigLIP"
DIM = 768

# A few connections at a time: Cloud Shell's name lookup fails when flooded.
http = httpx.AsyncClient(timeout=60, follow_redirects=True, limits=httpx.Limits(max_connections=4))


def passes(error: BaseException) -> bool:
    """A lost connection, or a server that is busy or wants us to slow down."""
    if isinstance(error, httpx.HTTPStatusError):
        return error.response.status_code == 429 or error.response.status_code >= 500
    return isinstance(error, httpx.TransportError)


@retry(
    retry=retry_if_exception(passes),
    wait=wait_exponential(min=2, max=60),
    stop=stop_after_attempt(9),
    reraise=True,
)
async def fetch(url: str, **params) -> bytes:
    response = await http.get(httpx.URL(url).copy_merge_params(params))
    response.raise_for_status()
    return response.content


def shrink(photo: bytes) -> bytes:
    """A small, upright JPEG without the original's metadata, such as where it was taken."""
    image = ImageOps.exif_transpose(Image.open(BytesIO(photo))).convert("RGB")
    image.thumbnail((768, 768))
    small = BytesIO()
    image.save(small, "JPEG", quality=85)
    return small.getvalue()


class FashionSiglip(OnnxImageEmbedding):
    """FastEmbed can run this model but doesn't list it."""

    ONNX_OUTPUT_NAMES = ["image_embeds"]

    @classmethod
    def _list_supported_models(cls) -> list[DenseModelDescription]:
        return [
            DenseModelDescription(
                model=MODEL,
                sources=ModelSource(hf=MODEL),
                model_file="onnx/vision_model.onnx",
                description="",
                license="apache-2.0",
                size_in_GB=0.37,
                dim=DIM,
            )
        ]


@cache
def image_model() -> FashionSiglip:
    """Loaded on first use. The Dockerfile downloads the files while building."""
    return FashionSiglip(MODEL)


# One at a time: the model already uses every core, and is then loaded only once.
model_thread = ThreadPoolExecutor(max_workers=1)


async def embed_photos(photos: list[bytes]) -> list[list[float]]:
    def run() -> list[list[float]]:
        with timed("photo model"):
            images = [Image.open(BytesIO(p)).convert("RGB") for p in photos]
            return [vector.tolist() for vector in image_model().embed(images)]

    return await asyncio.get_running_loop().run_in_executor(model_thread, run)


async def embed_urls(urls: list[str]) -> list[list[float]]:
    if not urls:
        return []
    # Shopify resizes on request: the model only looks at 224 pixels.
    with timed("photo downloads"):
        files = await asyncio.gather(*(fetch(url, width=448) for url in urls))
    return await embed_photos(files)
