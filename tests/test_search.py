import pytest
from conftest import make_product, with_sizes

from backend import catalog, shopify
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


async def test_color_and_size_outlast_the_other_filters(store):
    """No red one of that type: better another red one than any product of that type."""
    boots = make_product(9, "Red boot", "Red", productType="Boots")
    await catalog.index_products(store.add(boots))
    products, note = await search("gold", Filters(color="Red", product_type="Necklace"), 8)
    assert titles((products, note)) == ["Red boot"] and "left out: product_type=Necklace." in note


async def test_sold_out_products_are_hidden(store):
    store.products["gid://shopify/Product/1"]["variants"]["nodes"][0]["availableForSale"] = False
    assert "Gold chain" not in titles(await search("gold", None, 8))
    products, note = await search("gold", Filters(color="Gold"), 8)
    assert len(products) == 2 and "left out: color=Gold" in note


async def test_shopify_down_falls_back_to_last_known_price(store):
    store.down = True
    products, _ = await search("gold", None, 8)
    assert products[0]["price"] == "10.00" and products[0]["price_is_stale"] is True


async def test_a_shoe_with_many_sizes_is_one_result_with_the_sizes_in_stock(store):
    shoe = with_sizes(make_product(9, "Loafer", "Black"), UK7=3, UK8=0, UK9=2)
    await catalog.index_products(store.add(shoe))
    products, _ = await search("loafer", Filters(color="Black"), 8)
    assert len(products) == 1 and products[0]["inventory_quantity"] == 5
    assert products[0]["options"]["Size"] == ["UK 7 / EU 41", "UK 9 / EU 43"]


async def test_size_filter_needs_that_size_in_stock(store):
    shoe = with_sizes(make_product(9, "Loafer", "Black"), UK7=3, UK8=0)
    await catalog.index_products(store.add(shoe))
    products, note = await search("loafer", Filters(size="eu 41"), 8)
    assert titles((products, note)) == ["Loafer"] and products[0]["inventory_quantity"] == 3
    products, note = await search("loafer", Filters(size="UK 8"), 8)
    assert "left out: size=UK 8" in note


async def test_budget_looks_past_the_closest_and_uses_the_live_price(store):
    dear = [make_product(n, f"Gold chain {n}", "Gold", "900.00") for n in range(10, 40)]
    await catalog.index_products(store.add(*dear))
    products, note = await search("gold", Filters(color="Gold", max_price=300), 8)
    assert titles((products, note)) == ["Gold chain"] and note == ""
    store.products["gid://shopify/Product/1"]["variants"]["nodes"][0]["price"] = "301.00"
    shopify._live_cache.clear()
    products, note = await search("gold", Filters(color="Gold", max_price=300), 8)
    assert "Gold chain" not in titles((products, note)) and "left out: color=Gold" in note
