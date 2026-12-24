import httpx
import pytest

from backend import shopify

QUERY = "query { product(id: $id) }"


async def test_token_is_reused_until_it_expires(store, monkeypatch):
    await shopify.graphql(QUERY, id="x")
    await shopify.graphql(QUERY, id="x")
    assert store.tokens_issued == 1
    monkeypatch.setattr(shopify, "_token_expires", 0)
    await shopify.graphql(QUERY, id="x")
    assert store.tokens_issued == 2


async def test_rejected_token_is_replaced(store):
    await shopify.graphql(QUERY, id="x")
    store.valid_token = "rotated"
    await shopify.graphql(QUERY, id="x")
    assert store.tokens_issued == 2


async def test_throttling_is_retried_but_real_errors_are_not(store):
    store.fail_next = [
        httpx.Response(200, json={"errors": [{"extensions": {"code": "THROTTLED"}}]}),
        httpx.Response(503),
    ]
    assert await shopify.graphql(QUERY, id="x") == {"product": None}
    store.fail_next = [httpx.Response(200, json={"errors": [{"message": "bad field"}]})]
    with pytest.raises(shopify.ShopifyError, match="bad field"):
        await shopify.graphql(QUERY, id="x")
