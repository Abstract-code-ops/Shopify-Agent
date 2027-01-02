import json
import os

os.environ |= {
    "GEMINI_API_KEY": "test",
    "SHOPIFY_STORE_URL": "test.myshopify.com",
    "SHOPIFY_CLIENT_ID": "id",
    "SHOPIFY_CLIENT_SECRET": "secret",
    "QDRANT_URL": ":memory:",
    "EMBEDDING_DIM": "3",
    "LOGFIRE_TOKEN": "",
}

import httpx  # noqa: E402
import pytest  # noqa: E402

from backend import catalog, chat, search, shopify, vectors  # noqa: E402


def make_product(n: int, title: str, color: str, price: str = "10.00", **extra) -> dict:
    return {
        "id": f"gid://shopify/Product/{n}",
        "handle": f"p{n}",
        "title": title,
        "description": f"A {color} {title}",
        "productType": "Necklace",
        "vendor": "Acme",
        "tags": ["gift"],
        "status": "ACTIVE",
        "category": {"fullName": "Jewelry > Necklaces"},
        "featuredMedia": {"preview": {"image": {"url": f"https://cdn/{n}.jpg"}}},
        "variants": {
            "nodes": [
                {
                    "id": f"gid://shopify/ProductVariant/{n}",
                    "sku": f"S{n}",
                    "title": color,
                    "price": price,
                    "compareAtPrice": None,
                    "availableForSale": True,
                    "inventoryQuantity": 5,
                    "selectedOptions": [{"name": "Colour", "value": color}],
                }
            ]
        },
    } | extra


def with_sizes(product: dict, **stock: int) -> dict:
    """with_sizes(shoe, UK7=3, UK8=0): one variant per size."""
    [variant] = product["variants"]["nodes"]
    product["variants"]["nodes"] = [
        variant
        | {
            "id": f"{variant['id']}-{size}",
            "availableForSale": quantity > 0,
            "inventoryQuantity": quantity,
            "selectedOptions": [
                *variant["selectedOptions"],
                {"name": "Size", "value": f"UK {size[2:]} / EU {int(size[2:]) + 34}"},
            ],
        }
        for size, quantity in stock.items()
    ]
    return product


class FakeShopify:
    """Stands in for the Admin API: tokens, products and live prices."""

    def __init__(self):
        self.products: dict[str, dict] = {}
        self.created: list[dict] = []
        self.tokens_issued = 0
        self.valid_token = ""
        self.fail_next: list[httpx.Response] = []
        self.down = False

    def add(self, *products: dict) -> list[dict]:
        self.products |= {p["id"]: p for p in products}
        return list(products)

    def handle(self, request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/oauth/access_token"):
            self.tokens_issued += 1
            self.valid_token = f"token-{self.tokens_issued}"
            return httpx.Response(200, json={"access_token": self.valid_token, "expires_in": 86399})
        if self.down:
            return httpx.Response(400, text="down")
        if self.fail_next:
            return self.fail_next.pop(0)
        if request.headers["X-Shopify-Access-Token"] != self.valid_token:
            return httpx.Response(401)
        body = json.loads(request.content)
        variables = body["variables"]
        if "locations(" in body["query"]:
            return httpx.Response(200, json={"data": {"locations": {"nodes": [{"id": "loc"}]}}})
        if "productSet(" in body["query"]:
            errors = [{"message": "bad title"}] if "bad" in variables["input"]["title"] else []
            if not errors:
                self.created.append(variables["input"])
            return httpx.Response(200, json={"data": {"productSet": {"userErrors": errors}}})
        if "productUpdate(" in body["query"]:
            product = variables["product"]
            self.products[product["id"]] |= product
            return httpx.Response(200, json={"data": {"productUpdate": {"userErrors": []}}})
        if "productDelete(" in body["query"]:
            gid = variables["id"]
            self.created = [p for p in self.created if f"gid://{p['handle']}" != gid]
            return httpx.Response(200, json={"data": {"productDelete": {"userErrors": []}}})
        if "nodes { id handle }" in body["query"]:
            page = {"hasNextPage": False, "endCursor": None}
            nodes = [{"id": f"gid://{p['handle']}", "handle": p["handle"]} for p in self.created]
            return httpx.Response(
                200, json={"data": {"products": {"nodes": nodes, "pageInfo": page}}}
            )
        if "nodes(ids:" in body["query"]:
            variants = {v["id"]: v for p in self.products.values() for v in p["variants"]["nodes"]}
            found = [(variants | self.products).get(i) for i in variables["ids"]]
            return httpx.Response(200, json={"data": {"nodes": found}})
        if "product(id:" in body["query"]:
            return httpx.Response(
                200, json={"data": {"product": self.products.get(variables["id"])}}
            )
        nodes = list(self.products.values())
        start = int(variables["cursor"] or 0)
        end = start + variables["size"]
        page = {"hasNextPage": end < len(nodes), "endCursor": str(end)}
        return httpx.Response(
            200, json={"data": {"products": {"nodes": nodes[start:end], "pageInfo": page}}}
        )


@pytest.fixture(autouse=True)
async def store(monkeypatch):
    """A fresh store, database and set of caches for every test."""
    fake = FakeShopify()
    client = httpx.AsyncClient(transport=httpx.MockTransport(fake.handle))
    monkeypatch.setattr(shopify, "http", client)
    monkeypatch.setattr(shopify, "_token", "")
    monkeypatch.setattr(shopify.graphql.retry, "wait", lambda _: 0)
    shopify._live_cache.clear()
    search._values_cache.clear()
    chat.sessions.clear()
    chat.limiter.reset()
    await vectors.qdrant.delete_collection(vectors.COLLECTION)
    await vectors.ensure_collection()
    return fake


@pytest.fixture(autouse=True)
def embedded(monkeypatch) -> list[str]:
    """Fake embeddings: gold, silver and everything else point in different directions."""
    texts: list[str] = []

    async def embed(batch):
        texts.extend(batch)
        return [
            [1.0, 0.1, 0.1]
            if "gold" in t.lower()
            else [0.1, 1.0, 0.1]
            if "silver" in t.lower()
            else [0.1, 0.1, 1.0]
            for t in batch
        ]

    async def embed_urls(urls):
        texts.extend(urls)
        return [[1.0] + [0.0] * 767 for _ in urls]

    monkeypatch.setattr(catalog, "embed", embed)
    monkeypatch.setattr(catalog, "embed_urls", embed_urls)
    monkeypatch.setattr(search, "embed", embed)
    return texts
