"""
agents.py — Pydantic AI agent with Shopify product search tool.

Registers search_products as a callable tool the LLM can invoke
mid-conversation via function/tool calling.
"""

import json
import os
from typing import Any

import dotenv
from fastapi.responses import StreamingResponse
from pydantic_ai import Agent, Tool

from backend.utils.chatStreamer import stream_chat_response

dotenv.load_dotenv()

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
if not GEMINI_API_KEY:
    raise ValueError("GEMINI_API_KEY environment variable not set")

# ── Import tool function ────────────────────────────────────────────────

from backend.tools.search_products import search_products, TOOL_DEFINITION

# ── Agent setup ─────────────────────────────────────────────────────────

agent = Agent(
    "google-gla:gemini-2.0-flash",
    system_prompt=(
        "You are a helpful Shopify store assistant. You can search products, "
        "answer questions about the store's catalog, and help customers find "
        "what they're looking for.\n\n"
        "When a user asks about products or wants recommendations, use the "
        "search_products tool. The tool returns live pricing and availability "
        "from Shopify.\n\n"
        "Present product results clearly: mention the product name, price, "
        "availability, and a brief description. When multiple results are "
        "returned, present them as a ranked list.\n\n"
        "If the search fails or returns errors, let the user know and suggest "
        "rephrasing their query.\n\n"
        "IMPORTANT: This agent is read-only. Do NOT attempt to add items to "
        "cart or process checkout — cart integration is a future feature."
    ),
    output_type=str,
    tools=[
        Tool(
            function=search_products,
            takes_ctx=False,
            name="search_products",
            description=TOOL_DEFINITION["description"],
        )
    ],
)


# ── Public API ──────────────────────────────────────────────────────────

def answer_question(question: str) -> StreamingResponse:
    """
    Answer a user question using the agent.
    Returns a StreamingResponse that SSE-streams the response tokens.
    
    The agent may invoke the search_products tool mid-conversation,
    which pauses streaming, executes the tool, then resumes streaming
    with the enriched response.
    """
    return StreamingResponse(
        stream_chat_response(agent, question),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
