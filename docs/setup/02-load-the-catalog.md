# Setup guide 2 — Load the catalog

**Goal:** the 3,000 selected ABO products are in the Shopify store and searchable in the app.

Run everything in Cloud Shell, inside the repo. Every command can be stopped and run again: it
carries on where it left off. Cloud Shell disconnects after about 40 minutes without typing.

## 1. Look before loading

```bash
uv sync
python3 pipelines/abo_select.py select --total 3000
uv run python -m pipelines.load_store --preview
```

Nothing is changed in the store. The preview prints how many products got each type, color and
material, and examples to compare with their titles.

## 2. A small first load

```bash
uv run python -m pipelines.load_store --limit 20
```

Open **Products** in the Shopify admin. After a minute or two the photos should be there. Then:

```bash
uv run python -m pipelines.ingest
```

The first run downloads the photo model (370 MB). The last line should say
`20 products checked, 20 embedded, 0 without a photo`.

## 3. The rest

```bash
uv run python -m pipelines.load_store
```

Shopify fetches the photos in the background. Wait about 10 minutes after it finishes, then:

```bash
uv run python -m pipelines.ingest
```

- Products `without a photo`: Shopify was still fetching them. Run it again later.
- Stopped by `429 RESOURCE_EXHAUSTED`: Gemini's free daily limit is used up. Run it again the next
  day.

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
