import pytest

from pipelines import abo_select, load_store


def abo(title: str, color: str = "", material: str = "", shoe: bool = True, abo_id: str = "B1"):
    return {
        "abo_id": abo_id,
        "product_type": "SHOES" if shoe else "FINENECKLACEBRACELETANKLET",
        "title": title,
        "brand": "",
        "bullets": ["Soft & light"],
        "color": color,
        "material": material,
        "images": [f"https://abo/{i}.jpg" for i in range(6)],
    }


@pytest.mark.parametrize(
    "product, expected",
    [
        (abo("Women's Block Heel Ankle Boots", "Black (Schwarz)", "Faux Leather"),
         ["Boots", "Black", "Faux leather", "Women"]),
        (abo("Men's Running Shoe", "Navy/White"), ["Athletic shoes", "Blue", None, "Men"]),
        (abo("Girls' Heeled Sandal", "Tan", "leather"), ["Sandals", "Brown", "Leather", "Kids"]),
        (abo("18k Yellow Gold Plated Sterling Silver Tennis Bracelet", shoe=False),
         ["Bracelet", "Gold", "Sterling silver", None]),
        (abo("10k White Gold Heart Anklet", "white-gold", "white-gold", shoe=False),
         ["Anklet", "Silver", "Gold", None]),
        (abo("Diamond Pendant", shoe=False), ["Necklace", None, None, None]),
        (abo("Oval Locket Necklace", "White", "sterling-silver", shoe=False),
         ["Necklace", "Silver", "Sterling silver", None]),
        (abo("Platinum Plated Sterling Silver Necklace", shoe=False),
         ["Necklace", "Silver", "Sterling silver", None]),
        (abo("Women's Embellished Slide Smoking Loafer, Black"), ["Flats", "Black", None, "Women"]),
        (abo("find. Espadrille Trainers Gold"), ["Sneakers", "Gold", None, None]),
    ],
)  # fmt: skip
def test_messy_abo_text_becomes_clean_attributes(product, expected):
    built = load_store.build_product(product, "loc")
    options = {o["name"]: o["values"][0]["name"] for o in built["productOptions"]}
    shopper = (built["tags"] or [None])[0]
    assert [
        built["productType"],
        options.get("Color"),
        options.get("Material"),
        shopper,
    ] == expected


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
