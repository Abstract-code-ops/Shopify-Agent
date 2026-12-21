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

MAX_MESSAGE_CHARS = 2000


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
        client_session = body.get("session_id")
        # Only remember conversations for client-supplied, sane session ids.
        if not (isinstance(client_session, str) and 0 < len(client_session) <= 100):
            client_session = None
        session_id = client_session or str(uuid.uuid4())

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

        if len(message) > MAX_MESSAGE_CHARS:
            return JSONResponse(
                status_code=413,
                content={"error": f"message longer than {MAX_MESSAGE_CHARS} characters"},
            )

        response = answer_question(message, session_id=client_session, request_id=request_id)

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
        print(f"   ⚠  chat_api error: {e}")
        return JSONResponse(
            status_code=500,
            content={"error": "Internal server error"},
        )
