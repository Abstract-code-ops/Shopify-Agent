import httpx
from conftest import make_product
from qdrant_client import models

from backend.catalog import point_id
from backend.vectors import COLLECTION, qdrant
from pipelines import clothes, load_store, merge_types, remove_demo


def livo(**changes) -> dict:
    return {
        "handle": "wrap-dress",
        "title": "Wrap Midi Dress",
        "product_type": "Dress",
        "category": {"full_path": "Apparel & Accessories > Clothing > Dresses"},
        "description": "A soft wrap dress. Why you'll reach for it Light and easy. "
        "Fit & sizing True to size. Size Bust Waist S 34-36 26-28 Wear it with Sandals.",
        "images": [{"url": f"https://cdn/{i}.jpg"} for i in range(6)],
        "metafields": {"material": "Rayon", "season": "Summer"},
        "variants": [
            {"options": {"Color": "Sage", "Size": "S"}, "price_usd": 40.0, "in_stock": True},
            {"options": {"Color": "Sage", "Size": "M"}, "price_usd": 40.0, "in_stock": False},
        ],
    } | changes


def demo_row(**values) -> dict:
    row = {
        name: ""
        for name in (
            "Handle",
            "Title",
            "Body (HTML)",
            "Vendor",
            "Type",
            "Variant Price",
            "Image Src",
            "Variant Image",
            "Google Shopping / Gender",
        )
    }
    row |= {f"Option{i} {k}": "" for i in (1, 2, 3) for k in ("Name", "Value")}
    return row | {"Handle": "grey-blazer"} | values


def blazer() -> list[dict]:
    body = (
        "<p><em>This is a demonstration store. You can buy this at <a href='x'>Shop</a></em></p>"
        "<p>Knit blazer with soft lapels. Color Grey.</p><p><a href='x'>Shop our collection</a></p>"
    )
    first = demo_row(
        Title="Grey Blazer",
        **{"Body (HTML)": body},
        Vendor="Hannes Roether",
        Type="unisex coats & jackets",
        **{"Variant Price": "100.00"},
        **{
            "Image Src": "https://cdn/b1.jpg",
            "Option1 Name": "COLOR",
            "Option1 Value": "Grey",
            "Option2 Name": "SIZE",
            "Option2 Value": "S",
        },
    )
    second = demo_row(
        **{
            "Variant Price": "100.00",
            "Option1 Value": "Grey",
            "Option2 Value": "M",
            "Image Src": "https://cdn/b2.jpg",
        }
    )
    again = demo_row(**{"Variant Price": "100.00", "Option1 Value": "Grey", "Option2 Value": "M"})
    return [first, second, again]


def test_livostyle_dress_becomes_a_product():
    p = clothes.livostyle(livo(), "loc")
    assert (
        p["handle"] == "livo-wrap-dress" and p["vendor"] == "Livostyle" and p["tags"] == ["Women"]
    )
    assert [v["price"] for v in p["variants"]] == ["147.00", "147.00"]  # dirhams
    assert [v["inventoryQuantities"][0]["quantity"] > 0 for v in p["variants"]] == [True, False]
    assert len(p["files"]) == load_store.MAX_PHOTOS
    text = p["descriptionHtml"]
    assert "34-36" not in text and "<p>Fit &amp; sizing: True to size.</p>" in text
    assert "<p>Wear it with: Sandals.</p>" in text and "Material: Rayon, Season: Summer." in text


def test_swimwear_underwear_and_sold_out_are_left_out():
    swim = livo(category={"full_path": "Apparel & Accessories > Clothing > Swimwear > Bikinis"})
    bralette = livo(product_type="Bralette")
    gone = livo(variants=[{"options": {"Size": "S"}, "price_usd": 9.0, "in_stock": False}])
    reasons = [clothes.livostyle(x, "loc") for x in (swim, bralette, gone)]
    assert reasons == ["swimwear or underwear", "swimwear or underwear", "sold out"]
    briefs = clothes.demo([demo_row(Type="Mens Briefs", **{"Variant Price": "9"})], "loc")
    assert briefs == "swimwear, underwear or not clothing"


async def test_photos_that_dont_load_are_dropped(monkeypatch):
    asked = []

    def cdn(request):
        if not asked:  # busy the first time
            asked.append(request)
            return httpx.Response(429)
        ok = request.url.path == "/0.jpg"
        return httpx.Response(200 if ok else 404, headers={"content-type": "image/jpeg"})

    async def no_wait(_):
        pass

    monkeypatch.setattr(clothes.asyncio, "sleep", no_wait)
    real = httpx.AsyncClient
    monkeypatch.setattr(
        clothes.httpx, "AsyncClient", lambda: real(transport=httpx.MockTransport(cdn))
    )
    dress = clothes.livostyle(livo(), "loc")
    dead = clothes.livostyle(livo(handle="dead", images=[{"url": "https://cdn/x.jpg"}]), "loc")
    left_out = await clothes.keep_working_photos([dress, dead])
    assert [f["originalSource"] for f in dress["files"]] == ["https://cdn/0.jpg"]
    assert left_out == [dead]


