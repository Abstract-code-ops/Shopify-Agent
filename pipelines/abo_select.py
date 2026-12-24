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
  selected_summary.txt   counts per type and duplicates removed

Duplicates: ABO often lists the same item several times (other countries,
sizes or metals). A product is skipped when its brand + title (without the size)
or its main photo is already taken. Photos used by more than one listing (gift boxes, size
charts, twin listings) are dropped from every product's photo list, so a photo
search can't "win" by matching a shared picture.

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


def clean(text: str) -> str:
    """Title or brand without Amazon's own label, the shoe size and what follows it."""
    text = re.sub(r"\bAmazon Brand\b[\s:–-]*", "", text)
    if (size := SHOE_SIZE.search(text)) and size.start() > 15:
        text = text[: size.start()]
    text = re.sub(r"(\b\w[\w ]*?) \(\1\)", r"\1", text)  # Black (Black)
    if text.count("(") != text.count(")"):
        text = text.replace("(", " ").replace(")", " ")
    return re.sub(r"\s+", " ", text).strip(" ,-/")


def product_type(rec: dict) -> str:
    vals = [x.get("value", "") for x in rec.get("product_type") or [] if isinstance(x, dict)]
    return vals[0].upper() if vals else "UNKNOWN"


def image_ids(rec: dict, image_paths: dict[str, str]) -> list[str]:
    ids = [rec.get("main_image_id")] + list(rec.get("other_image_id") or [])
    return [i for i in ids if i in image_paths]


def usable(rec: dict, image_paths: dict[str, str]) -> bool:
    # Japanese listings have machine-spelled "English" titles nobody can search for.
    title = first(rec.get("item_name"))
    readable = title and rec.get("country") != "JP" and not re.search(r"[\u3000-\u9fff]", title)
    return bool(readable) and rec.get("main_image_id") in image_paths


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


def cmd_select(args) -> None:
    data_dir = Path(args.data_dir)
    listings, image_paths = load(data_dir)
    types = [t.strip().upper() for t in args.types.split(",") if t.strip()]
    rng = random.Random(args.seed)

    # Candidates per type: products with extra photos first (they power the evals).
    pools = {t: [] for t in types}
    for rec in listings:
        pt = product_type(rec)
        if pt in pools and usable(rec, image_paths):
            pools[pt].append(rec)
    uses = Counter(i for t in types for rec in pools[t] for i in set(image_ids(rec, image_paths)))
    shared = {i for i, n in uses.items() if n > 1}

    def own_images(rec: dict) -> list[str]:
        main, *rest = image_ids(rec, image_paths)
        return [main] + [i for i in rest if i not in shared]

    for t in types:
        rng.shuffle(pools[t])
        pools[t].sort(key=lambda r: len(own_images(r)) < 2)

    # Even split; a type that runs short leaves its quota to the others.
    quota = {t: args.total // len(types) for t in types}
    quota[types[0]] += args.total - sum(quota.values())
    chosen = {t: [] for t in types}
    seen_titles, seen_mains, taken, dupes = set(), set(), set(), {t: set() for t in types}

    def take(t: str, want: int) -> None:
        for rec in pools[t]:
            if len(chosen[t]) >= want:
                return
            if id(rec) in taken:
                continue
            # The same shoe in another size, or necklace in another length, is a duplicate.
            title = CHAIN_LENGTH.sub("", clean(first(rec.get("item_name"))))
            key = re.sub(r"\W+", " ", f"{clean(first(rec.get('brand')))} {title}").lower().strip()
            main = rec["main_image_id"]
            if key in seen_titles or main in seen_mains:
                dupes[t].add(id(rec))
                continue
            seen_titles.add(key)
            seen_mains.add(main)
            taken.add(id(rec))
            chosen[t].append(rec)

    for t in types:
        take(t, quota[t])
    for t in types:  # top up from types with spare products
        short = args.total - sum(len(v) for v in chosen.values())
        if short > 0:
            take(t, len(chosen[t]) + short)

    out = data_dir / "selected.jsonl"
    with open(out, "w", encoding="utf-8") as f:
        for t in types:
            for rec in chosen[t]:
                imgs = [image_paths[i] for i in own_images(rec)]
                f.write(
                    json.dumps(
                        {
                            "abo_id": rec.get("item_id"),
                            "product_type": t,
                            "title": clean(first(rec.get("item_name"))),
                            "brand": clean(first(rec.get("brand"))),
                            "bullets": english(rec.get("bullet_point"))[:6],
                            "color": first(rec.get("color")),
                            "material": first(rec.get("material")),
                            "style": first(rec.get("style")),
                            "keywords": english(rec.get("item_keywords"))[:15],
                            "images": [url(p, "original") for p in imgs],
                            "images_small": [url(p, "small") for p in imgs],
                        },
                        ensure_ascii=False,
                    )
                    + "\n"
                )

    total = sum(len(v) for v in chosen.values())
    lines = [f"Selected {total:,} products (seed {args.seed})"]
    for t in types:
        multi = sum(len(own_images(r)) > 1 for r in chosen[t])
        lines.append(
            f"  {t:<12} {len(chosen[t]):>5,} chosen of {len(pools[t]):,} usable "
            f"— {multi:,} with 2+ own photos, {len(dupes[t]):,} duplicates skipped"
        )
    lines.append(f"  {len(shared):,} photos shared by 2+ listings were left out")
    if total < args.total:
        lines.append(f"  ⚠ only {total:,} found — lower --total or add a type")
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
