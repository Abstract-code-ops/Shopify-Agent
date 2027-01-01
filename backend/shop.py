"""The store: a page to browse the catalog and a page for each product.

Shopify hides the pages of a development store behind a password, so the app has its own.
"""

import asyncio
from html import escape
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse
from qdrant_client import models

from backend.catalog import point_id
from backend.chat import limiter
from backend.search import Filters, card, live_variants, similar
from backend.vectors import COLLECTION, OPTION_FILTERS, match, qdrant

UI = Path("frontend/out")  # built by the Dockerfile; in development Next.js serves it
PAGE_SIZE = 24
SHOP_FILTERS = ("tags", "product_type", "color", "size", "vendor")

router = APIRouter()


class Listing(Filters):
    after: str | None = None  # where the previous page of results ended


@router.get("/api/products")
@limiter.limit("60/minute")
async def listing(request: Request, asked: Annotated[Listing, Query()]) -> dict:
    """One page of products, and for each filter the values left to choose from, with counts."""
    chosen = asked.model_dump(exclude_none=True, exclude={"after", "max_price"})

    def where(fields: dict) -> models.Filter:
        return models.Filter(must=[match(f, v) for f, v in fields.items()])

    (points, after), total, *facets = await asyncio.gather(
        qdrant.scroll(COLLECTION, where(chosen), limit=PAGE_SIZE, offset=asked.after),
        qdrant.count(COLLECTION, where(chosen)),
        *(
            # Without the filter itself, so another color can be chosen instead.
            qdrant.facet(COLLECTION, f, where({k: v for k, v in chosen.items() if k != f}), 100)
            for f in SHOP_FILTERS
        ),
    )
    payloads = [point.payload for point in points]
    all_variants, stale = await live_variants(payloads)
    options = {f: v for f, v in chosen.items() if f in OPTION_FILTERS}
    cards = [card(p, v, stale, options) for p, v in zip(payloads, all_variants, strict=True)]
    return {
        "products": [c for c in cards if c],
        "after": after,
        "total": total.count,
        "filters": {
            field: [{"value": hit.value, "count": hit.count} for hit in facet.hits if hit.value]
            for field, facet in zip(SHOP_FILTERS, facets, strict=True)
        },
    }


@router.get("/api/products/{number}")
@limiter.limit("60/minute")
async def product(request: Request, number: int) -> dict:
    """The product with its sizes, live prices and the six products that look most like it."""
    found = await find(number)
    if not found:
        raise HTTPException(404, "The store no longer has that product")
    ([variants], stale), (alike, *_) = await asyncio.gather(
        live_variants([found]), similar(found["product_gid"], None, 6)
    )
    return found | {"variants": variants, "price_is_stale": stale, "similar": alike}


@router.get("/shop")
async def shop_page() -> FileResponse:
    return FileResponse(UI / "shop.html")


@router.get("/products/{number}")
async def product_page(number: int) -> HTMLResponse:
    """The product page. Its name and photo are in the HTML, for previews on LinkedIn and others."""
    html, found = (UI / "product.html").read_text(), await find(number)
    if not found:
        return HTMLResponse(html, 404)
    about = {
        "title": found["title"],
        "description": found["description"][:200],
        "image": found["image_url"] or "",
    }
    tags = "".join(f'<meta property="og:{k}" content="{escape(v)}"/>' for k, v in about.items())
    return HTMLResponse(html.replace("</head>", tags + "</head>", 1))


async def find(number: int) -> dict | None:
    found = await qdrant.retrieve(COLLECTION, [point_id(f"gid://shopify/Product/{number}")])
    return found[0].payload if found else None
