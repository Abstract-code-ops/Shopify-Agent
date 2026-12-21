from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic_ai.messages import ModelRequest, ModelResponse, TextPart, ToolCallPart, ToolReturnPart, UserPromptPart

from backend.utils.sessions import SessionStore


def _turn(i):
    return [
        ModelRequest(parts=[UserPromptPart(content=f"q{i}")]),
        ModelResponse(parts=[ToolCallPart(tool_name="search_products", args={}, tool_call_id=f"c{i}")]),
        ModelRequest(parts=[ToolReturnPart(tool_name="search_products", content=[], tool_call_id=f"c{i}")]),
        ModelResponse(parts=[TextPart(content=f"a{i}")]),
    ]


def test_trim_starts_on_user_turn():
    store = SessionStore(max_messages=6)
    second = _turn(2)
    store.set("s", _turn(1) + second)  # 8 messages
    assert store.get("s") == second  # never starts mid-tool-call


def test_sessions_evict_oldest():
    store = SessionStore(max_sessions=2)
    for sid in ("a", "b", "c"):
        store.set(sid, _turn(1))
    assert store.get("a") == [] and store.get("c")


def test_history_requires_token_when_set(monkeypatch):
    from backend.routers import history
    monkeypatch.setattr(history, "ADMIN_TOKEN", "s3cret")
    app = FastAPI()
    app.include_router(history.router, prefix="/history")
    c = TestClient(app)
    assert c.get("/history").status_code == 401
    assert c.get("/history", headers={"X-Admin-Token": "s3cret"}).status_code == 200
