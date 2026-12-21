#!/usr/bin/env python3
"""
abo_select.py — count and select Amazon Berkeley Objects (ABO) products.

Standard library only, so it runs on a fresh server before uv is set up.

  # 1. Download listings + image index (once) and show what's available
  python3 scripts/abo_select.py stats

  # 2. Pick the demo catalog: 3,000 products, chairs and lamps
  python3 scripts/abo_select.py select --total 3000 --types CHAIR,LAMP

Outputs (in ./data/abo by default):
  abo-listings.tar, listings/metadata/*.json.gz, images.csv.gz   (downloads)
  stats.csv              product types, total vs usable counts
  selected.jsonl         one product per line, cleaned, with image URLs
  selected_summary.txt   counts per type and image coverage

Licence: ABO is CC BY-NC 4.0 — non-commercial use, attribution required.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import io
import json
import random
import sys
import tarfile
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path

BASE = "https://amazon-berkeley-objects.s3.amazonaws.com"
LISTINGS_TAR = f"{BASE}/archives/abo-listings.tar"
IMAGES_CSV = f"{BASE}/images/metadata/images.csv.gz"
IMAGE_URL = BASE + "/images/{size}/{path}"   # size: small (max 256 px) or original

# Words that mark a product type as part of a family. CHAIR also catches
# OFFICE_CHAIR etc.; the stats table shows exactly which types matched.
FAMILY_WORDS = {
    "CHAIR": ("CHAIR", "STOOL"),
    "LAMP": ("LAMP", "LIGHT_FIXTURE", "LIGHTING"),
}


# ── Download helpers ───────────────────────────────────────────────────

def download(url: str, dest: Path) -> Path:
    if dest.exists() and dest.stat().st_size > 0:
        print(f"  ✓ already have {dest.name}")
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    print(f"  ↓ {url}")
    with urllib.request.urlopen(url) as r, open(tmp, "wb") as f:
        total = int(r.headers.get("Content-Length", 0))
        done = 0
        while chunk := r.read(1 << 20):
            f.write(chunk)
            done += len(chunk)
            if total:
                print(f"\r    {done / 1e6:,.0f} / {total / 1e6:,.0f} MB", end="", flush=True)
    print()
    tmp.rename(dest)
    return dest


def ensure_data(data_dir: Path) -> tuple[list[Path], Path]:
    tar_path = download(LISTINGS_TAR, data_dir / "abo-listings.tar")
    meta_dir = data_dir / "listings" / "metadata"
    if not any(meta_dir.glob("*.json.gz")):
        print("  ⇢ extracting listings")
        with tarfile.open(tar_path) as t:
            members = [m for m in t.getmembers() if m.name.endswith(".json.gz")]
            # filter="data" blocks unsafe paths (Python 3.12+); older Pythons ignore it.
            kwargs = {"filter": "data"} if hasattr(tarfile, "data_filter") else {}
            t.extractall(data_dir, members=members, **kwargs)
    images_csv = download(IMAGES_CSV, data_dir / "images.csv.gz")
    files = sorted(meta_dir.glob("*.json.gz"))
    if not files:
        sys.exit("No listing files found after extraction — check the download.")
    return files, images_csv


# ── Parsing ABO's language-tagged fields ───────────────────────────────

def _values(field, english_only: bool = True) -> list[str]:
    """ABO stores most text as [{"language_tag": "en_US", "value": "..."}]."""
    if not field:
        return []
    if isinstance(field, str):
        return [field]
    out = []
    for item in field:
        if isinstance(item, dict):
            tag = item.get("language_tag", "")
            if english_only and tag and not tag.startswith("en"):
                continue
            v = item.get("value")
            if v:
                out.append(str(v).strip())
        elif item:
            out.append(str(item).strip())
    return out


def _first(field) -> str:
    vals = _values(field)
    return vals[0] if vals else ""


def product_type(rec: dict) -> str:
    vals = _values(rec.get("product_type"), english_only=False)
    return vals[0].upper() if vals else "UNKNOWN"


def family_of(ptype: str, families: list[str]) -> str | None:
    for fam in families:
        words = FAMILY_WORDS.get(fam, (fam,))
        if any(w in ptype for w in words):
            return fam
    return None


def iter_listings(files: list[Path]):
    for path in files:
        with gzip.open(path, "rt", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    yield json.loads(line)


def load_image_paths(images_csv: Path) -> dict[str, str]:
    paths = {}
    with gzip.open(images_csv, "rt", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            paths[row["image_id"]] = row["path"]
    return paths


def is_usable(rec: dict, image_paths: dict[str, str]) -> bool:
    """English name and a main image we can actually download."""
    return bool(_first(rec.get("item_name"))) and rec.get("main_image_id") in image_paths


def clean(rec: dict, family: str, image_paths: dict[str, str]) -> dict:
    other = [i for i in (rec.get("other_image_id") or []) if i in image_paths]
    dims = rec.get("item_dimensions") or {}
    return {
        "abo_id": rec.get("item_id"),
        "family": family,
        "product_type": product_type(rec),
        "title": _first(rec.get("item_name")),
        "brand": _first(rec.get("brand")),
        "bullets": _values(rec.get("bullet_point"))[:6],
        "color": _first(rec.get("color")),
        "material": _first(rec.get("material")),
        "style": _first(rec.get("style")),
        "keywords": _values(rec.get("item_keywords"))[:15],
        "dimensions": dims,
        "main_image": IMAGE_URL.format(size="original", path=image_paths[rec["main_image_id"]]),
        "main_image_small": IMAGE_URL.format(size="small", path=image_paths[rec["main_image_id"]]),
        "other_images": [IMAGE_URL.format(size="original", path=image_paths[i]) for i in other],
        "other_images_small": [IMAGE_URL.format(size="small", path=image_paths[i]) for i in other],
        "has_spin": bool(rec.get("spin_id")),
        "has_3d": bool(rec.get("3dmodel_id")),
    }


# ── Commands ───────────────────────────────────────────────────────────

def cmd_stats(args) -> None:
    data_dir = Path(args.data_dir)
    files, images_csv = ensure_data(data_dir)
    image_paths = load_image_paths(images_csv)
    families = [f.strip().upper() for f in args.types.split(",") if f.strip()]

    total, usable, multi = Counter(), Counter(), Counter()
    for rec in iter_listings(files):
        pt = product_type(rec)
        total[pt] += 1
        if is_usable(rec, image_paths):
            usable[pt] += 1
            if any(i in image_paths for i in rec.get("other_image_id") or []):
                multi[pt] += 1

    out = data_dir / "stats.csv"
    with open(out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["product_type", "family", "total", "usable", "usable_with_2plus_images"])
        for pt, n in total.most_common():
            w.writerow([pt, family_of(pt, families) or "", n, usable[pt], multi[pt]])

    print(f"\nAll listings: {sum(total.values()):,} across {len(total):,} product types")
    print(f"Full table: {out}\n")
    for fam in families:
        rows = [(pt, usable[pt], multi[pt]) for pt in total if family_of(pt, [fam])]
        rows.sort(key=lambda r: -r[1])
        print(f"{fam} family — usable {sum(r[1] for r in rows):,}, "
              f"with 2+ images {sum(r[2] for r in rows):,}")
        for pt, u, m in rows[:12]:
            print(f"   {pt:<32} usable {u:>6,}   2+ images {m:>6,}")
        print()
    print("Top 15 product types overall (usable):")
    for pt, n in usable.most_common(15):
        print(f"   {pt:<32} {n:>6,}")


def cmd_select(args) -> None:
    data_dir = Path(args.data_dir)
    files, images_csv = ensure_data(data_dir)
    image_paths = load_image_paths(images_csv)
    families = [f.strip().upper() for f in args.types.split(",") if f.strip()]
    rng = random.Random(args.seed)

    pools: dict[str, list[dict]] = defaultdict(list)
    seen: set[tuple[str, str]] = set()
    for rec in iter_listings(files):
        fam = family_of(product_type(rec), families)
        if not fam or not is_usable(rec, image_paths):
            continue
        item = clean(rec, fam, image_paths)
        key = (item["title"].lower(), item["brand"].lower())
        if key in seen:                      # same product listed in several marketplaces
            continue
        seen.add(key)
        pools[fam].append(item)

    # Products with extra photos first: they power the photo-search evals.
    for fam in pools:
        rng.shuffle(pools[fam])
        pools[fam].sort(key=lambda p: len(p["other_images"]) == 0)

    # Even split, then top up from whichever family has more.
    quota = {fam: args.total // len(families) for fam in families}
    quota[families[0]] += args.total - sum(quota.values())
    chosen = {fam: pools[fam][: quota[fam]] for fam in families}
    short = args.total - sum(len(v) for v in chosen.values())
    for fam in families:
        if short <= 0:
            break
        extra = pools[fam][len(chosen[fam]): len(chosen[fam]) + short]
        chosen[fam].extend(extra)
        short -= len(extra)

    out = data_dir / "selected.jsonl"
    with open(out, "w", encoding="utf-8") as f:
        for fam in families:
            for item in chosen[fam]:
                f.write(json.dumps(item, ensure_ascii=False) + "\n")

    lines = [f"Selected {sum(len(v) for v in chosen.values()):,} products (seed {args.seed})"]
    for fam in families:
        items = chosen[fam]
        multi = sum(1 for p in items if p["other_images"])
        lines.append(f"  {fam}: {len(items):,} of {len(pools[fam]):,} available "
                     f"— {multi:,} with 2+ images, "
                     f"{sum(p['has_spin'] for p in items):,} with 360° spins, "
                     f"{sum(p['has_3d'] for p in items):,} with 3D models")
        top = Counter(p["product_type"] for p in items).most_common(6)
        lines.append("     types: " + ", ".join(f"{t} {n}" for t, n in top))
    if short > 0:
        lines.append(f"  ⚠ only {args.total - short:,} usable products found — add more types")
    summary = "\n".join(lines)
    (data_dir / "selected_summary.txt").write_text(summary + "\n")
    print("\n" + summary + f"\n\nWritten: {out}")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--data-dir", default="data/abo")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("stats", help="download data and count products per type")
    s.add_argument("--types", default="CHAIR,LAMP")
    s.set_defaults(func=cmd_stats)

    sel = sub.add_parser("select", help="write the demo catalog to selected.jsonl")
    sel.add_argument("--types", default="CHAIR,LAMP")
    sel.add_argument("--total", type=int, default=3000)
    sel.add_argument("--seed", type=int, default=42)
    sel.set_defaults(func=cmd_select)

    args = p.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
