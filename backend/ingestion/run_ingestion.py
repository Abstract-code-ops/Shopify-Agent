#!/usr/bin/env python3
"""
run_ingestion.py — Main orchestrator.

Steps:
  1. Bulk export all products/variants via Shopify Bulk Operations API
  2. Parse and transform into (embedding_text, metadata) pairs
  3. Generate embeddings via Gemini
  4. Upsert into Qdrant with payload indexes

Usage:
  python3 backend/ingestion/run_ingestion.py
"""

import json
import os
import sys
import time
from pathlib import Path

# Ensure we can import sibling modules
sys.path.insert(0, str(Path(__file__).resolve().parent))

from bulk_export import run_bulk_export
from transform import build_points_from_export
from embed import embed_batch, get_embedding_dimension
from qdrant_store import ensure_collection, create_payload_indexes, upsert_points, collection_info


def main():
    print("=" * 60)
    print("  🏗️  Shopify → Qdrant Ingestion Pipeline")
    print("=" * 60)

    # 1. Bulk export
    print("\n📦 Step 1: Bulk export from Shopify...")
    records = run_bulk_export()
    print(f"   → {len(records)} raw records")

    # 2. Transform
    print("\n🔄 Step 2: Transform into embedding points...")
    points = build_points_from_export(records)
    print(f"   → {len(points)} points ready")
    if not points:
        print("   ⚠  No points to process. Exiting.")
        return

    # Show a sample
    print(f"\n   Sample point:")
    print(f"     ID: {points[0]['id']}")
    print(f"     Text (first 200 chars): {points[0]['embedding_text'][:200]}")
    print(f"     GID: {points[0]['source_gid']}")
    print(f"     Payload keys: {list(points[0]['payload'].keys())}")

    # 3. Generate embeddings
    print("\n🧠 Step 3: Generating embeddings via Gemini...")
    batch_size = 10  # Gemini batch limit
    texts = [p["embedding_text"] for p in points]
    all_vectors = []

    for i in range(0, len(texts), batch_size):
        batch_texts = texts[i : i + batch_size]
        print(f"   Embedding batch {i // batch_size + 1}/{(len(texts) - 1) // batch_size + 1} "
              f"({len(batch_texts)} texts)...")
        vectors = embed_batch(batch_texts)
        all_vectors.extend(vectors)
        time.sleep(0.2)  # gentle rate limiting

    print(f"   ✅ Generated {len(all_vectors)} vectors (dim={len(all_vectors[0]) if all_vectors else 'N/A'})")

    # Attach vectors to points
    for pt, vec in zip(points, all_vectors):
        pt["vector"] = vec
        del pt["embedding_text"]  # no longer needed
        del pt["source_gid"]

    # 4. Setup Qdrant
    print(f"\n💾 Step 4: Storing in Qdrant...")
    dim = get_embedding_dimension()
    ensure_collection(dim)
    create_payload_indexes()

    # 5. Upsert
    upsert_points(points, batch_size=100)

    # 6. Summary
    info = collection_info()
    print(f"\n✅ Ingestion complete!")
    print(f"   Collection: {info['name']}")
    print(f"   Points: {info['points_count']}")
    print(f"   Vectors: {info['vectors_count']}")
    print(f"   Status: {info['status']}")


if __name__ == "__main__":
    main()
