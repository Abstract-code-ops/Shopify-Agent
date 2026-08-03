"""
tracing.py — JSONL trace sink for observability (Approaches A + B from OBSERVABILITY.md).

Every chat request gets a `request_id` (contextvar) and each stage of the
pipeline appends one JSON line to `logs/traces.jsonl` (override with
`TRACE_LOG`, disable with `TRACE_LOG=""`):

    chat.request  → user message, session_id
    tool.search_products / .result → the exact query/filters/limit the agent
        sent and what came back (titles, scores)
    qdrant.hits / qdrant.merged → raw vector hits + live-merge stats
    llm.messages / llm.usage / llm.answer → full (truncated) message history,
        token usage, and final answer
    chat.complete → latency

Consume with `jq` or the /history API (backend/routers/history.py).
"""

import json
import os
import time
import uuid
from contextvars import ContextVar

_log_path = os.getenv("TRACE_LOG", "logs/traces.jsonl")
_request_id: ContextVar[str] = ContextVar("request_id", default="")


def trace_log_path() -> str:
    """Path of the JSONL trace file (shared with the /history router)."""
    return _log_path


def new_request_id() -> str:
    """Short random id used to correlate all trace lines of one request."""
    return uuid.uuid4().hex[:12]


def set_request_id(rid: str) -> None:
    _request_id.set(rid)


def get_request_id() -> str:
    return _request_id.get()


def trace(stage: str, **data) -> None:
    """
    Append one JSON line for `stage`. Never raises — observability must not
    break the chat flow. Skips silently when TRACE_LOG is empty/disabled.
    """
    if not _log_path:
        return
    try:
        os.makedirs(os.path.dirname(_log_path) or ".", exist_ok=True)
        rec = {
            "ts": time.time(),
            "request_id": _request_id.get(),
            "stage": stage,
            **data,
        }
        with open(_log_path, "a") as f:
            f.write(json.dumps(rec, default=str) + "\n")
    except Exception as e:
        print(f"   ⚠  trace error: {e}")
