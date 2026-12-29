import json
from io import BytesIO
from zipfile import ZipFile

import numpy as np
import pytest
from conftest import make_product
from fastapi.testclient import TestClient
from PIL import Image

from backend import catalog as products
from backend import photos
from evals import data, gemini, judge, run


@pytest.fixture(autouse=True)
def folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # data/evals is relative


def photo(color="red", kind="JPEG", size=(1200, 900), **extra) -> bytes:
    file = BytesIO()
    Image.new("RGB", size, color).save(file, kind, **extra)
    return file.getvalue()


def zipped(**files: bytes) -> bytes:
    file = BytesIO()
    with ZipFile(file, "w") as z:
        for name, content in files.items():
            z.writestr(name.replace("__", "/"), content)
    return file.getvalue()


def test_photos_from_a_zip():
    """Folders inside, an iPhone photo, a video, a Mac's hidden file, and one photo twice."""
    content = zipped(
        **{"shoes__a.jpg": photo(), "shoes__copy.jpg": photo(), "b.heic": photo("blue", "HEIF")},
        **{"clip.mov": b"video", "MACOSX__._a.jpg": b"junk"},
    )
    assert data.add("photos.zip", content) == (2, ["clip.mov"])
    assert data.add("a.jpg", photo()) == (0, [])  # already there
    assert len(data.own_photos()) == 2


def test_a_photo_is_stored_small_upright_and_without_its_location():
    exif = Image.Exif()
    exif[274] = 6  # held sideways
    exif.get_ifd(0x8825)[1] = "N"  # GPS
    data.add("a.jpg", photo(exif=exif))
    [file] = data.own_photos()
    with Image.open(file) as image:
        assert image.size == (576, 768) and not image.getexif()


def test_damaged_files_are_reported():
    assert data.add("notes.txt", b"hello") == (0, ["notes.txt"])
    assert data.add("half.zip", zipped(a=photo())[200:]) == (0, ["half.zip"])


def test_ranks_and_share():
    answers = np.array([[1, 0], [0.9, 0.1], [0, 1]], np.float32)
    questions = np.array([[1, 0], [1, 0], [0, 1]], np.float32)
    right = np.array([[1, 0, 0], [0, 0, 1], [0, 1, 1]], bool)
    assert run.ranks(questions, answers, right).tolist() == [1, 3, 1]
    assert run.share(np.array([True] * 8 + [False] * 2)) == "80% (49–94)"


COLORS = {"red": 0, "green": 1, "blue": 2}


class ColorModel:
    """Stands in for a photo model: a photo's vector is its color."""

    def embed(self, files):
        for file in [files] if isinstance(files, str) else files:
            with Image.open(file) as image:
                vector = np.array(image.convert("RGB").resize((1, 1)).getpixel((0, 0)), np.float32)
            yield vector / np.linalg.norm(vector)


@pytest.fixture
async def store_with_photos(store, monkeypatch):
    """Three products. The second photo of the blue one is wrong: it is red."""

    async def fetch(url, **params):
        return photo(url.split("/")[-1].split(".")[0])

    async def embed_urls(urls):
        rows = {c: np.eye(768)[i].tolist() for c, i in COLORS.items()}
        return [rows[u.split("/")[-1].split(".")[0]] for u in urls]

    abo = [
        {
            "abo_id": c,
            "images": [f"https://abo/{c}.jpg", f"https://abo/{second}.jpg"],
            "images_small": ["small-1", "small-2"],
        }
        for c, second in {"red": "red", "green": "seagreen", "blue": "crimson"}.items()
    ]
    monkeypatch.setattr(data.photos, "fetch", fetch)
    monkeypatch.setattr(products, "embed_urls", embed_urls)
    monkeypatch.setattr(data, "selected", lambda: abo)
    monkeypatch.setattr(data, "load_model", lambda name: ColorModel())
    monkeypatch.setattr(run, "load_model", lambda name: ColorModel())
    get_catalog = data.catalog

    async def small_catalog():  # the stand-in's vectors have three numbers
        found, live = await get_catalog()
        return found, live[:, :3]

    monkeypatch.setattr(run, "catalog", small_catalog)
    monkeypatch.setattr(judge, "catalog", small_catalog)
    monkeypatch.setattr(gemini, "catalog", small_catalog)
    image = {c: {"preview": {"image": {"url": f"https://cdn/{c}.jpg"}}} for c in COLORS}
    shoes = {"productType": "Boots"}
    await products.index_products(
        store.add(
            make_product(1, "Red", "Red", handle="abo-red", featuredMedia=image["red"]),
            make_product(2, "Green", "Green", handle="abo-green", featuredMedia=image["green"]),
            make_product(3, "Blue", "Blue", handle="abo-blue", featuredMedia=image["blue"]) | shoes,
        )
    )


