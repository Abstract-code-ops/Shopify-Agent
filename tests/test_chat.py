import base64
import json
from io import BytesIO

import pytest
from conftest import make_product
from httpx import ASGITransport, AsyncClient
from PIL import Image
from pydantic_ai import BinaryContent
from pydantic_ai.messages import ModelRequest, ToolReturnPart, UserPromptPart
from pydantic_ai.models.function import DeltaToolCall, FunctionModel
from qdrant_client import models

from backend import catalog, chat, photos, shopify, vectors
from backend.agent import agent
from backend.main import app


async def fake_model(messages, info):
    """Searches once per user message, by photo when it can, then answers."""
    fake_model.tools = [t.name for t in info.function_tools]
    [text, *_] = [p.content[0] for p in messages[-1].parts if isinstance(p, UserPromptPart)] or [""]
    returns = [p for p in messages[-1].parts if isinstance(p, ToolReturnPart)]
    if returns:
        fake_model.saw = returns[0].content
        yield "Here you "
        yield "go."
    elif text.startswith("similar to #"):
        args = json.dumps({"product_id": text.split()[-1]})
        yield {0: DeltaToolCall("search_similar", args, tool_call_id="c1")}
    elif "search_by_photo" in fake_model.tools:
        [prompt] = [p for p in messages[-1].parts if isinstance(p, UserPromptPart)]
        fake_model.photos = [c for c in prompt.content if isinstance(c, BinaryContent)]
        args = json.dumps({"limit": 1} | fake_model.sees)
        yield {0: DeltaToolCall("search_by_photo", args, tool_call_id="c1")}
    else:
        call = DeltaToolCall("search_products", '{"query": "gold", "limit": 1}', tool_call_id="c1")
        yield {0: call}


fake_model.sees = {"photo_shows": "one whole item"}


async def send(
    message: str = "gold chain?", session_id: str = "s", ip: str = "1.1.1.1", photo: bytes = b""
):
    body = {"message": message, "session_id": session_id}
    if photo:
        body["photo"] = base64.b64encode(photo).decode()
    async with AsyncClient(transport=ASGITransport(app), base_url="http://test") as client:
        response = await client.post(
            "/api/chat",
            json=body,
            headers={"X-Forwarded-For": f"9.9.9.9, {ip}"},
        )
    if response.status_code != 200:
        return response.status_code
    return [json.loads(chunk[6:]) for chunk in response.text.split("\n\n") if chunk]


@pytest.fixture(autouse=True)
async def model(store):
    await catalog.index_products(store.add(make_product(1, "Gold chain", "Gold")))
    with agent.override(model=FunctionModel(stream_function=fake_model)):
        yield


async def test_each_reply_reports_its_cost(monkeypatch):
    [usage] = [e for e in await send() if e["type"] == "usage"]
    assert usage["model"] == chat.settings.chat_model and 0 < usage["cost"] < 0.01
    monkeypatch.setattr(chat.settings, "chat_model", "not-in-the-price-list")
    [usage] = [e for e in await send() if e["type"] == "usage"]
    assert usage["cost"] is None


async def test_health_counts_the_products():
    async with AsyncClient(transport=ASGITransport(app), base_url="http://test") as client:
        assert (await client.get("/health")).json() == {"status": "ok", "products": 1}


async def test_events_arrive_in_the_order_things_happen():
    events = await send()
    assert [e["type"] for e in events] == [
        "tool_call", "products", "text", "text", "usage", "done",
    ]  # fmt: skip
    assert events[1]["id"] == events[0]["id"] and events[1]["ms"] >= 0
    assert events[4]["calls"] == 2 and events[4]["input"] > 0
    assert events[0]["args"]["query"] == "gold"
    assert events[1]["products"][0]["image_url"] == "https://cdn/1.jpg"
    # The model gets the short version, without photos and ids.
    assert set(fake_model.saw["products"][0]) == {
        "link", "brand", "price", "stock", "options_in_stock", "description",
    }  # fmt: skip


async def test_conversation_is_remembered_per_session():
    await send(session_id="a")
    await send(session_id="a")
    await send(session_id="b")
    assert len(chat.sessions["a"].messages) == 8 and len(chat.sessions["b"].messages) == 4


async def test_long_history_is_cut_at_a_user_message(monkeypatch):
    monkeypatch.setattr(chat.settings, "session_max_messages", 6)
    for _ in range(3):
        await send()
    kept = chat.sessions["s"].messages
    assert len(kept) == 4 and isinstance(kept[0], ModelRequest)
    assert kept[0].parts[0].part_kind == "user-prompt"


async def test_failure_sends_an_error_event(monkeypatch):
    async def broken(messages, info):
        raise RuntimeError("secret detail")
        yield

    with agent.override(model=FunctionModel(stream_function=broken)):
        events = await send()
    assert [e["type"] for e in events] == ["error", "done"]
    assert "secret" not in events[0]["message"]


async def test_limits():
    assert await send(message="x" * 2001) == 422
    codes = [await send() for _ in range(20)]
    assert 429 not in codes
    assert await send() == 429
    assert await send(ip="2.2.2.2") != 429


