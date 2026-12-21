import base64
import hashlib
import hmac
from types import SimpleNamespace

import pytest

from backend.ingestion import transform, webhook_handler as wh


def _sign(body: bytes, secret: str = "test-secret") -> str:
    return base64.b64encode(hmac.new(secret.encode(), body, hashlib.sha256).digest()).decode()


def test_hmac_accepts_shopify_base64_signature():
    body = b'{"id": 1}'
    assert wh.verify_webhook(_sign(body), body, secret="test-secret")


def test_hmac_rejects_hex_and_tampered():
    body = b'{"id": 1}'
    hexdigest = hmac.new(b"test-secret", body, hashlib.sha256).hexdigest()
    assert not wh.verify_webhook(hexdigest, body, secret="test-secret")
    assert not wh.verify_webhook(_sign(body), b'{"id": 2}', secret="test-secret")
    assert not wh.verify_webhook("", body, secret="test-secret")


def test_missing_secret_fails_closed(monkeypatch):
    monkeypatch.setattr(wh, "ALLOW_UNSIGNED_WEBHOOKS", False)
    assert not wh.verify_webhook("anything", b"{}", secret="")


PRODUCT = {
    "admin_graphql_api_id": "gid://shopify/Product/1",
    "title": "Cloud Mattress",
    "body_html": "<p>Soft foam</p>",
    "product_type": "Mattress",
    "vendor": "SleepCo",
    "tags": "foam, queen",
    "handle": "cloud-mattress",
    "status": "active",
    "options": [{"name": "Size", "position": 1, "values": ["Queen", "King"]}],
    "variants": [
        {"admin_graphql_api_id": "gid://shopify/ProductVariant/11", "option1": "Queen",
         "price": "499.00", "inventory_item_id": 111, "title": "Queen"},
        {"admin_graphql_api_id": "gid://shopify/ProductVariant/12", "option1": "King",
         "price": "599.00", "inventory_item_id": 112, "title": "King"},
    ],
}


class FakeClient:
    def __init__(self, points):
        self.points = points
        self.set_payload_calls, self.deleted = [], []

    def scroll(self, **kw):
        return self.points, None

    def set_payload(self, **kw):
        self.set_payload_calls.append(kw)

    def delete(self, **kw):
        self.deleted.append(kw)


def _existing_points(product):
    prod = wh._product_from_payload(product)
    pts = []
    for v in product["variants"]:
        var = wh._variant_from_payload(v, product["options"])
        pts.append(SimpleNamespace(id=transform.gid_to_uuid(var["id"]),
                                   payload=transform.build_metadata(prod, var)))
    return pts


@pytest.fixture
def patched(monkeypatch):
    embedded, upserted = [], []
    monkeypatch.setattr(wh.embed_mod, "embed_batch", lambda texts: embedded.extend(texts) or [[0.1]] * len(texts))
    monkeypatch.setattr(wh.qdrant_store, "upsert_points", lambda pts: upserted.extend(pts))
    return embedded, upserted


def test_variant_options_map_from_option1(patched):
    var = wh._variant_from_payload(PRODUCT["variants"][1], PRODUCT["options"])
    assert var["selectedOptions"] == [{"name": "Size", "value": "King"}]
    assert transform.build_metadata(wh._product_from_payload(PRODUCT), var)["opt_size"] == "King"
    assert var["inventoryItem"]["id"] == "gid://shopify/InventoryItem/112"


def test_price_only_change_takes_fast_path(monkeypatch, patched):
    embedded, upserted = patched
    client = FakeClient(_existing_points(PRODUCT))
    monkeypatch.setattr(wh.qdrant_store, "client", client)
    changed = {**PRODUCT, "variants": [{**v, "price": "1.00"} for v in PRODUCT["variants"]]}
    wh.handle_product_update(changed)
    assert embedded == [] and upserted == []
    assert len(client.set_payload_calls) == 2
    assert client.set_payload_calls[0]["payload"]["price_snapshot"] == "1.00"


def test_title_change_reembeds(monkeypatch, patched):
    embedded, upserted = patched
    monkeypatch.setattr(wh.qdrant_store, "client", FakeClient(_existing_points(PRODUCT)))
    wh.handle_product_update({**PRODUCT, "title": "Cloud Mattress Pro"})
    assert len(embedded) == 2 and len(upserted) == 2
    assert "Cloud Mattress Pro" in embedded[0]


def test_new_product_is_ingested_and_removed_variant_deleted(monkeypatch, patched):
    embedded, _ = patched
    monkeypatch.setattr(wh.qdrant_store, "client", FakeClient([]))
    wh.handle_product_update(PRODUCT)
    assert len(embedded) == 2

    client = FakeClient(_existing_points(PRODUCT))
    monkeypatch.setattr(wh.qdrant_store, "client", client)
    wh.handle_product_update({**PRODUCT, "variants": PRODUCT["variants"][:1]})
    assert client.deleted and client.deleted[0]["points_selector"].points == [
        transform.gid_to_uuid("gid://shopify/ProductVariant/12")
    ]
