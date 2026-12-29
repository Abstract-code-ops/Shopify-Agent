"""The chat agent and its one tool."""

from typing import Annotated

from pydantic import Field
from pydantic_ai import Agent, ToolReturn
from pydantic_ai.models.google import GoogleModel
from pydantic_ai.providers.google import GoogleProvider

from backend.config import settings
from backend.search import Filters, filter_values, search
from backend.vectors import gemini

agent = Agent(
    GoogleModel(
        settings.chat_model.removeprefix("google:"), provider=GoogleProvider(client=gemini)
    ),
    instructions="""\
You are a concise, helpful assistant for a Shopify store. You help shoppers find products.

- Use search_products for anything about products. Never invent a product or a price.
- When the shopper names a brand, type, color, size or material, pass it as a filter.
- A jewelry product's color is its metal. Put a stone's color in the query, not in the filter.
- The shopper sees product cards with photos next to your answer, so keep it short: one line
  per product with name, price and availability. Give more detail only when asked.
- If nothing fits, say so plainly and suggest another search.
- You cannot add to cart or take orders.
- Answer in the shopper's language.""",
)


@agent.instructions
async def available_filters() -> str:
    lines = [f"- {field}: {', '.join(v[:50])}" for field, v in (await filter_values()).items() if v]
    return "Available filters:\n" + "\n".join(lines) if lines else "No filters are available."


@agent.tool_plain
async def search_products(
    query: str, filters: Filters | None = None, limit: Annotated[int, Field(ge=1, le=20)] = 8
) -> ToolReturn:
    """Search the store's products by meaning, with live prices and stock.

    Args:
        query: What the shopper wants, in English, e.g. "thin gold chain necklace".
        filters: Exact-match filters, only for attributes the shopper asked for.
        limit: How many products to return.
    """
    products, note = await search(query, filters, limit)
    # The model gets the short version; the UI gets the full products as metadata.
    return ToolReturn(
        return_value={
            "note": note,
            "products": [
                {
                    "title": p["title"],
                    "brand": p["vendor"],
                    "price": p["price"],
                    "stock": p["inventory_quantity"],
                    "options_in_stock": p["options"],
                    "description": p["description"],
                }
                for p in products
            ],
        },
        metadata=products,
    )
