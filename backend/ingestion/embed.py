#!/usr/bin/env python3
"""
embed.py — Generate embeddings via the Gemini API.

Uses the `google-genai` SDK with gemini-embedding-001 model (3072 dim).
Includes rate-limit handling with exponential backoff.
"""

import os
import random
import time
from typing import Sequence

import google.genai as genai
from google.genai import errors as genai_errors

# ── Config ─────────────────────────────────────────────────────────────
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
if not GEMINI_API_KEY:
    env_path = os.path.join(os.path.dirname(__file__), "..", "..", ".env")
    if os.path.exists(env_path):
        with open(env_path) as f:
            for line in f:
                line = line.strip()
                if line.startswith("GEMINI_API_KEY="):
                    GEMINI_API_KEY = line.split("=", 1)[1].strip().strip("\"'")

if not GEMINI_API_KEY:
    raise RuntimeError("GEMINI_API_KEY not set.")

EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "gemini-embedding-001")

client = genai.Client(api_key=GEMINI_API_KEY)


def set_api_key(api_key: str):
    """Override the Gemini API key at runtime (e.g. from CLI flag).

    Call this *before* any embed calls if you want a key different from
    the one in the environment or .env file.
    """
    global GEMINI_API_KEY, client
    GEMINI_API_KEY = api_key
    client = genai.Client(api_key=api_key)


# Detect exact dimension at startup
_EMBEDDING_DIM: int | None = None


def get_embedding_dimension() -> int:
    """Return the embedding dimension for the configured model."""
    global _EMBEDDING_DIM
    if _EMBEDDING_DIM is None:
        probe = embed_text("probe")
        _EMBEDDING_DIM = len(probe)
    return _EMBEDDING_DIM


def _call_with_retry(texts: list[str], max_retries: int = 10) -> list[list[float]]:
    """Call embed_content with rate-limit retry and jittered exponential backoff.

    This is a last-resort defense — the TokenBucket in run_ingestion.py
    handles primary pacing. Retries here are only for brief contention spikes.
    """
    for attempt in range(1, max_retries + 1):
        try:
            result = client.models.embed_content(
                model=f"models/{EMBEDDING_MODEL}",
                contents=texts,
            )
            return [e.values for e in result.embeddings]
        except genai_errors.ClientError as e:
            if "RESOURCE_EXHAUSTED" in str(e) or "429" in str(e):
                base_wait = min(2 ** attempt * 2, 60)  # 4, 8, 16, 32, 60s
                jitter = random.uniform(0.5, 1.5)
                wait = base_wait * jitter
                print(f"   ⏳ Rate limited. Retrying in {wait:.1f}s (attempt {attempt}/{max_retries})...")
                time.sleep(wait)
            else:
                raise
    raise RuntimeError(f"Failed after {max_retries} retries due to rate limiting.")


def embed_text(text: str) -> list[float]:
    """Generate an embedding vector for a single text string."""
    if not text or not text.strip():
        dim = get_embedding_dimension()
        return [0.0] * dim
    return _call_with_retry([text])[0]


def embed_batch(texts: Sequence[str]) -> list[list[float]]:
    """Generate embeddings for a batch of texts."""
    valid_texts = [t if t and t.strip() else " " for t in texts]
    return _call_with_retry(list(valid_texts))


if __name__ == "__main__":
    test = "Test mattress product for embedding verification"
    vec = embed_text(test)
    print(f"Dimension: {len(vec)}")
    print(f"First 5 values: {vec[:5]}")
    print("✅ Embedding works")

