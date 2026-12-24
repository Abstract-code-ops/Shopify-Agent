#!/usr/bin/env python3
"""
abo_select.py — count and select Amazon Berkeley Objects (ABO) products.

Standard library only, so it runs anywhere Python 3.10+ is installed.

  # 1. Download listings + image index (once) and count every product type
  python3 pipelines/abo_select.py stats

  # 2. Pick the demo catalog
  python3 pipelines/abo_select.py select --total 3000 --types FINENECKLACEBRACELETANKLET,SHOES

Outputs (in ./data/abo):
  stats.csv              every product type: total, usable, usable with 2+ images
  selected.jsonl         one product per line, cleaned, with image URLs
  selected_summary.txt   counts per type: left out, combined, photos, sizes

What gets in: an English title, a main photo and an English description.
Japanese listings have machine-spelled titles nobody can read, so those are
dropped and load_store.py writes a new one from the description.

Listings of the same product are combined into one: they share the main photo,
or the brand, title, color and model code once the size is taken out. Shoe sizes
are kept as a list. Photos used by several products (gift boxes, size charts)
are left out, so a photo search can't "win" by matching a shared picture.

Licence: ABO is CC BY-NC 4.0 — non-commercial use, attribution required.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import random
import re
import tarfile
import urllib.request
from collections import Counter
from pathlib import Path

BASE = "https://amazon-berkeley-objects.s3.amazonaws.com"
LISTINGS_TAR = f"{BASE}/archives/abo-listings.tar"
IMAGES_CSV = f"{BASE}/images/metadata/images.csv.gz"
DEFAULT_TYPES = "FINENECKLACEBRACELETANKLET,SHOES"


# ── Data download ─────────────────────────────────────────────────────


def download(url: str, dest: Path) -> None:
    if dest.exists() and dest.stat().st_size > 0:
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    print(f"  ↓ {url}")
    tmp = dest.with_suffix(dest.suffix + ".part")
    with urllib.request.urlopen(url) as r, open(tmp, "wb") as f:
        while chunk := r.read(1 << 20):
            f.write(chunk)
    tmp.rename(dest)


def load(data_dir: Path) -> tuple[list[dict], dict[str, str]]:
    """Return all listings and a map image_id → image path."""
    meta_dir = data_dir / "listings" / "metadata"
    if not any(meta_dir.glob("*.json.gz")):
        tar_path = data_dir / "abo-listings.tar"
        download(LISTINGS_TAR, tar_path)
        with tarfile.open(tar_path) as t:
            members = [m for m in t.getmembers() if m.name.endswith(".json.gz")]
            kwargs = {"filter": "data"} if hasattr(tarfile, "data_filter") else {}
            t.extractall(data_dir, members=members, **kwargs)
    images_csv = data_dir / "images.csv.gz"
    download(IMAGES_CSV, images_csv)

    listings = []
    for path in sorted(meta_dir.glob("*.json.gz")):
        with gzip.open(path, "rt", encoding="utf-8") as f:
            listings += [json.loads(line) for line in f if line.strip()]
    with gzip.open(images_csv, "rt", encoding="utf-8") as f:
        image_paths = {row["image_id"]: row["path"] for row in csv.DictReader(f)}
    return listings, image_paths


# ── ABO fields: most text is [{"language_tag": "en_US", "value": ...}] ─


def english(field) -> list[str]:
    if not field:
        return []
    if isinstance(field, str):
        return [field]
    return [
        str(x["value"]).strip()
        for x in field
        if isinstance(x, dict) and x.get("value") and x.get("language_tag", "en").startswith("en")
    ]


def first(field) -> str:
    vals = english(field)
    return vals[0] if vals else ""


# "8 UK", "10 B US", "3 Kids US", "UK7", "Size 7"
SHOE_SIZE = re.compile(
    r"\bsize\s?\d"
    r"|\b\d{1,2}(\.5|½)?(\s?/\s?\d{1,2}(\.5)?)?\s?([A-Z0-9]{1,3}\s)?(Kids\s)?(UK|US|EU)\b"
    r"|\b(UK|US|EU)\s?\d",
    re.I,
)
CHAIN_LENGTH = re.compile(r"\b\d+(\.\d+)?\s?(\"|''|”|-?inch).*", re.I)
JAPANESE = re.compile(r"[\u3000-\u9fff]")
COMMON_WORDS = {
    *("the and with for of is this that from are you your can it in on to by as".split()),
    *("gold silver platinum diamond pearl necklace pendant bracelet chain leather".split()),
    *("shoes sole heel upper".split()),
}


def split_size(title: str) -> tuple[str, str]:
    """ "Black Loafers-7 UK (41 EU) (AZ-1)" → "Black Loafers", "7 UK (41 EU) (AZ-1)"."""
    size = SHOE_SIZE.search(title)
    if size and size.start() > 15:
        return title[: size.start()], title[size.start() :]
    return title, ""


def clean(text: str) -> str:
    """Title or brand without Amazon's own label, the shoe size and what follows it."""
    text = split_size(re.sub(r"\bAmazon Brand\b[\s:–-]*", "", text))[0]
    text = re.sub(r"(\b\w[\w ]*?) \(\1\)", r"\1", text)  # Black (Black)
    if text.count("(") != text.count(")"):
        text = text.replace("(", " ").replace(")", " ")
    return re.sub(r"\s+", " ", text).strip(" ,-/")


