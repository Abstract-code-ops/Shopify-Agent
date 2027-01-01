from typing import get_args

import pytest

from pipelines import abo_select, describe, load_store


def abo(abo_id="B1", shoe=True, sizes=()) -> dict:
    return {
        "abo_id": abo_id,
        "product_type": "SHOES" if shoe else "FINENECKLACEBRACELETANKLET",
        "title": "messy title",
        "sizes": [{"size": s, "abo_id": f"{abo_id}-{i}"} for i, s in enumerate(sizes)],
        "images": [f"https://abo/{i}.jpg" for i in range(6)],
    }


def text(**changes) -> dict:
    return {
        "title": "Black Leather Loafer",
        "description": "A slip-on <loafer> with a low heel.",
        "brand": "",
        "product_type": "Flats",
        "color": "Black",
        "material": "Leather",
        "shopper": "Men",
    } | changes


def test_written_text_becomes_a_shopify_product():
    built = load_store.build_product(abo(), text(), "loc")
    assert built["title"] == "Black Leather Loafer" and built["vendor"] == "Unbranded"
    assert "&lt;loafer&gt;" in built["descriptionHtml"] and built["tags"] == ["Men"]
    assert built["category"].endswith("/aa-8-9")
    assert len(built["files"]) == load_store.MAX_PHOTOS


def test_what_is_not_known_is_left_out():
    unknown = text(material="Not stated", shopper="Not stated")
    built = load_store.build_product(abo(), unknown, "loc")
    assert [o["name"] for o in built["productOptions"]] == ["Color"] and built["tags"] == []


@pytest.mark.parametrize(
    "title, shoe, wrong",
    [
        ("Gold Plated Hoop Earrings", False, True),
        ("Sterling Silver Band Ring", False, True),
        ("Silver Necklace and Earrings Set", False, False),
        ("Open Ring Pendant", False, False),
        ("Sterling Silver Earthy Bead Strand", False, False),
        ("Flavia Toe Ring Sandals", True, False),
    ],
)
def test_earrings_and_rings_are_left_out(title, shoe, wrong):
    assert load_store.misfiled(abo(shoe=shoe), text(title=title)) == wrong


def test_every_type_has_a_shopify_category():
    types = get_args(describe.Description.model_fields["product_type"].annotation)
    assert set(types) == set(load_store.CATEGORIES)


def test_sizes_become_variants_of_one_product():
    built = load_store.build_product(abo(sizes=["UK 7 / EU 41", "UK 8 / EU 42"]), text(), "loc")
    assert [o["name"] for o in built["productOptions"]] == ["Color", "Material", "Size"]
    sizes = [v["optionValues"][2]["name"] for v in built["variants"]]
    assert sizes == ["UK 7 / EU 41", "UK 8 / EU 42"]
    assert len({v["price"] for v in built["variants"]}) == 1


@pytest.mark.parametrize(
    "title, cleaned",
    [
        ("Amazon Brand - Symbol Men's Brown Leather Thong Sandals-7 UK (41 EU) (8 US) (AZ-KY-408B)",
         "Symbol Men's Brown Leather Thong Sandals"),
        ("FLAVIA Women's Pink Running Shoes-UK7 (FKT/SD-0053/PNK)",
         "FLAVIA Women's Pink Running Shoes"),
        ("The Fix Amazon Brand Women's Block Heel Dress Sandal, Summer Navy, 10 B US",
         "The Fix Women's Block Heel Dress Sandal, Summer Navy"),
        ("find. FERN-S-SH-1-70 Sling Back Heels, Black (Black), 6 UK",
         "find. FERN-S-SH-1-70 Sling Back Heels, Black"),
        ("find. Espadrille Trainers Gold), 3/ 3.5 UK", "find. Espadrille Trainers Gold"),
        ("Symbol Men's Khaki Canvas Sneakers-7 UK/India (41 EU) (AZ-GI-370B)",
         "Symbol Men's Khaki Canvas Sneakers"),
        ("Klepe Boy's White/Green Running Shoes-2 UK (34 EU) (3 Kids US) (KD/KPK-10/WHT)",
         "Klepe Boy's White/Green Running Shoes"),
        ('ellie byrd 10k Gold Two Tone Initial "A" Disc Necklace, 18"',
         'ellie byrd 10k Gold Two Tone Initial "A" Disc Necklace, 18"'),
        ("Amazon Brand - Symbol", "Symbol"),
    ],
)  # fmt: skip
def test_titles_lose_sizes_and_codes(title, cleaned):
    assert abo_select.clean(title) == cleaned


def listing(n: int, title: str, photo: str = "", **extra) -> dict:
    return {
        "item_id": f"B{n}",
        "item_name": [{"language_tag": "en_US", "value": title}],
        "bullet_point": [{"language_tag": "en_US", "value": "Black loafers with a rubber sole"}],
        "main_image_id": photo or f"photo{n}",
    } | extra


def test_same_shoe_in_other_sizes_is_one_product():
    groups = abo_select.group_listings(
        [
            listing(1, "Symbol Men's Black Loafers-7 UK (41 EU) (AZ-1)"),
            listing(2, "Symbol Men's Black Loafers-8 UK (42 EU) (AZ-1)"),
            listing(3, "Symbol Men's Black Loafers-8 UK (42 EU) (AZ-2)"),  # another design
            listing(4, "Symbol Loafers for Men-9 UK (43 EU) (X)", photo="photo2"),  # same photo
        ]
    )
    assert [[r["item_id"] for r in g] for g in groups] == [["B1", "B2", "B4"], ["B3"]]
    record = abo_select.build_record("SHOES", groups[0], ["photo1"], {"photo1": "a.jpg"})
    assert [s["size"] for s in record["sizes"]] == ["UK 7 / EU 41", "UK 8 / EU 42", "UK 9 / EU 43"]


def test_other_languages_are_kept_when_there_is_no_english():
    japanese = {"language_tag": "ja_JP", "value": "プラチナ"}
    assert abo_select.description(listing(1, "x", bullet_point=[japanese])) == ["プラチナ"]
    english = {"language_tag": "en_US", "value": "<b>Platinum</b>"}
    assert abo_select.description(listing(1, "x", bullet_point=[japanese, english])) == ["Platinum"]


def test_material_is_also_read_from_the_fabric_field():
    velvet = listing(1, "A Loafer", fabric_type=[{"language_tag": "en_US", "value": "Velvet"}])
    record = abo_select.build_record("SHOES", [velvet], ["photo1"], {"photo1": "a.jpg"})
    assert record["material"] == "Velvet"


def test_prices_are_the_same_every_time():
    first, second = (load_store.build_product(abo(), text(), "loc") for _ in range(2))
    assert first == second


async def test_second_run_only_creates_what_is_missing(store, capsys):
    good, bad = [(abo("A"), text()), (abo("C"), text())], (abo("B"), text(title="A bad one"))
    await load_store.load(good, limit=1)
    assert len(store.created) == 1
    await load_store.load([*good, bad], limit=None)
    assert sorted(p["handle"] for p in store.created) == ["abo-a", "abo-c"]
    out = capsys.readouterr().out
    assert "abo-b: [{'message': 'bad title'}]" in out
    assert "Result: 1 created in 0.0 min, 1 failed, 1 already there" in out
