# Setup guide 2 — Load the catalog

**Goal:** the 3,000 selected ABO products are in the Shopify store and searchable in the app.

Run everything in Cloud Shell, inside the repo. Every command can be stopped and run again: it
carries on where it left off. Cloud Shell disconnects after about 40 minutes without typing.

## 1. Write the product texts

Gemini writes each title, description and set of labels from the photo and the seller's text.

```bash
uv sync
python3 pipelines/abo_select.py select --total 3000
uv run python -m pipelines.describe --limit 30      # a mix of jewelry and shoes
uv run python -m pipelines.load_store --preview     # read them; nothing is changed in the store
uv run python -m pipelines.describe                 # the rest
```

Answers are saved as they arrive. If it stops at Gemini's daily limit, run it again the next day.
It also stops by itself at $4 for all texts together (`BUDGET` in `pipelines/describe.py`). As a
second guard, set a monthly spend cap for the project in Google AI Studio, on the Spend page.

## 2. A small first load

```bash
uv run python -m pipelines.load_store --limit 20
```

Check them under **Products** in the Shopify admin. Then:

```bash
uv run python -m pipelines.ingest
```

The first run downloads the photo model (370 MB). Shopify fetches the photos in the background, so
the ingest looks again every 30 seconds for the ones that aren't there yet. At the end it should say
`20 products checked, 20 embedded, 0 without a photo`, then how long each step took.

## 3. The rest

```bash
uv run python -m pipelines.load_store
uv run python -m pipelines.ingest
```

- Products `without a photo`: none arrived for five minutes, so the ingest stopped waiting. They can
  be found by words; run it again later for the photos.
- Stopped by `429 RESOURCE_EXHAUSTED`: Gemini's limit is reached. Run it again in a minute, or the
  next day if it is the daily one.

## 4. Release and switch on updates

```bash
./scripts/deploy.sh
uv run python -m pipelines.register_webhooks https://YOUR-APP.run.app
```

Use the address deploy.sh prints. Register the webhooks only now: during the load they would have
sent thousands of updates.

## 5. Put the products on the storefront

In the Shopify admin: **Products**, tick the box at the top, **Select all**, then
**⋯ → Include in sales channels → Online Store**. Until then the links on the product cards lead to
a "not found" page.

## 6. Find the lookalikes

```bash
uv run python -m pipelines.lookalikes
cloudshell download data/abo/lookalikes.html
```

Open the page and scroll down to the score where the pairs stop being the same design. That score
goes into the evals.

## 7. Add the clothes

Two open catalogs: Livostyle's women's clothes (MIT licence) and Shopify's theme demo data, with
women's and men's designer clothes. Swimwear, underwear and anything whose photos don't load are
left out, each listed with the reason in `data/clothes/skipped.csv`.

To see what will be loaded, changing nothing:

```bash
uv run python -m pipelines.clothes --preview
```

The load takes about 25 minutes. It runs on GitHub's servers and emails you when it ends.

**Once: let GitHub send email from your Gmail.**

1. Turn on 2-Step Verification for the Google account, if it isn't on.
2. Open myaccount.google.com/apppasswords, name it `Shopify-Agent` and copy the 16-letter password
   without its spaces.
3. On GitHub: the repository → **Settings → Secrets and variables → Actions → New repository
   secret**. Add `GMAIL_ADDRESS` (your Gmail address) and `GMAIL_APP_PASSWORD` (the 16 letters).

**Each time:** **Actions → Load clothes → Run workflow**. Type `20` under "Load only this many"
for a first try and check those on the shop page; then run it again with the box empty. The email
begins with how many were created, failed and skipped, with the full log and the skipped list attached.

The live app is not told about these products while they load: its webhooks leave out handles that
start with `livo` or `demo`. If you edit one of them in Shopify later, its price and stock are
right at once, and a new title, description or photo is searchable after the next
`pipelines.ingest`.

**Types:** the two catalogs have 259 names for about 40 types, such as Dress, Dresses and Midi
Dress. New loads get one name for each. For clothes loaded before that, run the same workflow once
with **merge the types**. To see what would change first:

```bash
uv run python -m pipelines.merge_types --preview
```

**Before the app is shared:** the demo data's images are for private use only. Run the same
workflow with **remove the demo products**, or on your computer:

```bash
uv run python -m pipelines.remove_demo
```

It removes every product whose handle starts with `demo-` from the store and the search, and
nothing else. The live app reads the same store and search, so until then anyone with its address
sees them.
