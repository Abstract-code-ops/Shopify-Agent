"""POST /api/chat: runs the agent and streams what happens, as it happens."""

import json

import logfire
from cachetools import TTLCache
from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from pydantic_ai import AgentRunResultEvent
from pydantic_ai.messages import (
    FunctionToolCallEvent,
    FunctionToolResultEvent,
    ModelMessage,
    PartDeltaEvent,
    PartStartEvent,
    TextPart,
    TextPartDelta,
    ToolReturnPart,
    UserPromptPart,
)
from slowapi import Limiter

from backend.agent import agent
from backend.config import settings


def client_ip(request: Request) -> str:
    """Cloud Run appends the real caller to X-Forwarded-For; earlier entries can be faked."""
    forwarded = request.headers.get("x-forwarded-for", "")
    return forwarded.split(",")[-1].strip() or (request.client.host if request.client else "")


router = APIRouter()
limiter = Limiter(key_func=client_ip)

# session id → past messages. In memory: a restart or a second instance starts fresh.
sessions: TTLCache = TTLCache(maxsize=settings.session_max, ttl=settings.session_ttl)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    session_id: str = Field(min_length=1, max_length=100)


@router.post("/api/chat")
@limiter.limit(settings.rate_limit_chat)
async def chat(request: Request, body: ChatRequest) -> StreamingResponse:
    return StreamingResponse(stream(body), media_type="text/event-stream")


async def stream(body: ChatRequest):
    """Events: text, tool_call, products, error, done."""
    history = sessions.get(body.session_id)
    try:
        async with agent.run_stream_events(body.message, message_history=history) as events:
            async for event in events:
                match event:
                    case PartStartEvent(part=TextPart(content=text)) if text:
                        yield sse("text", content=text)
                    case PartDeltaEvent(delta=TextPartDelta(content_delta=text)):
                        yield sse("text", content=text)
                    case FunctionToolCallEvent(part=call):
                        yield sse("tool_call", tool=call.tool_name, args=call.args_as_dict())
                    case FunctionToolResultEvent(part=ToolReturnPart(metadata=products)) if (
                        products
                    ):
                        yield sse("products", products=products)
                    case AgentRunResultEvent(result=result):
                        sessions[body.session_id] = trim(result.all_messages())
    except Exception:
        logfire.exception("Chat failed")
        yield sse("error", message="Something went wrong. Please try again.")
    yield sse("done")


def sse(event_type: str, **data) -> str:
    return f"data: {json.dumps({'type': event_type, **data})}\n\n"


def trim(messages: list[ModelMessage]) -> list[ModelMessage]:
    """Keep recent messages, starting at a user message: the model rejects a tool
    result whose call was cut off."""
    start = max(0, len(messages) - settings.session_max_messages)
    for i in range(start, len(messages)):
        if any(isinstance(part, UserPromptPart) for part in messages[i].parts):
            return messages[i:]
    return []
