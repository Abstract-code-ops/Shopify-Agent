#!/usr/bin/env python3
"""
run_ingestion.py — Main orchestrator with checkpointing.

Steps:
  1. Export all products/variants from Shopify (bulk API or direct GraphQL)
  2. Parse and transform into (embedding_text, metadata) pairs
  3. Generate embeddings via Gemini (checkpointed — resume with --resume)
  4. Upsert into Qdrant with payload indexes

Usage:
  # First run:
  python3 backend/ingestion/run_ingestion.py --direct

  # Resume after interruption (quota exhausted, crash, etc.):
  python3 backend/ingestion/run_ingestion.py --direct --resume

  # Override Gemini API key (instead of .env):
  python3 backend/ingestion/run_ingestion.py --direct --gemini-api-key "AIza..."

  # Bulk Operations API path (for large stores):
  python3 backend/ingestion/run_ingestion.py
"""

import argparse
import json
import os
import random
import sys
import time
import threading
from pathlib import Path

# Ensure we can import sibling modules
sys.path.insert(0, str(Path(__file__).resolve().parent))

from bulk_export import run_bulk_export
from direct_export import run_direct_export
from transform import build_points_from_export
from embed import embed_batch, get_embedding_dimension, set_api_key
from qdrant_store import ensure_collection, create_payload_indexes, upsert_points, collection_info
from checkpoint import (
    save_checkpoint,
    resume_info,
    clear_checkpoint,
    append_vectors,
    current_batch_count,
)


# ── Config ─────────────────────────────────────────────────────────────

BATCH_SIZE = 10  # 10 texts × ~200 tokens = 2K tokens/req (under 30K TPM limit)
RPM = 12         # 12 RPM × 2K tokens = 24K tokens/min < 30K TPM

QDRANT_UPSERT_BATCH = 100  # Qdrant upsert batch size (no API quota issues)


# ── Token-bucket rate limiter ──────────────────────────────────────────

class TokenBucket:
    """A thread-safe token-bucket rate limiter with jitter.

    Allows up to `capacity` tokens per `period_seconds`, refilling smoothly.
    The `acquire` method adds ±25% jitter to the wait time to avoid
    synchronized request patterns that can trigger burst rate limits.
    """

    def __init__(self, capacity: int, period_seconds: float = 60.0):
        self.capacity = capacity
        self.period_seconds = period_seconds
        self.tokens = float(capacity)
        self.refill_rate = capacity / period_seconds  # tokens per second
        self.last_refill = time.monotonic()
        self._lock = threading.Lock()

    def _refill(self):
        now = time.monotonic()
        elapsed = now - self.last_refill
        self.tokens = min(self.capacity, self.tokens + elapsed * self.refill_rate)
        self.last_refill = now

    def acquire(self, tokens: float = 1.0):
        """Block until `tokens` are available, then consume them."""
        while True:
            with self._lock:
                self._refill()
                if self.tokens >= tokens:
                    self.tokens -= tokens
                    return
                wait = (tokens - self.tokens) / self.refill_rate
            # Add ±25% jitter to desynchronize from any other processes
            jitter = random.uniform(0.75, 1.25)
            time.sleep(wait * jitter)