def shoe_size(title: str) -> tuple[float, str]:
    """A number to sort by and a label: "7 UK (41 EU) (8 US)" → 7, "UK 7 / EU 41"."""
    text = split_size(title)[1].replace("½", ".5")
    found = re.findall(r"(\d{1,2}(?:\.5)?)\s?(?:[A-Z0-9]{1,3}\s)?(UK|EU|US)\b", text)
    found = found or [(n, system) for system, n in re.findall(r"(UK|EU|US)\s?(\d{1,2})", text)]
    numbers = {system: n for n, system in reversed(found)}
    systems = [k for k in ("UK", "EU") if k in numbers] or list(numbers)[:1]
    if not systems:
        return 0, ""
    return float(numbers[systems[0]]), " / ".join(f"{k} {numbers[k]}" for k in systems)


def model_code(title: str) -> str:
    """The seller's code after the size, without a size at its end: "(Gallery-1-04)"."""
    codes = re.findall(r"\(([^()]*\d[^()]*)\)", split_size(title)[1])
    codes = [c for c in codes if not SHOE_SIZE.search(c)]
    number = f"{shoe_size(title)[0]:g}"
    return re.sub(rf"[-_ ]0?{re.escape(number)}$", "", codes[-1]) if codes else ""


def description(rec: dict) -> list[str]:
    """The English description, one entry per point; empty when there is nothing readable."""
    points = english(rec.get("bullet_point")) + english(rec.get("product_description"))
    points = [re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", p)).strip() for p in points]
    points = [p for p in dict.fromkeys(points) if p and not JAPANESE.search(p)]
    words = re.findall(r"[a-z]+", " ".join(points).lower())
    readable = len(words) >= 3
    if rec.get("country") == "JP":  # may be Japanese spelled with English letters
        readable = readable and len(COMMON_WORDS.intersection(words)) >= 3
    return points if readable else []


def garbled(rec: dict) -> bool:
    return rec.get("country") == "JP" or bool(JAPANESE.search(first(rec.get("item_name"))))


def product_type(rec: dict) -> str:
    vals = [x.get("value", "") for x in rec.get("product_type") or [] if isinstance(x, dict)]
    return vals[0].upper() if vals else "UNKNOWN"


def image_ids(rec: dict, image_paths: dict[str, str]) -> list[str]:
    ids = [rec.get("main_image_id")] + list(rec.get("other_image_id") or [])
    return [i for i in ids if i in image_paths]


def usable(rec: dict, image_paths: dict[str, str]) -> bool:
    return bool(
        first(rec.get("item_name")) and rec.get("main_image_id") in image_paths and description(rec)
    )


def url(path: str, size: str) -> str:
    return f"{BASE}/images/{size}/{path}"  # small = max 256 px, original = full size


# ── Commands ──────────────────────────────────────────────────────────


def cmd_stats(args) -> None:
    data_dir = Path(args.data_dir)
    listings, image_paths = load(data_dir)
    total, ok, multi = Counter(), Counter(), Counter()
    for rec in listings:
        pt = product_type(rec)
        total[pt] += 1
        if usable(rec, image_paths):
            ok[pt] += 1
            multi[pt] += len(image_ids(rec, image_paths)) > 1

    out = data_dir / "stats.csv"
    with open(out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["product_type", "total", "usable", "usable_with_2plus_images"])
        for pt, n in total.most_common():
            w.writerow([pt, n, ok[pt], multi[pt]])
    print(f"{len(listings):,} listings, {len(total)} product types → {out}")
    for pt in args.types.split(","):
        pt = pt.strip().upper()
        print(f"  {pt:<24} usable {ok[pt]:>6,}   2+ images {multi[pt]:>6,}")


def group_listings(listings: list[dict]) -> list[list[dict]]:
    """Listings of the same product together. Two listings that share either their
    main photo or their name end up in one group."""
    group_of: dict[str, list[dict]] = {}
    for rec in listings:
        title = first(rec.get("item_name"))
        keys = [f"photo {rec['main_image_id']}"]
        if not garbled(rec):
            name = [clean(first(rec.get("brand"))), CHAIN_LENGTH.sub("", clean(title))]
            name += [first(rec.get("color")), model_code(title)]
            keys.append(re.sub(r"\W+", " ", " ".join(name)).lower().strip())
        hits = {id(group_of[k]): group_of[k] for k in keys if k in group_of}
        group, *others = hits.values() or [[]]
        for other in others:  # this listing connects two groups
            group += other
            group_of |= {k: group for k, g in group_of.items() if g is other}
        group.append(rec)
        group_of |= dict.fromkeys(keys, group)
    return list({id(g): g for g in group_of.values()}.values())


def build_record(pt: str, group: list[dict], photos: list[str], image_paths: dict) -> dict:
    """One product for selected.jsonl. The listing with the most photos leads the group."""
    lead = group[0]
    sizes = {}
    if pt == "SHOES":
        for rec in group:
            number, label = shoe_size(first(rec.get("item_name")))
            if label:
                sizes.setdefault(label, (number, rec["item_id"]))
    nodes = [str(v) for n in lead.get("node") or [] for v in n.values() if "/" in str(v)]
    brand = clean(first(lead.get("brand")))
    return {
        "abo_id": lead["item_id"],
        "product_type": pt,
        "title": "" if garbled(lead) else clean(first(lead.get("item_name"))),
        "brand": "" if JAPANESE.search(brand) else brand,
        "description": description(lead),
        "category": nodes[0] if nodes else "",
        "color": first(lead.get("color")),
        "material": first(lead.get("material")),
        "sizes": [
            {"size": label, "abo_id": abo_id}
            for label, (_, abo_id) in sorted(sizes.items(), key=lambda s: s[1][0])
        ],
        "images": [url(image_paths[i], "original") for i in photos],
        "images_small": [url(image_paths[i], "small") for i in photos],
    }


def cmd_select(args) -> None:
    data_dir = Path(args.data_dir)
    listings, image_paths = load(data_dir)
    types = [t.strip().upper() for t in args.types.split(",") if t.strip()]
    rng = random.Random(args.seed)

    found, groups = Counter(), {}
    for t in types:
        of_type = [rec for rec in listings if product_type(rec) == t]
        kept = [rec for rec in of_type if usable(rec, image_paths)]
        found[t] = len(of_type)
        groups[t] = group_listings(kept)

    uses = Counter(
        image
        for t in types
        for group in groups[t]
        for image in {i for rec in group for i in image_ids(rec, image_paths)}
    )
    shared = {i for i, n in uses.items() if n > 1}

    def photos(group: list[dict]) -> list[str]:
        """The lead's main photo, then every photo that no other product uses."""
        main = group[0]["main_image_id"]
        rest = [i for rec in group for i in image_ids(rec, image_paths)]
        return list(dict.fromkeys([main] + [i for i in rest if i not in shared]))

    # Even split; a type that runs short leaves its share to the others.
    # Products with extra photos come first: they power the evals.
    for t in types:
        for group in groups[t]:
            group.sort(key=lambda r: (garbled(r), -len(image_ids(r, image_paths))))
        rng.shuffle(groups[t])
        groups[t].sort(key=lambda group: len(photos(group)) < 2)
    chosen, left = {}, args.total
    by_size = sorted(types, key=lambda t: len(groups[t]))
    for i, t in enumerate(by_size):
        chosen[t] = groups[t][: left // (len(types) - i)]
        left -= len(chosen[t])

    records = [
        build_record(t, group, photos(group), image_paths) for t in types for group in chosen[t]
    ]
    out = data_dir / "selected.jsonl"
    with open(out, "w", encoding="utf-8") as f:
        f.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in records)

    lines = [f"Selected {len(records):,} products (seed {args.seed})"]
    for t in types:
        mine = [r for r in records if r["product_type"] == t]
        kept = sum(len(g) for g in groups[t])
        lines += [
            f"  {t}: {len(mine):,} chosen of {len(groups[t]):,}",
            f"    {found[t]:,} listings, {found[t] - kept:,} left out (no readable description, "
            f"title or photo), {kept - len(groups[t]):,} combined with another listing",
            f"    {sum(len(r['images']) > 1 for r in mine):,} with 2+ own photos, "
            f"{sum(len(r['sizes']) > 1 for r in mine):,} with 2+ sizes, "
            f"{sum(not r['title'] for r in mine):,} need a title from the description",
        ]
    if left:
        lines.append(f"  ⚠ only {len(records):,} found — lower --total or add a type")
    summary = "\n".join(lines)
    (data_dir / "selected_summary.txt").write_text(summary + "\n")
    print(summary + f"\nWritten: {out}")


def main() -> None:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--data-dir", default="data/abo")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("stats", help="count every product type → stats.csv")
    s.add_argument("--types", default=DEFAULT_TYPES, help="types to print on screen")
    s.set_defaults(func=cmd_stats)
    sel = sub.add_parser("select", help="write the catalog → selected.jsonl")
    sel.add_argument("--types", default=DEFAULT_TYPES, help="names from stats.csv")
    sel.add_argument("--total", type=int, default=3000)
    sel.add_argument("--seed", type=int, default=42)
    sel.set_defaults(func=cmd_select)
    args = p.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