@pytest.fixture
async def page(store_with_photos, monkeypatch):
    monkeypatch.setattr(judge, "products", [])
    monkeypatch.setattr(judge, "answers", {})
    await judge.load()
    return TestClient(judge.app)


async def test_run_finds_other_angles(store_with_photos, monkeypatch, capsys):
    monkeypatch.setattr(run, "TOP", 1)
    monkeypatch.setattr(data, "TOP", 1)
    await run.main(10, list(data.MODELS))
    out = capsys.readouterr().out
    # The red product's second photo is the same picture again, so only two are tested.
    assert "2 unseen photos, 3 products" in out and "1 more left out" in out
    assert out.count("| 50% (9–91) | 50% (9–91) |") == 3  # green found, blue not, by each model
    misses = (data.DATA / "misses.html").read_text()
    assert "1 of 2 not in the top 1" in misses and "Right answer, place" in misses

    monkeypatch.setattr(data.photos, "fetch", None)  # a second run downloads nothing
    monkeypatch.setattr(data, "load_model", None)  # and reads nothing
    await run.main(10, [data.LIVE])


async def test_a_silhouette_is_not_a_test_photo(store_with_photos, monkeypatch):
    """Amazon's grey figure is skipped for the next photo; a product with only that is left out."""
    grey = "rgb(98, 98, 98)"
    abo = [
        {"abo_id": "red", "images": ["main", grey, "crimson"], "images_small": ["", "", "third"]},
        {"abo_id": "green", "images": ["main", grey], "images_small": ["", ""]},
    ]

    async def fetch(url, **params):
        figure = Image.new("RGB", (400, 400), "white")
        figure.paste(Image.new("RGB", (400, 200), url))
        file = BytesIO()
        figure.save(file, "JPEG")
        return file.getvalue()

    monkeypatch.setattr(data, "selected", lambda: abo)
    monkeypatch.setattr(data.photos, "fetch", fetch)
    [case] = await data.other_angles((await data.catalog())[0], 10)
    assert case["small"] == "third"


async def test_judging_my_own_photos(page, monkeypatch, capsys):
    monkeypatch.setattr(data, "TOP", 2)
    content = zipped(**{"a.jpg": photo("red"), "b.jpg": photo("blue"), "c.txt": b"x"})
    headers = {"Content-Type": "application/octet-stream"}
    added = page.post("/photos?name=my.zip", content=content, headers=headers).json()
    assert added == {"new": 2, "unreadable": ["c.txt"]}

    first, second = page.get("/photos").json()
    assert not first["judged"] and page.get(f"/photos/{first['name']}").status_code == 200
    handles = [p["handle"] for p in first["products"]]
    assert first["mine"]
    page.put(f"/photos/{first['name']}", json={"seen": handles, "good": handles[:1]})
    page.put(f"/photos/{second['name']}", json={"seen": [], "good": []})
    first, second = page.get("/photos").json()
    assert first["judged"] and sum(p["good"] for p in first["products"]) == 1
    assert not second["judged"]  # it has results that were never shown

    await run.main(10, [data.LIVE])
    out = capsys.readouterr().out
    assert "My own photos, judged by hand: 2 photos" in out
    assert "For 1 of them no model found a good match" in out
    assert "1 photos have new results" in out

    page.delete(f"/photos/{first['name']}")
    assert len(page.get("/photos").json()) == 1 and first["name"] not in data.judged()
    assert page.get("/photos/..%2Fjudged.json").status_code == 404
    assert json.loads(data.JUDGED.read_text()) == data.judged()


