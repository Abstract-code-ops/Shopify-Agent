"""
chat.py — FastAPI router for SSE-chat endpoints.

Provides:
- GET /stream_chat?prompt=... (backward-compatible, used by existing frontend)
- POST /api/chat (structured contract: { message, session_id } → SSE stream)

Both endpoints stream SSE events that the frontend consumes via EventSource
or ReadableStream.
"""

import json
import time
import uuid

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse, JSONResponse

from backend.utils.agents import agent, answer_question
from backend.tools.search_products import search_products
from backend.tracing import trace, new_request_id, set_request_id

router = APIRouter()


@router.get("/stream_chat", summary="Stream chat response (GET)")
async def stream_chat(prompt: str):
    """
    SSE-stream a chat response for a given prompt.
    Backward-compatible with the existing frontend EventSource connection.
    """
    return answer_question(prompt)


@router.post("/api/chat", summary="Chat API (POST)")
async def chat_api(request: Request):
    """
    Chat API endpoint with structured request/response.

    Request body:
    ```json
    {
        "message": "string (required) — the user's message",
        "session_id": "string (optional) — conversation session ID"
    }
    ```

    Response: SSE stream with events:
    - `text`: streamed token deltas
    - `tool_call`: when a tool is invoked
    - `tool_return`: when a tool returns
    - `products`: structured product data for card rendering
    - `done`: stream complete
    """
    try:
        body = await request.json()
        message = body.get("message", "").strip()
        session_id = body.get("session_id") or str(uuid.uuid4())

        if not message:
            return JSONResponse(
                status_code=400,
                content={"error": "message is required", "session_id": session_id},
            )

        # ── Observability: correlate every stage of this request ──────
        request_id = new_request_id()
        set_request_id(request_id)
        started = time.time()
        trace(
            "chat.request",
            request_id=request_id,
            message=message[:500],
            session_id=session_id,
        )

        response = answer_question(message)

        async def _stream_with_trace():
            """Pass through the SSE stream, then log completion/latency."""
            try:
                async for chunk in response.body_iterator:
                    yield chunk
            finally:
                trace(
                    "chat.complete",
                    latency_ms=round((time.time() - started) * 1000),
                )

        return StreamingResponse(
            _stream_with_trace(),
            media_type=response.media_type,
            headers=dict(response.headers),
        )

    except json.JSONDecodeError:
        return JSONResponse(
            status_code=400,
            content={"error": "Invalid JSON body"},
        )
    except Exception as e:
        return JSONResponse(
            status_code=500,
            content={"error": f"Internal server error: {str(e)}"},
        )
