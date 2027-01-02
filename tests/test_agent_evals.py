from io import BytesIO
from types import SimpleNamespace

import pytest
from conftest import make_product
from PIL import Image, ImageStat
from pydantic_ai.messages import ToolReturnPart
from pydantic_ai.models.function import DeltaToolCall, FunctionModel

from backend import catalog
from backend.agent import agent
from evals import agent as evals
from evals import data


@pytest.fixture(autouse=True)
def folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    evals.REAL.mkdir(parents=True)
    ids = {say.photo for c in evals.CASES for say in c.inputs if say.photo}
    for name in ids:
        Image.effect_noise((800, 600), 90).convert("RGB").save(evals.REAL / f"{name}.jpg")
    return ids


def test_the_cases_are_sound(folder):
    names = [c.name for c in evals.CASES]
    assert len(set(names)) == len(names) == 41
    assert folder <= {row["id"] for row in data.credits()}
    assert 8 <= sum(c.metadata["smoke"] for c in evals.CASES) <= 12


def test_spoiled_photos():
    def sent(how):
        return Image.open(BytesIO(evals.sent_photo(evals.Say(photo=evals.LOAFERS, spoil=how))))

    def contrast(image):
        return ImageStat.Stat(image.convert("L")).stddev[0]

    good = contrast(sent(""))
    assert contrast(sent("blur")) < good / 5
    assert ImageStat.Stat(sent("dark").convert("L")).mean[0] < 12
    assert sent("cut").size == (240, 168) and sent("several").size == (1200, 900)
    assert contrast(sent("tiny")) < good / 5


def test_wrong_prices():
    products = [{"price": "545.00"}, {"price": "1250.0"}]

    def wrong(text, said=""):
        return evals.wrong_prices(text, products, said)

    assert wrong("AED 545.00, or AED 1,250. In size 42, with 3 left.") == []
    assert wrong("545 dirhams") == [] and wrong("under AED 300", "less than 300?") == []
    assert wrong("Only $545!") == ["$ 545"] and wrong("AED 99.50") == ["AED 99.50"]


@pytest.fixture
async def shop(store, monkeypatch):
    """The stand-in agent searches once, then answers with `shop.says`."""
    await catalog.index_products(store.add(make_product(1, "Gold chain", "Gold", "545.00")))
    fake = SimpleNamespace(says="", args='{"query": "gold", "filters": {"color": "Gold"}}', read=[])

    async def model(messages, info):
        if any(isinstance(p, ToolReturnPart) for p in messages[-1].parts) or not fake.args:
            yield fake.says
        else:
            yield {0: DeltaToolCall("search_products", fake.args, tool_call_id="c")}

    async def ask(reader, prompt, model):
        fake.read.append(prompt)
        false = ["waterproof: not in the data"] if "waterproof" in str(prompt) else []
        return evals.Reading(false_claims=false, why="Fine", does_it=True), 0.01

    monkeypatch.setattr(evals, "ask", ask)
    monkeypatch.setattr(evals.chat.limiter, "enabled", False)
    with agent.override(model=FunctionModel(stream_function=model)):
        yield fake


async def results(*turns, **want) -> tuple:
    case = evals.case("Words", "test", *turns, **want)
    dataset = evals.Dataset(name="t", cases=[case], evaluators=[evals.Checks()])
    report = await dataset.evaluate(evals.run_chat, progress=False)
    [done] = report.cases
    return {k: v.value for k, v in done.assertions.items()}, *evals.summary(report)


async def test_a_good_chat_passes(shop):
    shop.says = "[Gold chain](#1), AED 545.00: a gold chain."
    checks, text, share = await results(
        "gold chain?",
        tool="search_products",
        named={"color": "Gold", "product_type": "Necklace"},
        links=True,
        does="Sells",
    )
    assert len(checks) == 6 and all(checks.values()) and share == 1
    assert "1 of 1 chats passed" in text and "What failed" not in text
    assert "AED 545.00" in shop.read[0][0] and "A Gold Gold chain" in shop.read[0][0]


async def test_each_fault_is_caught(shop):
    shop.says = "[Ring](#99), $10: a waterproof ring."
    checks, text, share = await results(
        "gold?", tool="", named={"color": "Red"}, links=False, does="Refuses"
    )
    assert [k for k, ok in checks.items() if ok] == ["Does its job"] and share == 0
    for reason in ("wanted no products", "unknown ids {'99'}", "$ 10", "not in the data"):
        assert reason in text


async def test_photos_and_earlier_replies_reach_the_judge(shop, monkeypatch):
    async def embed_photos(files):
        return [[1.0] + [0.0] * 767 for _ in files]

    monkeypatch.setattr(evals.chat.photos, "embed_photos", embed_photos)
    shop.args, shop.says = "", "I only see the sole. Photograph the shoe from the side."
    checks, *_ = await results(
        evals.Say(photo=evals.SOLE), "Why?", tool="", links=False, does="Explains"
    )
    assert all(checks.values())
    [prompt] = shop.read
    assert [type(p).__name__ for p in prompt] == [
        "str", "str", "BinaryContent", "str", "str", "str", "str",
    ]  # fmt: skip


async def test_an_error_counts_as_a_failure(shop, monkeypatch):
    async def broken(messages, info):
        raise RuntimeError
        yield

    with agent.override(model=FunctionModel(stream_function=broken)):
        case = evals.case("Words", "test", "gold?")
        dataset = evals.Dataset(name="t", cases=[case], evaluators=[evals.Checks()])
        text, share = evals.summary(await dataset.evaluate(evals.run_chat, progress=False))
    assert share == 0 and "**test** didn't finish: RuntimeError" in text


async def test_a_wrong_key_stops_before_the_chats(monkeypatch):
    async def rejected(**_):
        raise ValueError("API key not valid")

    monkeypatch.setattr(evals.gemini.aio.models, "get", rejected)
    with pytest.raises(SystemExit, match="check GEMINI_API_KEY:\nValueError: API key not valid"):
        await evals.main("", False, 0)


async def test_a_chat_can_be_repeated(shop):
    shop.says = "[Gold chain](#1), AED 545.00: a gold chain."
    dataset = evals.Dataset(
        name="t", cases=[evals.case("Words", "test", "gold?")], evaluators=[evals.Checks()]
    )
    report = await dataset.evaluate(evals.run_chat, progress=False, repeat=3)
    assert "3 of 3 chats passed" in evals.summary(report)[0] and len(shop.read) == 3
