"""
chat.py — FastAPI router for SSE-chat endpoints.

Provides:
- GET /stream_chat?prompt=... (backward-compatible, used by existing frontend)
- POST /api/chat (structured contract: { message, session_id } → SSE stream)

Both endpoints stream SSE events that the frontend consumes via EventSource
or ReadableStream.
"""

import json
import uuid

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse, JSONResponse

from backend.utils.agents import agent, answer_question
from backend.tools.search_products import search_products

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

        return answer_question(message)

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
