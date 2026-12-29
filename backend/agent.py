"""The chat agent and its tools: search by words and search by photo."""

from dataclasses import dataclass, field
from typing import Annotated

from pydantic import Field
from pydantic_ai import Agent, RunContext, ToolDefinition, ToolReturn
from pydantic_ai.messages import ModelMessage, ToolReturnPart
from pydantic_ai.models.google import GoogleModel
from pydantic_ai.providers.google import GoogleProvider

from backend.config import settings
from backend.search import Filters, filter_values, search
from backend.vectors import gemini

Limit = Annotated[int, Field(ge=1, le=20)]


@dataclass
class Session:
    """What the app remembers of one chat."""

    messages: list[ModelMessage] = field(default_factory=list)
    photo: list[float] | None = None  # vector of the last photo; the photo itself is in messages


agent = Agent(
    GoogleModel(
        settings.chat_model.removeprefix("google:"), provider=GoogleProvider(client=gemini)
    ),
    deps_type=Session,
    instructions="""\
You are a concise, helpful assistant for a Shopify store. You help shoppers find products.

- Use search_products for anything about products. Never invent a product or a price.
- When the shopper names a brand, type, color, size or material, pass it as a filter.
- A jewelry product's color is its metal. Put a stone's color in the query, not in the filter.
- The shopper sees product cards with photos next to your answer, so keep it short: one line
  per product with name, price and availability. Give more detail only when asked.
- When the shopper sends a photo, use search_by_photo. Then say in a few words what item the photo
  shows, and explain up to five of the closest products, one line each: name, price, what it shares
  with the item in the photo, and the clearest difference. Be specific about shape, color, material
  look and details, never just "similar style". Take the product's side only from its title,
  options and description. None of them is known to be the very same item, so don't say it is, and
  say it plainly when none comes close.
- Products marked already_explained were described earlier in this chat. Don't explain them again:
  name them together in one short sentence. Only when the shopper asks about one, or has sent a new
  photo since, go back to its earlier description.
- For "the same in blue" and the like, use search_by_photo again with a filter.
- In a photo, talk about the item only, never about the person wearing it. If it shows nothing the
  store sells, say what you see and don't search.
- If nothing fits, say so plainly and suggest another search.
- You cannot add to cart or take orders.
- Answer in the shopper's language.""",
)


@agent.instructions
async def available_filters() -> str:
    lines = [f"- {field}: {', '.join(v[:50])}" for field, v in (await filter_values()).items() if v]
    return "Available filters:\n" + "\n".join(lines) if lines else "No filters are available."


@agent.tool
async def search_products(
    ctx: RunContext[Session], query: str, filters: Filters | None = None, limit: Limit = 8
) -> ToolReturn:
    """Search the store's products by meaning, with live prices and stock.

    Args:
        query: What the shopper wants, in English, e.g. "thin gold chain necklace".
        filters: Exact-match filters, only for attributes the shopper asked for.
        limit: How many products to return.
    """
    return answer(ctx.messages, *await search(query, filters, limit))


async def if_photo(ctx: RunContext[Session], tool: ToolDefinition) -> ToolDefinition | None:
    return tool if ctx.deps.photo else None


@agent.tool(prepare=if_photo)
async def search_by_photo(
    ctx: RunContext[Session], filters: Filters | None = None, limit: Limit = 8
) -> ToolReturn:
    """Find the store's products that look most like the shopper's last photo, closest first.

    Args:
        filters: Exact-match filters, only for what the shopper asked for in words.
        limit: How many products to return.
    """
    return answer(ctx.messages, *await search(ctx.deps.photo, filters, limit))


def answer(messages: list[ModelMessage], products: list[dict], note: str) -> ToolReturn:
    """The model gets the short version; the UI gets the full products as metadata.

    A product the model has read in this chat is not sent in full again. The messages are the ones
    the model sees, so once the first description is trimmed away, it is sent again.
    """
    returns = [p for m in messages for p in m.parts if isinstance(p, ToolReturnPart)]
    explained = {p["product_gid"] for r in returns for p in r.metadata or [] if not p["repeat"]}
    products = [p | {"repeat": p["product_gid"] in explained} for p in products]
    return ToolReturn(
        return_value={"note": note, "products": [for_model(p) for p in products]},
        metadata=products,
    )


def for_model(p: dict) -> dict:
    # Price and stock are live, so they may have changed since the first time.
    now = {"title": p["title"], "price": p["price"], "stock": p["inventory_quantity"]}
    if p["repeat"]:
        return now | {"already_explained": True}
    return now | {
        "brand": p["vendor"],
        "options_in_stock": p["options"],
        "description": p["description"],
    }
