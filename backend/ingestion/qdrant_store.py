#!/usr/bin/env python3
"""
qdrant_store.py — Qdrant collection management + upsert.

Creates the collection if needed, sets up payload indexes, and handles batching.
"""

import os
from typing import Any

from qdrant_client import QdrantClient
from qdrant_client.http import models as qm
from qdrant_client.http.exceptions import UnexpectedResponse

# ── Config ─────────────────────────────────────────────────────────────
QDRANT_HOST = os.getenv("QDRANT_HOST", "localhost")
QDRANT_PORT = int(os.getenv("QDRANT_PORT", "6333"))
COLLECTION_NAME = os.getenv("QDRANT_COLLECTION", "shopify_products")
EMBEDDING_DIM = int(os.getenv("EMBEDDING_DIM", "3072"))

client = QdrantClient(host=QDRANT_HOST, port=QDRANT_PORT)


# ── Collection management ──────────────────────────────────────────────

def ensure_collection(dim: int = EMBEDDING_DIM) -> bool:
    """Create the collection if it doesn't exist. Returns True if created."""
    try:
        collections = client.get_collections()
        names = [c.name for c in collections.collections]
        if COLLECTION_NAME in names:
            print(f"   Collection '{COLLECTION_NAME}' already exists.")
            return False
    except Exception:
        pass

    print(f"   Creating collection '{COLLECTION_NAME}' (dim={dim})...")
    client.create_collection(
        collection_name=COLLECTION_NAME,
        vectors_config=qm.VectorParams(size=dim, distance=qm.Distance.COSINE),
    )
    return True


def create_payload_indexes():
    """Create payload indexes for fields we filter on frequently."""
    indexes = [
        ("product_type", qm.PayloadSchemaType.KEYWORD),
        ("vendor", qm.PayloadSchemaType.KEYWORD),
        ("tags", qm.PayloadSchemaType.KEYWORD),
        ("category", qm.PayloadSchemaType.KEYWORD),
        ("status", qm.PayloadSchemaType.KEYWORD),
        ("sku", qm.PayloadSchemaType.KEYWORD),
        ("handle", qm.PayloadSchemaType.KEYWORD),
        ("product_gid", qm.PayloadSchemaType.KEYWORD),
        ("variant_gid", qm.PayloadSchemaType.KEYWORD),
        ("inventory_item_gid", qm.PayloadSchemaType.KEYWORD),
    ]
    for field, schema_type in indexes:
        try:
            client.create_payload_index(
                collection_name=COLLECTION_NAME,
                field_name=field,
                field_schema=schema_type,
                wait=True,
            )
            print(f"   ✅ Payload index on '{field}' created")
        except UnexpectedResponse as e:
            if "already exists" in str(e):
                print(f"   ℹ️  Payload index on '{field}' already exists")
            else:
                print(f"   ⚠  Could not create index on '{field}': {e}")


# ── Upsert ─────────────────────────────────────────────────────────────

def upsert_points(points: list[dict[str, Any]], batch_size: int = 100):
    """
    Upsert a list of point dicts into Qdrant.

    Each point dict must have:
      - "id": str (UUID)
      - "vector": list[float]
      - "payload": dict
    """
    total = len(points)
    for i in range(0, total, batch_size):
        batch = points[i : i + batch_size]
        qdrant_points = [
            qm.PointStruct(id=p["id"], vector=p["vector"], payload=p.get("payload", {}))
            for p in batch
        ]
        client.upsert(
            collection_name=COLLECTION_NAME,
            points=qdrant_points,
            wait=True,
        )
        print(f"   Upserted batch {i // batch_size + 1}: {len(batch)} points "
              f"({min(i + batch_size, total)}/{total})")


# ── Query ──────────────────────────────────────────────────────────────

def search(
    query_vector: list[float],
    *,
    limit: int = 10,
    filter_dict: dict | None = None,
) -> list[dict]:
    """
    Vector search with optional payload filters.

    filter_dict example:
      {"must": [{"key": "product_type", "match": {"value": "Mattress"}}]}
    """
    qfilter = None
    if filter_dict:
        must_conditions = []
        for key, value in filter_dict.items():
            must_conditions.append(
                qm.FieldCondition(key=key, match=qm.MatchValue(value=value))
            )
        qfilter = qm.Filter(must=must_conditions)

    hits = client.query_points(
        collection_name=COLLECTION_NAME,
        query=query_vector,
        query_filter=qfilter,
        limit=limit,
        with_payload=True,
    )
    points = hits.points or []
    return [
        {
            "id": hit.id,
            "score": hit.score,
            "payload": hit.payload or {},
        }
        for hit in points
    ]


# ── Maintenance ────────────────────────────────────────────────────────

def delete_point(point_id: str):
    """Delete a single point by UUID."""
    client.delete(collection_name=COLLECTION_NAME, points_selector=qm.PointIdsList(points=[point_id]))


def collection_info() -> dict:
    """Return collection stats."""
    info = client.get_collection(collection_name=COLLECTION_NAME)
    return {
        "name": COLLECTION_NAME,
        "status": str(info.status),
        "vectors_count": info.indexed_vectors_count,
        "points_count": info.points_count,
    }


if __name__ == "__main__":
    import json
    print("🧪 Testing Qdrant connection...")
    ensure_collection()
    create_payload_indexes()
    print(json.dumps(collection_info(), indent=2))
