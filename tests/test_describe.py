import json
from io import BytesIO
from types import SimpleNamespace

import httpx
import pytest
from PIL import Image
from pydantic_ai import BinaryContent, ModelHTTPError
from pydantic_ai.messages import ModelResponse, TextPart
from pydantic_ai.models.function import FunctionModel

from backend import photos
from pipelines import describe

ANSWER = {
    "look": "A black loafer.",
    "standout": "The strap.",
    "facts": "None.",
    "title": "Symbol Black Loafer",
    "description": "A slip-on loafer.",
    "brand": "Symbol",
    "product_type": "Flats",
    "color": "Black",
    "material": "Not stated",
    "shopper": "Men",
}


def abo(abo_id: str) -> dict:
    return {
        "abo_id": abo_id,
        "product_type": "SHOES",
        "title": "messy <title>",
        "brand": "Symbol",
        "color": "",
        "material": "",
        "category": "",
        "description": ["Loafers"],
        "images": [f"https://abo/{abo_id}/{i}.jpg" for i in range(4)],
    }


class FakeGemini:
    def __init__(self):
        self.asked = 0
        self.cost = 0.001
        self.errors: list[dict] = []
        self.offline = 0
        self.description = ANSWER["description"]

    def answer(self, messages, info):
        self.asked += 1
        if self.errors:
            raise ModelHTTPError(429, "gemini", self.errors.pop(0))
        has_photo = any(isinstance(c, BinaryContent) for c in messages[-1].parts[-1].content)
        written = json.dumps(ANSWER | {"description": self.description})
        return ModelResponse([TextPart(written if has_photo else "A plain sole.")])


@pytest.fixture
def model(monkeypatch, tmp_path):
    fake = FakeGemini()
    monkeypatch.setattr(describe, "gemini_model", lambda name: FunctionModel(fake.answer))
    monkeypatch.setattr(ModelResponse, "cost", lambda self: SimpleNamespace(total_price=fake.cost))
    monkeypatch.setattr(describe, "DESCRIBED", tmp_path / "described.jsonl")

    picture = BytesIO()
    Image.new("RGB", (2000, 1000)).save(picture, "PNG")

    async def get(self, url):
        if fake.offline:
            fake.offline -= 1
            raise httpx.ConnectError("Temporary failure in name resolution")
        status = 404 if "broken" in str(url) else 200
        request = httpx.Request("GET", url)
        return httpx.Response(status, content=picture.getvalue(), request=request)

    monkeypatch.setattr(httpx.AsyncClient, "get", get)
    monkeypatch.setattr(photos.fetch.retry, "wait", lambda _: 0)
    return fake


async def test_answers_are_saved_and_not_bought_twice(model):
    await describe.run([abo("A"), abo("B")], None)
    assert describe.saved()["A"]["title"] == "Symbol Black Loafer"
    await describe.run([abo("A"), abo("B"), abo("C")], None)
    assert len(describe.saved()) == 3 and model.asked == 3


def test_a_product_listed_twice_counts_once(monkeypatch, tmp_path):
    file = tmp_path / "selected.jsonl"
    file.write_text("".join(json.dumps(abo(x)) + "\n" for x in "ABA"))
    monkeypatch.setattr(describe, "SELECTED", file)
    assert [p["abo_id"] for p in describe.selected()] == ["A", "B"]


async def test_a_lost_connection_is_tried_again(model):
    model.offline = 4
    await describe.run([abo("A")], None)
    assert "A" in describe.saved()


async def test_a_broken_photo_does_not_stop_the_rest(model, capsys):
    await describe.run([abo("broken"), abo("B")], None)
    assert list(describe.saved()) == ["B"] and "broken" in capsys.readouterr().out


async def test_waits_out_the_minute_limit_but_stops_at_the_daily_one(model, monkeypatch, capsys):
    waits = []

    async def sleep(seconds):
        waits.append(seconds)

    monkeypatch.setattr(describe.asyncio, "sleep", sleep)
    model.errors = [{"quotaId": "GenerateRequestsPerMinutePerProject"}]
    await describe.run([abo("A")], None)
    assert len(waits) == 1 and "A" in describe.saved()

    model.errors = [{"quotaId": "GenerateRequestsPerDayPerProject"}]
    await describe.run([abo("B")], None)
    assert "B" not in describe.saved() and "daily limit" in capsys.readouterr().out


async def test_stops_at_the_budget_counting_earlier_runs(model, capsys):
    model.cost = describe.BUDGET / 2
    await describe.run([abo("A")], None)
    await describe.run([abo(x) for x in "ABCDEFGHIJ"], None)
    # Four are asked at a time, so the ones already on their way still arrive.
    assert model.asked <= 1 + describe.PARALLEL and "budget" in capsys.readouterr().out
    await describe.run([abo("K")], None)
    assert "K" not in describe.saved()


async def test_worn_out_words_are_edited_out_once(model):
    model.description = "These loafers have a clean sole."
    await describe.run([abo("A")], None)
    row = describe.saved()["A"]
    assert row["description"] == "A plain sole." and row["cost"] == 0.002 and model.asked == 2


def test_faults():
    assert describe.faults("A sole that anchors the shoe.") == ["anchors"]
    assert describe.faults("These boots, cleanly cut.") == ["cleanly", "These"]
    assert describe.faults("Brown suede meets this pale sole at the eyelets.") == []


def test_repeated_phrases_are_reported():
    texts = ["Made for the long walk home.", "It's for the long run.", "For the long haul."]
    assert describe.repeated(texts) == ['"for the long" 3x']