def test_fastembed_knows_every_model():
    others = [name for label, name in data.MODELS.items() if label != data.LIVE]
    assert all(data.ImageEmbedding.get_embedding_size(name) for name in others)
    assert photos.FashionSiglip._get_model_description(data.MODELS[data.LIVE]).dim == photos.DIM


@pytest.fixture
async def real_photos(monkeypatch):
    """Two real photos: the left half is the item, the rest is street."""
    rows = [
        {"id": color, "split": "test", "left": "0", "top": "0", "right": "0.5", "bottom": "1"}
        for color in ("red", "blue", "gone")
    ]

    async def fetch(url, **params):
        name = url.split("/")[-1].split(".")[0]
        if name == "gone":
            raise data.httpx.HTTPStatusError("", request=None, response=data.httpx.Response(404))
        street = Image.new("RGB", (1000, 600), "white")
        street.paste(Image.new("RGB", (500, 600), name))
        file = BytesIO()
        street.save(file, "JPEG")
        return file.getvalue()

    with monkeypatch.context() as patch:
        patch.setattr(data.photos, "fetch", fetch)
        patch.setattr(data, "credits", lambda: rows)
        await data.download_real()
    monkeypatch.setattr(data, "credits", lambda: rows)
    return data.real_photos()


def test_real_photos_are_cut_to_the_item(real_photos):
    assert [f.stem for f in real_photos] == ["red", "blue"]  # one is gone from the internet
    with Image.open(real_photos[0]) as image:
        assert image.size == (500, 600) and image.getpixel((490, 300))[1] < 10  # no white street


def test_the_list_of_real_photos():
    rows = data.credits()
    assert len({r["id"] for r in rows}) == 1000
    assert {r["licence"] for r in rows} == {"https://creativecommons.org/licenses/by/2.0/"}
    assert all(r["author"] and r["page"].startswith("https://www.flickr.com/") for r in rows)
    for r in rows:
        assert 0 <= float(r["left"]) < float(r["right"]) <= 1
        assert 0 <= float(r["top"]) < float(r["bottom"]) <= 1


async def test_gemini_judges_and_is_compared_with_me(page, real_photos, monkeypatch, capsys):
    monkeypatch.setattr(data, "TOP", 2)
    data.add("mine.jpg", photo("green"))
    mine, red, blue = page.get("/photos").json()
    assert mine["mine"] and not red["mine"]
    assert page.delete("/photos/red.jpg").status_code == 403  # only my own can be removed

    with pytest.raises(SystemExit):
        await gemini.main(check=True)
    handles = [p["handle"] for p in red["products"]]
    page.put("/photos/red.jpg", json={"seen": handles, "good": ["abo-red"]})

    asked = []

    async def ask(agent, prompt):  # says yes to the product with the same name as the photo
        asked.append(prompt)
        titles = [p.split(": ")[1] for p in prompt if str(p).startswith("Product")]
        wanted = "Red" if len(asked) == 1 else "Blue"
        return gemini.Verdict(item=wanted, good=[titles.index(wanted) + 1, 99]), 0.7

    monkeypatch.setattr(gemini, "ask", ask)
    await gemini.main(check=True)
    out = capsys.readouterr().out
    assert len(asked) == 1 and "agrees with you on 100% of 2 products. Kappa 1.00" in out
    assert gemini.verdicts()["red.jpg"]["good"] == ["abo-red"]  # there is no product 99

    await gemini.main(check=False)  # only the photo it hasn't seen, and never my own
    assert len(asked) == 2 and set(gemini.verdicts()) == {"red.jpg", "blue.jpg"}
    await run.main(10, [data.LIVE])
    out = capsys.readouterr().out
    assert "Real photos, judged by Gemini: 2 photos" in out and "Kappa" in out


async def test_gemini_stops_at_the_budget(page, real_photos, monkeypatch, capsys):
    async def ask(agent, prompt):
        return gemini.Verdict(item="", good=[]), gemini.BUDGET

    monkeypatch.setattr(gemini, "ask", ask)
    monkeypatch.setattr(gemini, "PARALLEL", 1)
    await gemini.main(check=False)
    assert len(gemini.verdicts()) == 1 and "Stopped at the $1.50" in capsys.readouterr().out
