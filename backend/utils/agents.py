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
    "google:gemini-3.1-flash-lite",
    system_prompt=(
        "You are a concise, helpful Shopify store assistant. You help customers "
        "find products in the store's catalog.\n\n"
        "When a user asks about products or wants recommendations, use the "
        "search_products tool. The tool returns live pricing and availability "
        "from Shopify.\n\n"
        "Response style:\n"
        "- Be concise. Short answers, no filler.\n"
        "- For catalog/search questions, list the matching products in one short "
        "line each (name, price, availability). Do NOT describe each product at "
        "length, and do NOT add commentary about stock levels, materials, or "
        "other details unless the user asks about that specific product, tag, "
        "size, or detail.\n"
        "- Go into detail ONLY when the user explicitly asks (e.g. \"tell me more "
        "about X\", \"what sizes does X come in?\", \"is X in stock?\").\n"
        "- Only mention products the tool actually returned. Don't invent "
        "products or pad the answer with unrelated ones; if nothing matches, say "
        "so plainly and suggest rephrasing.\n\n"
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
