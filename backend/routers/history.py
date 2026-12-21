"""
history.py — read-only API over the JSONL trace log (backend/tracing.py).

Provides:
- GET /history?limit=50          → newest N chat requests, summarized
- GET /history/{request_id}      → every raw trace line for one request

Used by the frontend dashboard (frontend/src/pages/dashboard.tsx).
"""

import json
import os
from typing import Any

import hmac

from fastapi import APIRouter, Depends, Header, HTTPException
from fastapi.responses import JSONResponse

from backend.tracing import trace_log_path

ADMIN_TOKEN = os.getenv("ADMIN_TOKEN", "")
if not ADMIN_TOKEN:
    print("   ⚠  ADMIN_TOKEN not set — /history (customer messages) is unauthenticated. Set it before deploying.")


def require_admin(x_admin_token: str = Header(default="")) -> None:
    """Traces hold every customer message, so guard them when a token is configured."""
    if ADMIN_TOKEN and not hmac.compare_digest(x_admin_token, ADMIN_TOKEN):
        raise HTTPException(status_code=401, detail="Admin token required")


router = APIRouter(dependencies=[Depends(require_admin)])


def _load_traces() -> list[dict[str, Any]]:
    """Read + parse the JSONL trace file. Never raises; empty on missing/corrupt."""
    path = trace_log_path()
    if not path or not os.path.exists(path):
        return []
    lines = []
    try:
        with open(path, "r") as f:
            for raw in f:
                raw = raw.strip()
                if not raw:
                    continue
                try:
                    lines.append(json.loads(raw))
                except json.JSONDecodeError:
                    continue  # skip partial writes
    except OSError:
        return []
    return lines


def _group_by_request(records: list[dict[str, Any]]) -> list[dict[str, list[dict]]]:
    """Group trace lines by request_id, preserving first-seen order (oldest first)."""
    groups: dict[str, list[dict]] = {}
    order: list[str] = []
    for rec in records:
        rid = rec.get("request_id") or ""
        if not rid:
            continue
        if rid not in groups:
            groups[rid] = []
            order.append(rid)
        groups[rid].append(rec)
    # newest first
    return [{"request_id": rid, "records": groups[rid]} for rid in reversed(order)]


def _summarize(group: dict[str, list[dict]]) -> dict[str, Any]:
    """Collapse one request's trace lines into a dashboard-friendly summary."""
    records = group["records"]
    by_stage: dict[str, Any] = {}
    for rec in records:
        stage = rec.get("stage")
        if stage:
            by_stage.setdefault(stage, rec)

    summary: dict[str, Any] = {"request_id": group["request_id"]}

    first = records[0]
    summary["ts"] = first.get("ts")

    req = by_stage.get("chat.request") or {}
    summary["message"] = req.get("message")
    summary["session_id"] = req.get("session_id")

    search = by_stage.get("tool.search_products") or {}
    summary["search_query"] = search.get("query")
    summary["filters"] = search.get("filters")
    summary["limit"] = search.get("limit")

    result = by_stage.get("tool.search_products.result") or {}
    summary["product_count"] = result.get("n")
    summary["titles"] = result.get("titles")
    summary["scores"] = result.get("scores")
    summary["filters_dropped"] = result.get("filters_dropped")

    merged = by_stage.get("qdrant.merged") or {}
    summary["kept"] = merged.get("kept")
    summary["dropped_out_of_stock"] = merged.get("dropped_out_of_stock")
    summary["live_fetch_success"] = merged.get("live_fetch_success")

    usage = by_stage.get("llm.usage") or {}
    summary["input_tokens"] = usage.get("input_tokens")
    summary["output_tokens"] = usage.get("output_tokens")
    summary["requests"] = usage.get("requests")

    answer = by_stage.get("llm.answer") or {}
    summary["answer"] = answer.get("text")

    complete = by_stage.get("chat.complete") or {}
    summary["latency_ms"] = complete.get("latency_ms")

    return summary


@router.get("", summary="List recent chat request traces")
async def list_history(limit: int = 50):
    """Newest `limit` chat requests with a per-request summary of trace stages."""
    limit = max(1, min(int(limit), 500))
    groups = _group_by_request(_load_traces())
    items = [_summarize(g) for g in groups[:limit]]
    return JSONResponse(
        content={
            "count": len(items),
            "total": len(groups),
            "items": items,
        }
    )


@router.get("/{request_id}", summary="Full trace for one request")
async def get_request_trace(request_id: str):
    """All raw trace lines for a single request_id (chronological)."""
    records = _load_traces()
    lines = [r for r in records if r.get("request_id") == request_id]
    if not lines:
        raise HTTPException(status_code=404, detail=f"No trace for request_id {request_id}")
    return JSONResponse(content={"request_id": request_id, "records": lines})