def main():
    parser = argparse.ArgumentParser(description="Shopify → Qdrant Ingestion Pipeline")
    parser.add_argument("--direct", action="store_true",
                        help="Use direct GraphQL export (faster for small stores) instead of Bulk Operations API")
    parser.add_argument("--resume", action="store_true",
                        help="Resume from last checkpoint (skips already-embedded batches)")
    parser.add_argument("--gemini-api-key", type=str, default=None,
                        help="Gemini API key to use instead of the GEMINI_API_KEY in .env")
    args = parser.parse_args()

    print("=" * 60)
    print("  🏗️  Shopify → Qdrant Ingestion Pipeline")
    if args.resume:
        print("  🔁  Resume mode — loading checkpoint")
    print("=" * 60)

    # ── 1. Export ──────────────────────────────────────────────────────
    if args.direct:
        print("\n📦 Step 1: Direct GraphQL export from Shopify...")
        records = run_direct_export()
    else:
        print("\n📦 Step 1: Bulk export from Shopify...")
        records = run_bulk_export()
    print(f"   → {len(records)} raw records")

    # ── 2. Transform ───────────────────────────────────────────────────
    print("\n🔄 Step 2: Transform into embedding points...")
    points = build_points_from_export(records)
    print(f"   → {len(points)} points ready")
    if not points:
        print("   ⚠  No points to process. Exiting.")
        clear_checkpoint()
        return

    # Show a sample
    print(f"\n   Sample point:")
    print(f"     ID: {points[0]['id']}")
    print(f"     Text (first 200 chars): {points[0]['embedding_text'][:200]}")
    print(f"     GID: {points[0]['source_gid']}")
    print(f"     Payload keys: {list(points[0]['payload'].keys())}")

    # ── 3. Generate embeddings (with checkpointing) ────────────────────
    print(f"\n🧠 Step 3: Generating embeddings via Gemini...")
    print(f"     Batch size: {BATCH_SIZE} texts/req @ {RPM} RPM (~{RPM * 200 * BATCH_SIZE // 1000}K tokens/min)")
    texts = [p["embedding_text"] for p in points]
    total_batches = (len(texts) - 1) // BATCH_SIZE + 1

    all_vectors: list[list[float]] = []
    start_index = 0

    if args.gemini_api_key:
        set_api_key(args.gemini_api_key)
        print(f"   🔑 Using CLI-provided Gemini API key")

    if args.resume:
        completed_idx, all_vectors = resume_info()
        if completed_idx is not None:
            # completed_idx is 0-based batch index; next text starts after its batch
            start_index = (completed_idx + 1) * BATCH_SIZE
            if start_index >= len(texts):
                print("   ℹ️  All embedding batches already completed. Skipping to upsert.")
            else:
                print(f"   🔁 Resuming from batch {completed_idx + 2}/{total_batches}")
        else:
            print("   ℹ️  No checkpoint found. Starting from scratch.")

    limiter = TokenBucket(capacity=RPM, period_seconds=60.0)
    start_time = time.monotonic()
    resumed_batches = start_index // BATCH_SIZE  # number of batches we skipped

    for i in range(start_index, len(texts), BATCH_SIZE):
        batch_texts = texts[i : i + BATCH_SIZE]
        batch_num = i // BATCH_SIZE + 1

        # ETA estimate
        completed_this_run = batch_num - resumed_batches - 1
        if completed_this_run > 0:
            elapsed = time.monotonic() - start_time
            avg_per_batch = elapsed / completed_this_run
            remaining_batches = total_batches - batch_num + 1
            remaining = avg_per_batch * remaining_batches
            eta_str = f", ETA: {remaining:.0f}s"
        else:
            eta_str = ""

        print(f"   Batch {batch_num}/{total_batches} ({len(batch_texts)} texts{eta_str})...")
        limiter.acquire(1.0)
        vectors = embed_batch(batch_texts)

        # Save to checkpoint immediately after success
        all_vectors.extend(vectors)
        append_vectors(vectors)
        save_checkpoint(batch_num - 1, total_batches)  # 0-based index

    total_vector_count = len(all_vectors)
    print(f"   ✅ Generated {total_vector_count} vectors (dim={len(all_vectors[0]) if all_vectors else 'N/A'})")

    # Attach vectors to points
    for pt, vec in zip(points, all_vectors):
        pt["vector"] = vec
    # Clean up temp fields
    for pt in points:
        pt.pop("embedding_text", None)
        pt.pop("source_gid", None)

    # ── 4. Setup Qdrant ────────────────────────────────────────────────
    print(f"\n💾 Step 4: Storing in Qdrant...")
    dim = get_embedding_dimension()
    ensure_collection(dim)
    create_payload_indexes()

    # ── 5. Upsert ──────────────────────────────────────────────────────
    upsert_points(points, batch_size=QDRANT_UPSERT_BATCH)

    # ── 6. Cleanup & Summary ───────────────────────────────────────────
    clear_checkpoint()

    info = collection_info()
    print(f"\n✅ Ingestion complete!")
    print(f"   Collection: {info['name']}")
    print(f"   Points: {info['points_count']}")
    print(f"   Vectors: {info['vectors_count']}")
    print(f"   Status: {info['status']}")


if __name__ == "__main__":
    main()
