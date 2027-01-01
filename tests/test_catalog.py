import base64
import hashlib
import hmac
import json

from conftest import make_product
from httpx import ASGITransport, AsyncClient, ConnectError

from backend import catalog
from backend.main import app
from backend.vectors import COLLECTION, qdrant
from pipelines import ingest


async def stored() -> dict:
    points, _ = await qdrant.scroll(COLLECTION, limit=200)
    return {p.payload["product_gid"].split("/")[-1]: p.payload for p in points}


async def test_ingest_pages_through_the_store_and_skips_unchanged(store, embedded):
    store.add(*(make_product(n, f"Chain {n}", "Gold") for n in range(120)))
    await ingest.main()
    assert len(await stored()) == 120 and len(embedded) == 240  # a text and a photo each
    await ingest.main()
    assert len(embedded) == 240


async def test_price_change_updates_without_embedding_again(embedded):
    await catalog.index_products([make_product(1, "Chain", "Gold")])
    await catalog.index_products([make_product(1, "Chain", "Gold", price="99.00")])
    assert (await stored())["1"]["variants"][0]["price"] == "99.00" and len(embedded) == 2
    await catalog.index_products([make_product(1, "New chain", "Gold")])
    assert (await stored())["1"]["title"] == "New chain" and len(embedded) == 4


async def test_photo_that_arrives_later_is_picked_up():
    async def vectors():
        points, _ = await qdrant.scroll(COLLECTION, with_vectors=True)
        return set(points[0].vector)

    await catalog.index_products([make_product(1, "Chain", "Gold", featuredMedia=None)])
    assert await vectors() == {"text"}
    await catalog.index_products([make_product(1, "Chain", "Gold")])
    assert await vectors() == {"text", "image"}


async def test_draft_products_and_removed_variants_are_taken_out():
    await catalog.index_products([make_product(1, "A", "Gold"), make_product(2, "B", "Gold")])
    await catalog.index_products(
        [
            make_product(1, "A", "Gold", status="DRAFT"),
            make_product(2, "B", "Gold", variants={"nodes": []}),
        ]
    )
    assert await stored() == {}


async def post_webhook(product_id: int, secret: str = "secret"):
    body = json.dumps({"id": product_id}).encode()
    signed = base64.b64encode(hmac.new(secret.encode(), body, hashlib.sha256).digest())
    async with AsyncClient(transport=ASGITransport(app), base_url="http://test") as client:
        return await client.post(
            "/webhooks/shopify", content=body, headers={"X-Shopify-Hmac-Sha256": signed.decode()}
        )


async def test_webhook_adds_and_removes_products(store):
    store.add(make_product(1, "Chain", "Gold"))
    assert (await post_webhook(1)).status_code == 200
    assert "1" in await stored()
    store.products.clear()
    assert (await post_webhook(1)).status_code == 200
    assert await stored() == {}


async def test_webhook_with_wrong_signature_is_refused(store):
    store.add(make_product(1, "Chain", "Gold"))
    assert (await post_webhook(1, secret="wrong")).status_code == 401
    assert await stored() == {}


async def test_ingest_survives_a_lost_connection(store, monkeypatch):
    working, failures = catalog.embed, [ConnectError("Temporary failure in name resolution")]

    async def flaky(texts):
        if failures:
            raise failures.pop()
        return await working(texts)

    monkeypatch.setattr(catalog, "embed", flaky)
    monkeypatch.setattr(ingest.index_group.retry, "wait", lambda _: 0)
    store.add(make_product(1, "Chain", "Gold"))
    await ingest.main()
    assert len(await stored()) == 1


async def test_ingest_waits_for_photos_shopify_is_still_fetching(store, embedded, monkeypatch):
    arrived = {"preview": {"image": {"url": "https://cdn/2.jpg"}}}
    fetching = {"preview": {"image": None}}
    store.add(
        make_product(1, "Chain", "Gold"),
        make_product(2, "Ring", "Gold", featuredMedia=fetching),
        make_product(3, "Bangle", "Gold", featuredMedia=None),
    )
    sleeps = []

    async def sleep(seconds):
        sleeps.append(seconds)
        if len(sleeps) == 3:
            store.products["gid://shopify/Product/2"]["featuredMedia"] = arrived

    monkeypatch.setattr(ingest.asyncio, "sleep", sleep)
    await ingest.main()
    photos = {n: p["image_url"] for n, p in (await stored()).items()}
    assert photos == {"1": "https://cdn/1.jpg", "2": "https://cdn/2.jpg", "3": None}
    assert len(embedded) == 5  # each text once: a late photo doesn't pay for its text again
    assert len(sleeps) == 3 + ingest.GIVE_UP_AFTER


async def test_ingest_fetches_the_next_group_while_one_is_embedded(store, monkeypatch):
    running, most = 0, 0

    async def index(products):
        nonlocal running, most
        running += 1
        most = max(most, running)
        await ingest.asyncio.sleep(0.02)
        running -= 1
        return len(products)

    monkeypatch.setattr(ingest, "index_group", index)
    store.add(*(make_product(n, f"Chain {n}", "Gold") for n in range(260)))
    await ingest.main()
    assert most == 2