def test_demo_product_loses_the_shop_it_came_from():
    p = clothes.demo(blazer(), "loc")
    assert p["handle"] == "demo-grey-blazer" and p["productType"] == "Coats & jackets"
    assert p["tags"] == ["Women", "Men"]  # unisex
    assert p["descriptionHtml"] == "<p>Knit blazer with soft lapels. Color Grey.</p>"
    assert [o["name"] for o in p["productOptions"]] == ["Color", "Size"]
    assert len(p["variants"]) == 2 and len(p["files"]) == 2  # the repeated size counts once


async def test_demo_products_can_be_removed_in_one_go(store):
    products = [clothes.livostyle(livo(), "loc"), clothes.demo(blazer(), "loc")]
    await load_store.create_all(products, limit=None)
    gid = "gid://demo-grey-blazer"
    await qdrant.upsert(
        COLLECTION, points=[models.PointStruct(id=point_id(gid), vector={}, payload={})]
    )
    await remove_demo.main()
    assert [p["handle"] for p in store.created] == ["livo-wrap-dress"]
    assert await qdrant.retrieve(COLLECTION, ids=[point_id(gid)]) == []


def test_the_result_is_emailed_with_the_skipped_list(monkeypatch, tmp_path):
    import scripts.email_me as email_me

    sent = []

    class Gmail:
        def __init__(self, host, port):
            assert (host, port) == ("smtp.gmail.com", 465)

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def login(self, address, password):
            assert (address, password) == ("me@gmail.com", "abcdefghijklmnop")

        def send_message(self, message):
            sent.append(message)

    monkeypatch.setattr(email_me.smtplib, "SMTP_SSL", Gmail)
    monkeypatch.setenv("GMAIL_ADDRESS", "me@gmail.com")
    monkeypatch.setenv("GMAIL_APP_PASSWORD", "abcd efgh\u00a0ijkl mnop")  # as Google shows it
    log, skipped = tmp_path / "run.log", tmp_path / "skipped.csv"
    log.write_text("Result: 20 created, 1 failed\n" + "\n".join(f"line {i}" for i in range(100)))
    skipped.write_text("handle,title,reason\n")
    email_me.main("Load finished", str(log), str(skipped), str(tmp_path / "missing.csv"))
    [message] = sent
    assert message["To"] == "me@gmail.com" and message["Subject"] == "Load finished"
    body = message.get_body().get_content()
    assert body.startswith("20 created, 1 failed\n")  # though long before the end of the log
    assert "line 99" in body and "line 39" not in body  # only the end of the log
    assert [a.get_filename() for a in message.iter_attachments()] == ["run.log", "skipped.csv"]


def test_each_type_has_one_name():
    names = {
        "Dress": [("Dresses", ""), ("Sweater Mini Dress", ""), ("T-Shirt Dress", "")],
        "Matching set": [("T-Shirt and Shorts Set", ""), ("Sweatsuit", "")],
        "Coats & jackets": [("Shirt Jacket", ""), ("Outerwear", "Frech Bomber")],
        "Earrings": [("Jewelry", "US Flag Drop Earrings")],
        "Sneakers": [("Shoes", "Low Top Sneaker")],
        "Shoes": [("Shoes", "Donna Low Top")],
        "Belt": [("Accessories", "Ring Belt")],
        "Clothing": [("", "Second Skin in Nude")],
    }
    for name, examples in names.items():
        for kind, title in examples:
            assert clothes.one_type(kind, title) == name
            assert clothes.one_type(name, title) == name  # running it again changes nothing


async def test_merge_types_changes_only_the_clothes(store, capsys):
    store.add(
        make_product(1, "Wrap dress", "Red", handle="livo-wrap", productType="Midi Dress"),
        make_product(2, "Silk dress", "Red", handle="demo-silk", productType="Dress"),
        make_product(3, "Oxford", "Black", handle="abo-oxford", productType="Dress shoes"),
    )

    def types():
        return [p["productType"] for p in store.products.values()]

    await merge_types.main(preview=True)
    assert types() == ["Midi Dress", "Dress", "Dress shoes"]
    await merge_types.main(preview=False)
    assert types() == ["Dress", "Dress", "Dress shoes"]
    out = capsys.readouterr().out
    assert "Dress: Midi Dress 1" in out and "Result: 1 types changed, 0 failed" in out
