import pytest
from conftest import make_product, with_sizes
from httpx import ASGITransport, AsyncClient

from backend import catalog, shop
from backend.main import app


@pytest.fixture(autouse=True)
async def products(store):
    shoe = make_product(3, "Black shoe", "Black", tags=["men"], productType="Boots", vendor="Best")
    await catalog.index_products(
        store.add(
            make_product(1, "Gold chain", "Gold", tags=["women"]),
            make_product(2, "Silver chain", "Silver", tags=["women"]),
            with_sizes(shoe, UK7=3, UK8=0),
        )
    )


async def get(path: str, **params):
    async with AsyncClient(transport=ASGITransport(app), base_url="http://test") as client:
        return await client.get(path, params=params)


async def test_listing_has_products_and_counts():
    page = (await get("/api/products", tags="women")).json()
    assert {p["title"] for p in page["products"]} == {"Gold chain", "Silver chain"}
    assert page["total"] == 2 and page["after"] is None
    # What else fits the women's department, and the other departments to switch to.
    assert {"value": "Gold", "count": 1} in page["filters"]["color"]
    assert "Black" not in [c["value"] for c in page["filters"]["color"]]
    assert {t["value"]: t["count"] for t in page["filters"]["tags"]} == {"women": 2, "men": 1}


async def test_listing_continues_where_it_stopped(monkeypatch):
    monkeypatch.setattr(shop, "PAGE_SIZE", 2)
    first = (await get("/api/products")).json()
    second = (await get("/api/products", after=first["after"])).json()
    titles = [p["title"] for p in first["products"] + second["products"]]
    assert sorted(titles) == ["Black shoe", "Gold chain", "Silver chain"]
    assert second["after"] is None


async def test_listing_leaves_out_a_size_that_is_sold_out():
    assert len((await get("/api/products", size="UK 7")).json()["products"]) == 1
    assert (await get("/api/products", size="UK 8")).json()["products"] == []


async def test_product_with_live_prices_sizes_and_similar_ones(store):
    store.products["gid://shopify/Product/3"]["variants"]["nodes"][0]["price"] = "12.50"
    product = (await get("/api/products/3")).json()
    assert product["title"] == "Black shoe" and product["price_is_stale"] is False
    assert [
        (v["options"]["Size"], v["price"], v["available_for_sale"]) for v in product["variants"]
    ] == [
        ("UK 7 / EU 41", "12.50", True),
        ("UK 8 / EU 42", "10.00", False),
    ]
    assert {p["title"] for p in product["similar"]} == {"Gold chain", "Silver chain"}


async def test_product_when_shopify_is_down(store):
    store.down = True
    product = (await get("/api/products/1")).json()
    assert product["price_is_stale"] is True and product["variants"][0]["price"] == "10.00"


async def test_product_page_is_ready_for_link_previews(store, monkeypatch, tmp_path):
    (tmp_path / "product.html").write_text("<head><title>Product</title></head>")
    monkeypatch.setattr(shop, "UI", tmp_path)
    await catalog.index_products(store.add(make_product(4, 'A "7" <b>ring', "Gold")))
    page = await get("/products/4")
    assert page.status_code == 200 and "https://cdn/4.jpg" in page.text
    assert "A &quot;7&quot; &lt;b&gt;ring" in page.text and "<b>" not in page.text


async def test_unknown_product(monkeypatch, tmp_path):
    (tmp_path / "product.html").write_text("<head></head>")
    monkeypatch.setattr(shop, "UI", tmp_path)
    assert (await get("/api/products/99")).status_code == 404
    assert (await get("/products/99")).status_code == 404
