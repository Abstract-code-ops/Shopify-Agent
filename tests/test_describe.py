import json
from io import BytesIO

import httpx
import pytest
from PIL import Image
from pydantic_ai import BinaryContent, ModelHTTPError
from pydantic_ai.messages import ModelResponse, TextPart
from pydantic_ai.models.function import FunctionModel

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


def abo(abo_id: str, shoe: bool = True) -> dict:
    return {
        "abo_id": abo_id,
        "product_type": "SHOES" if shoe else "FINENECKLACEBRACELETANKLET",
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
        self.photos: list[int] = []
        self.errors: list[dict] = []
        self.offline = 0

    def answer(self, messages, info):
        content = messages[-1].parts[-1].content
        self.photos.append(sum(isinstance(c, BinaryContent) for c in content))
        if self.errors:
            raise ModelHTTPError(429, "gemini", self.errors.pop(0))
        return ModelResponse([TextPart(json.dumps(ANSWER))])


@pytest.fixture
def model(monkeypatch, tmp_path):
    fake = FakeGemini()
    monkeypatch.setattr(describe, "google", lambda name: FunctionModel(fake.answer))
    monkeypatch.setattr(describe, "DESCRIBED", tmp_path / "described.jsonl")

    picture = BytesIO()
    Image.new("RGB", (2000, 1000)).save(picture, "PNG")

    async def get(self, url):
        if fake.offline:
            fake.offline -= 1
            raise httpx.ConnectError("Temporary failure in name resolution")
        status = 404 if "broken" in url else 200
        request = httpx.Request("GET", url)
        return httpx.Response(status, content=picture.getvalue(), request=request)

    monkeypatch.setattr(httpx.AsyncClient, "get", get)
    monkeypatch.setattr(describe.fetch_photo.retry, "wait", lambda _: 0)
    return fake


async def test_answers_are_saved_and_not_bought_twice(model):
    await describe.run([abo("A"), abo("B")], None, "m", 3)
    assert describe.saved()["A"]["title"] == "Symbol Black Loafer"
    await describe.run([abo("A"), abo("B"), abo("C")], None, "m", 3)
    assert len(describe.saved()) == 3 and model.photos == [3, 3, 3]


async def test_a_lost_connection_is_tried_again(model):
    model.offline = 4
    await describe.run([abo("A")], None, "m", 1)
    assert "A" in describe.saved()


async def test_a_broken_photo_does_not_stop_the_rest(model, capsys):
    await describe.run([abo("broken"), abo("B")], None, "m", 3)
    assert list(describe.saved()) == ["B"] and "broken" in capsys.readouterr().out


async def test_waits_out_the_minute_limit_but_stops_at_the_daily_one(model, monkeypatch, capsys):
    waits = []

    async def sleep(seconds):
        waits.append(seconds)

    monkeypatch.setattr(describe.asyncio, "sleep", sleep)
    model.errors = [{"quotaId": "GenerateRequestsPerMinutePerProject"}]
    await describe.run([abo("A")], None, "m", 1)
    assert len(waits) == 1 and "A" in describe.saved()

    model.errors = [{"quotaId": "GenerateRequestsPerDayPerProject"}]
    await describe.run([abo("B")], None, "m", 1)
    assert "B" not in describe.saved() and "daily limit" in capsys.readouterr().out


def test_repeated_phrases_are_reported():
    texts = ["Made for the long walk home.", "It's for the long run.", "For the long haul."]
    assert describe.repeated(texts) == ['"for the long" 3x']


async def test_compare_page_hides_which_setup_wrote_what(model):
    products = [abo("A"), abo("B"), abo("C", shoe=False), abo("D", shoe=False)]
    page = await describe.compare(products, 4, [("lite", 1), ("lite", 3)])
    assert sorted(model.photos) == [1] * 4 + [3] * 4
    assert page.count("<section>") == 4 and page.count("class=card") == 8
    assert "messy &lt;title&gt;" in page
    before_button = page.split("<button>")[0]
    assert "lite, 3 photos" not in before_button and "lite, 3 photos" in page
