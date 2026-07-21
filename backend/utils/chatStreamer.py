"""
chatStreamer.py — SSE streaming for the pydantic_ai agent with tool call support.

Streams text tokens as SSE data events. Tool calls are handled transparently
by pydantic_ai — text streaming pauses during tool execution and resumes
with the enriched response.
"""

import json
from typing import Any

from pydantic_ai import Agent, ModelRetry, UnexpectedModelBehavior
from pydantic_ai.messages import (
    ModelMessage,
    ModelRequest,
    ModelResponse,
    UserPromptPart,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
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
    2. When a tool is called, a 'tool_call' event is emitted with the tool name + args.
    3. When a tool returns, a 'tool_return' event is emitted with results.
    4. If a tool returns product data, a 'products' event is emitted with structured data
       so the frontend can render product cards.
    5. A 'done' event signals completion.

    Yields SSE-formatted strings.
    """
    # Track whether we're mid-tool-call to send appropriate status
    tool_call_active = False

    async with agent.run_stream(user_message) as result:
        # The stream_text method handles tool calls transparently:
        # text is streamed, tool calls are executed server-side,
        # and the model resumes generating after the tool result.
        async for node in result.stream():
            if isinstance(node, ModelResponse):
                for part in node.parts:
                    if isinstance(part, TextPart):
                        yield _make_event("text", {
                            "content": part.content,
                            "role": "assistant",
                            "delta": True,
                        })
                        tool_call_active = False
                    elif isinstance(part, ToolCallPart):
                        # Tool was called by the model
                        tool_name = part.tool_name
                        tool_args = part.args
                        yield _make_event("tool_call", {
                            "tool": tool_name,
                            "args": tool_args,
                            "role": "tool_call",
                        })
                        tool_call_active = True

            elif isinstance(node, ModelRequest):
                for part in node.parts:
                    if isinstance(part, ToolReturnPart):
                        # Tool returned a result
                        tool_name = part.tool_name
                        raw_content = part.content

                        # Parse content for structured data (product results)
                        content_str = str(raw_content)
                        yield _make_event("tool_return", {
                            "tool": tool_name,
                            "content": content_str[:500],
                            "role": "tool_return",
                        })

                        # If the tool returned product data, emit a products event
                        # for the frontend to render as cards
                        try:
                            if isinstance(raw_content, str):
                                parsed = json.loads(raw_content)
                            else:
                                parsed = raw_content

                            if isinstance(parsed, list) and len(parsed) > 0:
                                # Clean up: remove error-only results
                                products = [p for p in parsed if "error" not in p]
                                if products:
                                    yield _make_event("products", {
                                        "products": products,
                                        "count": len(products),
                                        "role": "products",
                                    })
                        except (json.JSONDecodeError, TypeError, AttributeError):
                            pass  # Not structured product data, that's fine

                    elif isinstance(part, UserPromptPart):
                        # This is the original user message echoed back — skip
                        pass

        # Stream is complete
        yield f"data: {json.dumps({'type': 'done', 'role': 'assistant'})}\n\n"
