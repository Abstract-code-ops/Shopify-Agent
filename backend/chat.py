"""POST /api/chat: runs the agent and streams what happens, as it happens."""

import asyncio
import json
from time import perf_counter

import logfire
from cachetools import TTLCache
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from genai_prices import calc_price
from PIL import Image
from pydantic import Base64Bytes, BaseModel, Field
from pydantic_ai import AgentRunResultEvent, BinaryContent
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
from pydantic_ai.usage import RunUsage
from slowapi import Limiter

from backend import photos
from backend.agent import Session, agent
from backend.config import settings


def client_ip(request: Request) -> str:
    """Cloud Run appends the real caller to X-Forwarded-For; earlier entries can be faked."""
    forwarded = request.headers.get("x-forwarded-for", "")
    return forwarded.split(",")[-1].strip() or (request.client.host if request.client else "")


router = APIRouter()
limiter = Limiter(key_func=client_ip)

# By session id. In memory: a restart or a second instance starts fresh.
sessions: TTLCache = TTLCache(maxsize=settings.session_max, ttl=settings.session_ttl)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    session_id: str = Field(min_length=1, max_length=100)
    photo: Base64Bytes | None = Field(None, max_length=settings.photo_max_bytes)


@router.post("/api/chat")
@limiter.limit(settings.rate_limit_chat)
async def chat(request: Request, body: ChatRequest) -> StreamingResponse:
    past = sessions.get(body.session_id, Session())
    session, prompt, photo_ms = Session(past.messages, past.photo), [body.message], None
    if body.photo:
        try:
            photo = await asyncio.to_thread(photos.shrink, body.photo)
        except (OSError, Image.DecompressionBombError) as error:
            raise HTTPException(422, "Not a photo") from error
        started = perf_counter()
        [session.photo] = await photos.embed_photos([photo])
        photo_ms = ms_since(started)
        detail = {"media_resolution": {"level": "MEDIA_RESOLUTION_MEDIUM"}}
        prompt.append(BinaryContent(photo, media_type="image/jpeg", vendor_metadata=detail))
    return StreamingResponse(
        stream(body.session_id, session, prompt, photo_ms), media_type="text/event-stream"
    )


async def stream(session_id: str, session: Session, prompt: list, photo_ms: int | None):
    """Events: photo, text, tool_call, products, usage, error, done."""
    if photo_ms is not None:
        yield sse("photo", ms=photo_ms)
    started: dict[str, float] = {}  # by tool call id
    try:
        async with agent.run_stream_events(
            prompt, message_history=session.messages, deps=session
        ) as events:
            async for event in events:
                match event:
                    case PartStartEvent(part=TextPart(content=text)) if text:
                        yield sse("text", content=text)
                    case PartDeltaEvent(delta=TextPartDelta(content_delta=text)):
                        yield sse("text", content=text)
                    case FunctionToolCallEvent(part=call):
                        started[call.tool_call_id] = perf_counter()
                        yield sse(
                            "tool_call",
                            id=call.tool_call_id,
                            tool=call.tool_name,
                            args=call.args_as_dict(),
                        )
                    case FunctionToolResultEvent(part=ToolReturnPart() as part):
                        ms = ms_since(started[part.tool_call_id])
                        yield sse(
                            "products", id=part.tool_call_id, ms=ms, products=part.metadata or []
                        )
                    case AgentRunResultEvent(result=result):
                        session.messages = trim(result.all_messages())
                        sessions[session_id] = session
                        use = result.usage
                        yield sse(
                            "usage",
                            calls=use.requests,
                            input=use.input_tokens,
                            output=use.output_tokens,
                            cost=cost(use),
                            model=settings.chat_model,
                        )
    except Exception:
        logfire.exception("Chat failed")
        yield sse("error", message="Something went wrong. Please try again.")
    yield sse("done")


def cost(usage: RunUsage) -> float | None:
    """In dollars. None when the price list doesn't have the model."""
    model = settings.chat_model.removeprefix("google:")
    try:
        return float(calc_price(usage, model_ref=model, provider_id="google").total_price)
    except LookupError:
        return None


def ms_since(started: float) -> int:
    return round((perf_counter() - started) * 1000)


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
