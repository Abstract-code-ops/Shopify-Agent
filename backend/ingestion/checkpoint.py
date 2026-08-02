"""
checkpoint.py — Save/load incremental progress for the ingestion pipeline.

Allows the pipeline to be interrupted (daily quota exhausted, timeout, crash)
and resumed from the last saved batch.
"""

import json
import os
import sys
from pathlib import Path
from typing import Any

# Default checkpoint file lives next to the .env file (project root)
_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
CHECKPOINT_FILE = os.getenv("INGESTION_CHECKPOINT", str(_PROJECT_ROOT / ".ingestion_checkpoint.json"))
VECTORS_FILE = os.getenv("INGESTION_VECTORS_FILE", str(_PROJECT_ROOT / ".ingestion_vectors.jsonl"))


def save_checkpoint(completed_batch_index: int, total_batches: int):
    """Save progress so we can resume later.

    Args:
        completed_batch_index: 0-based index of the batch just completed.
        total_batches: Total number of batches for reference.
    """
    data = {
        "completed_batch_index": completed_batch_index,
        "total_batches": total_batches,
    }
    os.makedirs(os.path.dirname(CHECKPOINT_FILE) or ".", exist_ok=True)
    with open(CHECKPOINT_FILE, "w") as f:
        json.dump(data, f)
    print(f"   💾 Checkpoint saved: batch {completed_batch_index + 1}/{total_batches}")


def load_checkpoint() -> dict | None:
    """Load a previous checkpoint, or None if none exists."""
    if not os.path.exists(CHECKPOINT_FILE):
        return None
    with open(CHECKPOINT_FILE) as f:
        return json.load(f)


def clear_checkpoint():
    """Remove checkpoint and vectors files after successful completion."""
    for path in [CHECKPOINT_FILE, VECTORS_FILE]:
        if os.path.exists(path):
            os.remove(path)


def append_vectors(vectors: list[list[float]]):
    """Append a batch of vectors to the vectors file (one JSON line per batch)."""
    os.makedirs(os.path.dirname(VECTORS_FILE) or ".", exist_ok=True)
    with open(VECTORS_FILE, "a") as f:
        f.write(json.dumps(vectors) + "\n")


def load_vectors() -> list[list[float]]:
    """Load all completed vectors from the vectors file, in order."""
    if not os.path.exists(VECTORS_FILE):
        return []
    all_vectors: list[list[float]] = []
    with open(VECTORS_FILE) as f:
        for line in f:
            line = line.strip()
            if line:
                all_vectors.extend(json.loads(line))
    print(f"   📂 Loaded {len(all_vectors)} vectors from checkpoint")
    return all_vectors


def resume_info() -> tuple[int | None, list[list[float]]]:
    """Return (next_start_index, already_completed_vectors) if checkpoint exists.

    next_start_index is the 0-based text index to continue from, or None
    if no checkpoint.
    """
    cp = load_checkpoint()
    if cp is None:
        return None, []
    completed_idx = cp["completed_batch_index"]  # 0-based batch index
    vectors = load_vectors()
    # The next batch starts after the last completed one
    # Each batch has batch_size texts, so next_start_index = (completed_idx + 1) * batch_size
    # But we don't know batch_size here — caller handles it via the batch loop
    return completed_idx, vectors


def current_batch_count() -> int:
    """Return how many batches have been checkpointed, or 0."""
    cp = load_checkpoint()
    if cp is None:
        return 0
    return cp.get("completed_batch_index", -1) + 1


