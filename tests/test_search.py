import pytest
from conftest import make_product

from backend import catalog
from backend.search import Filters, search


@pytest.fixture(autouse=True)
async def products(store):
    return await catalog.index_products(
        store.add(
            make_product(1, "Gold chain", "Gold"),
            make_product(2, "Silver chain", "Silver"),
            make_product(3, "Leather cord", "Brown"),
        )
    )


def titles(result):
    return [p["title"] for p in result[0]]


async def test_closest_product_first_with_live_price(store):
    store.products["gid://shopify/Product/1"]["variants"]["nodes"][0]["price"] = "12.50"
    result = await search("gold necklace", None, 2)
    assert titles(result)[0] == "Gold chain" and len(result[0]) == 2
    assert result[0][0]["price"] == "12.50" and result[0][0]["price_is_stale"] is False


async def test_filter_ignores_case():
    products, note = await search("gold", Filters(color="silver"), 8)
    assert titles((products, note)) == ["Silver chain"] and note == ""


async def test_unknown_filter_is_dropped_and_reported():
    products, note = await search("gold", Filters(color="Purple"), 8)
    assert len(products) == 3 and "color=Purple" in note and products[0]["filters_dropped"]


async def test_sold_out_products_are_hidden(store):
    store.products["gid://shopify/Product/1"]["variants"]["nodes"][0]["availableForSale"] = False
    assert "Gold chain" not in titles(await search("gold", None, 8))
    products, note = await search("gold", Filters(color="Gold"), 8)
    assert len(products) == 2 and "closest without them" in note


async def test_shopify_down_falls_back_to_last_known_price(store):
    store.down = True
    products, _ = await search("gold", None, 8)
    assert products[0]["price"] == "10.00" and products[0]["price_is_stale"] is True
