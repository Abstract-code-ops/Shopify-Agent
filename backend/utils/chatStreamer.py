"""
chatStreamer.py — SSE streaming for the pydantic_ai agent with tool call support.

Streams text tokens as SSE data events. Tool calls are handled transparently
by pydantic_ai — text streaming pauses during tool execution and resumes
with the enriched response.
"""

import json
from typing import Any

from pydantic_ai import Agent
from pydantic_ai.messages import (
    ModelRequest,
    ModelResponse,
    ToolCallPart,
    ToolReturnPart,
    TextPart,
)
from datetime import datetime
from typing_extensions import Literal, TypedDict


class ChatMessage(TypedDict):
    role: Literal["user", "assistant", "tool_call", "tool_return", "products"]
    timestamp: str
    content: str
    data: Any  # structured data for tool_call / products events


def _make_event(event_type: str, data: Any) -> str:
    """Build an SSE event string."""
    payload = json.dumps({
        "type": event_type,
        "timestamp": datetime.now().isoformat(),
        **data,
    })
    return f"data: {payload}\n\n"


async def stream_chat_response(agent: Agent, user_message: str):
    """
    Stream a chat response from the agent as SSE.

    Handles tool calls transparently:
    1. Text deltas are streamed as 'text' events.
    2. After the stream completes, the full message history is inspected
       to extract tool call/return info and product data.
    3. If a tool returned product data, a 'products' event is emitted.
    4. A 'done' event signals completion.

    Yields SSE-formatted strings.
    """
    async with agent.run_stream(user_message) as result:
        # ── Stream text tokens ────────────────────────────────────────
        # stream_text() transparently pauses during tool execution and
        # resumes once the model has the tool's result, so the user sees
        # a seamless response.
        full_text = ""
        async for chunk in result.stream_text(delta=True):
            full_text += chunk
            yield _make_event("text", {
                "content": chunk,
                "role": "assistant",
                "delta": True,
            })

        # ── Inspect message history for tool calls & product data ─────
        tool_calls_emitted = False
        products_emitted = False

        for msg in result.all_messages():
            if isinstance(msg, ModelResponse) and hasattr(msg, "parts"):
                for part in msg.parts:
                    if isinstance(part, ToolCallPart):
                        yield _make_event("tool_call", {
                            "tool": part.tool_name,
                            "args": part.args,
                            "role": "tool_call",
                        })
                        tool_calls_emitted = True

            elif isinstance(msg, ModelRequest) and hasattr(msg, "parts"):
                for part in msg.parts:
                    if isinstance(part, ToolReturnPart):
                        raw_content = part.content
                        content_str = str(raw_content)

                        yield _make_event("tool_return", {
                            "tool": part.tool_name,
                            "content": content_str[:500],
                            "role": "tool_return",
                        })

                        # Check for product data
                        if not products_emitted:
                            try:
                                if isinstance(raw_content, str):
                                    parsed = json.loads(raw_content)
                                else:
                                    parsed = raw_content

                                if isinstance(parsed, list) and len(parsed) > 0:
                                    products = [p for p in parsed if "error" not in p]
                                    if products:
                                        yield _make_event("products", {
                                            "products": products,
                                            "count": len(products),
                                            "role": "products",
                                        })
                                        products_emitted = True
                            except (json.JSONDecodeError, TypeError, AttributeError):
                                pass

        # ── Observability: message history + usage + answer (A+B) ──────
        # Everything the model saw and said: the exact prompt, the exact
        # search_products args it emitted, the tool result it received, the
        # streamed answer, and token usage. Truncated to keep traces small.
        try:
            from backend.tracing import trace

            def _summarize(messages) -> list[dict]:
                out = []
                for m in messages:
                    if isinstance(m, ModelRequest):
                        for p in m.parts:
                            if isinstance(p, TextPart):
                                out.append({"role": "user", "content": str(p.content)[:500]})
                            elif isinstance(p, ToolReturnPart):
                                out.append({
                                    "role": "tool_return",
                                    "tool": p.tool_name,
                                    "content": str(p.content)[:500],
                                })
                    elif isinstance(m, ModelResponse):
                        for p in m.parts:
                            if isinstance(p, ToolCallPart):
                                out.append({
                                    "role": "tool_call",
                                    "tool": p.tool_name,
                                    "args": str(p.args)[:500],
                                })
                            elif isinstance(p, TextPart):
                                out.append({"role": "assistant", "content": str(p.content)[:500]})
                return out

            trace("llm.messages", messages=_summarize(result.all_messages()))
            usage = result.usage  # attribute (RunUsage) in pydantic_ai 2.14.x
            if usage is not None:
                trace(
                    "llm.usage",
                    input_tokens=usage.input_tokens,
                    output_tokens=usage.output_tokens,
                    requests=usage.requests,
                )
            trace("llm.answer", text=full_text[:2000])
        except Exception as e:
            print(f"   ⚠  trace (llm) error: {e}")

        # ── Signal completion ─────────────────────────────────────────
        yield f"data: {json.dumps({'type': 'done', 'role': 'assistant'})}\n\n"
