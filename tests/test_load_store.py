import pytest

from pipelines import abo_select, load_store


def abo(title: str, color="", material="", shoe=True, abo_id="B1", about="Nice", sizes=()):
    return {
        "abo_id": abo_id,
        "product_type": "SHOES" if shoe else "FINENECKLACEBRACELETANKLET",
        "title": title,
        "brand": "",
        "description": [about],
        "category": "",
        "color": color,
        "material": material,
        "sizes": [{"size": s, "abo_id": f"{abo_id}-{i}"} for i, s in enumerate(sizes)],
        "images": [f"https://abo/{i}.jpg" for i in range(6)],
    }


def jewel(*args, **kwargs):
    return abo(*args, shoe=False, **kwargs)


@pytest.mark.parametrize(
    "product, expected",
    [
        (abo("Women's Block Heel Ankle Boots", "Black (Schwarz)", "Faux Leather"),
         ["Boots", "Black", "Faux leather", "Women"]),
        (abo("Men's Running Shoe", "Navy/White"), ["Athletic shoes", "Blue", None, "Men"]),
        (abo("Girls' Heeled Sandal", "Tan", "leather"), ["Sandals", "Brown", "Leather", "Kids"]),
        (abo("Women's Embellished Slide Smoking Loafer, Black"), ["Flats", "Black", None, "Women"]),
        (abo("find. Espadrille Trainers Gold"), ["Sneakers", "Gold", None, None]),
        # The title says nothing: the description does.
        (abo("Hurley-1", about="Men's black leather loafers. Heel type: flat"),
         ["Flats", "Black", "Leather", "Men"]),
        (abo("Hurley-1", about="Heel type: flat"), ["Flats", None, None, None]),
        # "Yellow" and "white" in jewelry: the title first, then the description.
        (jewel("18k Yellow Gold Plated Sterling Silver Tennis Bracelet"),
         ["Bracelet", "Yellow gold", "Sterling silver", None]),
        (jewel("Heart Pendant", "Yellow", about="Crafted in 14k gold"),
         ["Necklace", "Yellow gold", "Gold", None]),
        (jewel("Heart Pendant", "White", about="10k white gold, set with diamonds"),
         ["Necklace", "White gold", "Gold", None]),
        (jewel("Oval Locket Necklace", "White", about="Made of sterling silver"),
         ["Necklace", "Silver", "Sterling silver", None]),
        (jewel("Pearl Necklace", "White", about="Freshwater pearls"),
         ["Necklace", "White", None, None]),
        (jewel("Platinum Plated Sterling Silver Necklace"),
         ["Necklace", "Silver", "Sterling silver", None]),
        (jewel("Diamond Pendant", about="Goes with the matching bracelet"),
         ["Necklace", None, None, None]),
    ],
)  # fmt: skip
def test_messy_abo_text_becomes_clean_attributes(product, expected):
    built = load_store.build_product(product, "loc")
    options = {o["name"]: o["values"][0]["name"] for o in built["productOptions"]}
    shopper = (built["tags"] or [None])[0]
    found = [built["productType"], options.get("Color"), options.get("Material"), shopper]
    assert found == expected


def test_unreadable_title_is_written_from_the_description():
    product = jewel("", about="A platinum necklace with a diamond in a heart. Diamond: 0.1 ct")
    built = load_store.build_product(product | {"brand": "AJC"}, "loc")
    assert built["title"] == "AJC Platinum Diamond Heart Necklace"


def test_sizes_become_variants_of_one_product():
    shoe = abo("Black Loafer", sizes=["UK 7 / EU 41", "UK 8 / EU 42"])
    built = load_store.build_product(shoe, "loc")
    assert [o["name"] for o in built["productOptions"]] == ["Color", "Size"]
    assert [v["optionValues"][1]["name"] for v in built["variants"]] == [
        "UK 7 / EU 41",
        "UK 8 / EU 42",
    ]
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


def test_a_readable_description_is_required():
    def points(*texts, **extra):
        tagged = [{"language_tag": "en_US", "value": t} for t in texts]
        return abo_select.description(listing(1, "x", bullet_point=tagged, **extra))

    assert points("Outer material: leather", "Closure: lace-up, <b>round</b> toe")[1] == (
        "Closure: lace-up, round toe"
    )
    assert points() == [] and points("Shoes") == []
    assert points("daiyamondo puratina ha-to pendanto nekkuresu", country="JP") == []
    assert points("プラチナ", "A platinum pendant with a diamond", country="JP") == [
        "A platinum pendant with a diamond"
    ]


def test_prices_are_the_same_every_time():
    first, second = (load_store.build_product(abo("Shoe"), "loc") for _ in range(2))
    assert first == second and len(first["files"]) == load_store.MAX_PHOTOS


async def test_second_run_only_creates_what_is_missing(store, capsys):
    selected = [abo("Shoe", abo_id="A"), abo("A bad one", abo_id="B"), abo("Boot", abo_id="C")]
    await load_store.load(selected, limit=1)
    assert [p["handle"] for p in store.created] == ["abo-a"]
    await load_store.load(selected, limit=None)
    assert [p["handle"] for p in store.created] == ["abo-a", "abo-c"]
    assert "abo-b: [{'message': 'bad title'}]" in capsys.readouterr().out
