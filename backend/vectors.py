"""Gemini text embeddings and the Qdrant collection."""

from google import genai
from google.genai import types
from qdrant_client import AsyncQdrantClient, models

from backend import photos
from backend.config import settings
from backend.timing import timed

COLLECTION = "products"
OPTION_FILTERS = ("color", "size", "material")
FILTER_FIELDS = ("product_type", "vendor", "category", "tags", *OPTION_FILTERS)

gemini = genai.Client(
    api_key=settings.gemini_api_key,
    http_options=types.HttpOptions(retry_options=types.HttpRetryOptions(attempts=5)),
)
qdrant = AsyncQdrantClient(settings.qdrant_url, api_key=settings.qdrant_api_key)


async def embed(texts: list[str]) -> list[list[float]]:
    vectors = []
    for i in range(0, len(texts), 100):  # Gemini takes at most 100 texts per call
        with timed("Gemini"):
            result = await gemini.aio.models.embed_content(
                model=settings.embedding_model,
                contents=texts[i : i + 100],
                config=types.EmbedContentConfig(output_dimensionality=settings.embedding_dim),
            )
        vectors += [e.values for e in result.embeddings]
    return vectors


def match(field: str, value: str) -> models.FieldCondition:
    return models.FieldCondition(key=field, match=models.MatchValue(value=value))


async def ensure_collection() -> None:
    """Create the collection and its filter indexes. Safe to run again."""
    if not await qdrant.collection_exists(COLLECTION):
        await qdrant.create_collection(
            COLLECTION,
            vectors_config={
                "text": models.VectorParams(
                    size=settings.embedding_dim, distance=models.Distance.COSINE
                ),
                "image": models.VectorParams(size=photos.DIM, distance=models.Distance.COSINE),
            },
        )
    for field in FILTER_FIELDS:
        await qdrant.create_payload_index(
            COLLECTION, field, field_schema=models.PayloadSchemaType.KEYWORD
        )
