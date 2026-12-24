import json

import pytest
from conftest import make_product
from httpx import ASGITransport, AsyncClient
from pydantic_ai.messages import ModelRequest, ToolReturnPart
from pydantic_ai.models.function import DeltaToolCall, FunctionModel

from backend import catalog, chat
from backend.agent import agent
from backend.main import app


async def fake_model(messages, info):
    """Searches once per user message, then answers."""
    returns = [p for p in messages[-1].parts if isinstance(p, ToolReturnPart)]
    if returns:
        fake_model.saw = returns[0].content
        yield "Here you "
        yield "go."
    else:
        call = DeltaToolCall("search_products", '{"query": "gold", "limit": 1}', tool_call_id="c1")
        yield {0: call}


async def send(message: str = "gold chain?", session_id: str = "s", ip: str = "1.1.1.1"):
    async with AsyncClient(transport=ASGITransport(app), base_url="http://test") as client:
        response = await client.post(
            "/api/chat",
            json={"message": message, "session_id": session_id},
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


async def test_events_arrive_in_the_order_things_happen():
    events = await send()
    assert [e["type"] for e in events] == ["tool_call", "products", "text", "text", "done"]
    assert events[0]["args"]["query"] == "gold"
    assert events[1]["products"][0]["image_url"] == "https://cdn/1.jpg"
    # The model gets the short version, without photos and ids.
    assert set(fake_model.saw["products"][0]) == {
        "title", "brand", "price", "stock", "options_in_stock", "description",
    }  # fmt: skip


async def test_conversation_is_remembered_per_session():
    await send(session_id="a")
    await send(session_id="a")
    await send(session_id="b")
    assert len(chat.sessions["a"]) == 8 and len(chat.sessions["b"]) == 4


async def test_long_history_is_cut_at_a_user_message(monkeypatch):
    monkeypatch.setattr(chat.settings, "session_max_messages", 6)
    for _ in range(3):
        await send()
    kept = chat.sessions["s"]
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