async def test_a_product_is_sent_in_full_once(store):
    await send()
    assert fake_model.saw["products"][0]["description"]
    store.products["gid://shopify/Product/1"]["variants"]["nodes"][0]["price"] = "8.00"
    shopify._live_cache.clear()
    for _ in range(2):  # a reminder doesn't count as the explanation, nor as a new product
        events = await send()
        assert fake_model.saw["products"] == [
            {
                "link": "[Gold chain](#1)",
                "price": "AED 8.00",
                "stock": 5,
                "already_explained": True,
            }
        ]
        assert events[1]["products"][0]["image_url"]  # the shopper still sees the whole card
    await send(session_id="another chat")
    assert fake_model.saw["products"][0]["description"]


async def test_a_forgotten_product_is_sent_in_full_again(monkeypatch):
    monkeypatch.setattr(chat.settings, "session_max_messages", 4)
    sent_in_full = []
    for _ in range(4):
        await send()
        sent_in_full.append("description" in fake_model.saw["products"][0])
    assert sent_in_full == [True, False, True, False]


def photo_file(kind: str = "PNG", size: tuple[int, int] = (1000, 500)) -> bytes:
    file, exif = BytesIO(), Image.Exif()
    exif[0x010E] = "taken at home"
    Image.new("RGB", size, "red").save(file, kind, exif=exif)
    return file.getvalue()


@pytest.fixture
async def ring(store, monkeypatch):
    """A second product whose photo looks like the shopper's. The gold chain's doesn't."""

    async def looks_like_the_ring(files):
        return [[0.0, 1.0] + [0.0] * 766 for _ in files]

    await catalog.index_products(store.add(make_product(2, "Silver ring", "Silver")))
    point = models.PointVectors(
        id=catalog.point_id("gid://shopify/Product/2"),
        vector={"image": [0.0, 1.0] + [0.0] * 766},
    )
    await vectors.qdrant.update_vectors(vectors.COLLECTION, points=[point])
    monkeypatch.setattr(photos, "embed_photos", looks_like_the_ring)


async def test_photo_finds_the_product_that_looks_like_it(ring):
    events = await send("like this?", photo=photo_file())
    assert [e["type"] for e in events][:3] == ["photo", "tool_call", "products"]
    assert [p["title"] for p in events[2]["products"]] == ["Silver ring"]
    # The model sees a small JPEG without the metadata, and the product's description.
    [seen] = fake_model.photos
    image = Image.open(BytesIO(seen.data))
    assert (image.format, image.size, dict(image.getexif())) == ("JPEG", (768, 384), {})
    assert fake_model.saw["products"][0]["description"] == "A Silver Silver ring"


async def test_an_unclear_photo_is_not_searched_unless_the_shopper_insists(ring, monkeypatch):
    monkeypatch.setattr(fake_model, "sees", {"photo_shows": "part of an item"})
    events = await send(photo=photo_file())
    assert events[2]["products"] == [] and "shows part of an item" in fake_model.saw["note"]
    monkeypatch.setitem(fake_model.sees, "search_anyway", True)
    events = await send("Search anyway")
    assert events[1]["products"][0]["title"] == "Silver ring"


async def test_photo_is_remembered_in_its_own_chat_only(ring):
    await send(session_id="a", photo=photo_file())
    events = await send("in blue?", session_id="a")
    assert events[1]["products"][0]["title"] == "Silver ring" and fake_model.photos == []
    await send(session_id="b")
    assert "search_by_photo" not in fake_model.tools


async def test_after_an_unclear_photo_the_next_one_is_searched(ring, monkeypatch):
    async def asks_for_a_better_photo(messages, info):
        yield "I only see the sole. Please photograph the shoe from the side."

    async def unclear(files):
        return [[1.0] + [0.0] * 767 for _ in files]

    with monkeypatch.context() as patch:
        patch.setattr(photos, "embed_photos", unclear)
        with agent.override(model=FunctionModel(stream_function=asks_for_a_better_photo)):
            events = await send(photo=photo_file())
    assert [e["type"] for e in events] == ["photo", "text", "usage", "done"]
    events = await send(photo=photo_file())
    assert [p["title"] for p in events[2]["products"]] == ["Silver ring"]


async def test_unreadable_files_are_refused(monkeypatch):
    assert await send(photo=b"not a photo") == 422
    assert await send(photo=photo_file()[:60]) == 422
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 1000)
    assert await send(photo=photo_file()) == 422
    assert await send(photo=b"x" * 5_000_001) == 422


async def test_photos_stay_out_of_the_traces(ring, capfire):
    photo = photo_file("JPEG", (40, 40))
    await send("like this?", photo=photo)
    spans = str(capfire.exporter.exported_spans_as_dict())
    assert "like this?" in spans
    for file in (photo, photos.shrink(photo)):
        assert base64.b64encode(file).decode()[:60] not in spans and str(file)[2:60] not in spans


async def test_similar_products_without_the_product_itself(store, embedded):
    await catalog.index_products(store.add(make_product(3, "Gold rope chain", "Gold")))
    embedded.clear()
    events = await send("similar to #1")
    assert [p["title"] for p in events[1]["products"]] == ["Gold rope chain"]
    assert embedded == []  # the photo's vector is already stored
    assert "A Gold Gold chain" in fake_model.saw["note"]  # what to compare the results with
    assert "remember" in fake_model.saw  # the rule against invented details, next to the data
    await send("similar to #3")
    assert fake_model.saw["note"] == ""  # already described in this chat


async def test_similar_to_a_product_that_is_gone():
    events = await send("similar to #99")
    assert events[1]["products"] == [] and "no longer has that product" in fake_model.saw["note"]
