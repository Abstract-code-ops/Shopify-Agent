# Plan — Shop by photo (v2 pipeline)

Status: **draft for review** · Owner: Ali · Data: Amazon Berkeley Objects (ABO)

A shopper uploads or snaps a photo and gets the closest products in the store,
next to the existing text chat. The rebuild also moves the project to `uv`,
one config file, a clean Docker setup and an evals suite that produces numbers
worth publishing.

**Rule for every choice below:** use a maintained free tool before writing our own.

---

## 1. Goals and non-goals

| Goals | Non-goals (for now) |
|---|---|
| Photo → similar products, top 8, under 1 s on CPU | GPU servers, model fine-tuning |
| "Find similar" on any product card | Virtual try-on, AR |
| Text + photo together ("this, but in blue") | Payments or checkout changes |
| Repeatable evals with a published score table | A polished design system (UI stays "decent") |
| `uv` + Docker + CI so a new developer is running in 10 minutes | Multi-tenant SaaS |

---

## 2. Tools to add (all free / open source)

### Backend and data

| Need | Tool | Why this one |
|---|---|---|
| Package and Python management | **uv** (`pyproject.toml` + `uv.lock`) | One tool replaces pip, venv and pip-tools; lockfile gives identical installs in CI, Docker and laptops |
| Config and secrets | **pydantic-settings** (already a dependency) | One `Settings` class replaces the three hand-written `.env` parsers in the code today |
| Image embeddings | **FastEmbed** (Qdrant) with `google/siglip2-base-patch16-224` | ONNX on CPU — no PyTorch, model loaded once; CLIP ViT-B/32 kept as the eval baseline |
| Stronger image model (eval candidate) | **Marqo-Ecommerce-B** (Apache 2.0, OpenCLIP) and `google/siglip2-base-patch16-224` (in FastEmbed) | Compared in the evals; we switch only if the gain is worth the extra weight |
| Vector search | **Qdrant** (already used) — named vectors `text` + `image` on the same point, Query API with prefetch + RRF fusion | Hybrid text+image ranking and "recommend from this product" are built in; no custom ranking code |
| Image handling | **Pillow** | Validate, strip EXIF, resize server-side as a safety net |
| Data prep (offline only) | **Polars** | Fast reading of ABO's gzipped JSON listings; kept out of the server image |
| CLI for pipelines | **Typer** | `uv run shop ingest`, `uv run shop evals` with `--help` for free |
| HTTP + retries | **httpx** (already used) + **tenacity** | Shopify rate limits and flaky downloads handled by a decorator |
| Rate limiting | **slowapi** | Per-IP limits on `/search/image` and `/chat` in a few lines |
| Evals | **pydantic-evals** | Same team as Pydantic AI; datasets, evaluators, LLM judge and reports in code |
| Tracing | **Pydantic Logfire** (free Personal plan) | Replaces `backend/tracing.py` and the JSONL trace file; Pydantic AI and FastAPI instrument with one call each |
| Lint and format | **Ruff** | One fast tool for lint + format |
| Tests | **pytest** (already used) | — |
| Git hooks | **pre-commit** | Ruff and secret scanning before each commit |
| Secret scanning | **gitleaks** (pre-commit hook) | Stops keys reaching GitHub |

### Frontend

| Need | Tool | Why |
|---|---|---|
| Photo input | Native `<input type="file" accept="image/*" capture="environment">` | Opens the camera on phones; no library |
| Resize before upload | Native `createImageBitmap` + `canvas.toBlob` (~20 lines) | Sends ~512 px JPEG (≈50–80 KB) instead of 3–8 MB photos |
| Drag and drop | Native drag events on the composer | No library needed |

### Platform

| Need | Tool |
|---|---|
| Containers | Docker + Compose (`compose.yaml`) |
| CI | GitHub Actions with `astral-sh/setup-uv` |
| Dev environment | Existing `.devcontainer` (switch post-create to `uv sync`) |
| Image hosting | **Shopify CDN** — products are created with ABO image URLs and Shopify downloads and serves them |

---

## 3. Data pipeline — ABO → Shopify → Qdrant

```
ABO listings (json.gz) ─┐
ABO images (small set) ─┼─► 1. select subset ─► 2. normalise ─► 3. Shopify CSV / productSet
                        │       (Polars)           (taxonomy)        Shopify fetches images → CDN
                        │
                        └─► 4. embed images (FastEmbed, batch, offline)
                            5. embed text (Gemini, batch)          ─► 6. upsert to Qdrant
                                                                       named vectors: text, image
```

1. **Select:** 3,000 products — necklaces, bracelets, anklets and shoes — with an English title and a main image, duplicates removed (same brand + title, or any shared photo). Size is a setting (`ABO_SUBSET_SIZE`).
2. **Normalise:** map ABO `product_type` and attributes (colour, material, style) to **Shopify's Standard Product Taxonomy** so options and filters use one vocabulary. Fixes the inconsistent-data problem at the source.
3. **Load into Shopify:** generate a Shopify product CSV with `Image Src` pointing at the ABO S3 URL (admin import), or `productSet` via the Admin API for automation. Shopify downloads each image and serves it from its CDN — we never host product images.
4. **Prices:** ABO has no prices. Generate them from category price bands and mark every product with a `synthetic-price` tag and a note in the UI footer.
5. **Embed offline:** image and text vectors are computed once by the CLI, checkpointed (existing `checkpoint.py`), and upserted. The API server never embeds catalog images.
6. **Webhooks** (already fixed) keep text and prices in sync; an image change re-embeds only that product.

**Licence:** ABO is CC BY-NC 4.0 — portfolio and demo use only. Attribution goes in the README and the UI footer.

---

## 4. Request flows and load reduction

| User action | Server work | LLM call? | Notes |
|---|---|---|---|
| **Upload photo** | Resize check → 1 CLIP embedding (CPU, ~tens of ms) → 1 Qdrant query | **No** | Results render as product cards straight away |
| **"Find similar"** on a card | 1 Qdrant query by point ID | **No** | **Zero inference** — reuses the stored vector |
| **Photo + text** ("this, but in blue") | 1 CLIP embedding + 1 Qdrant query with filter, then the agent | Yes, once | Agent receives the top results as context instead of searching again |
| Same photo again | Cache hit on SHA-256 of the resized image | No | In-process LRU; Redis only if we run more than one worker |

**What keeps the server light**

- Photo is resized **in the browser** to ~512 px before upload; server rejects anything over `MAX_UPLOAD_MB`.
- Photos are processed **in memory and discarded** — no storage, no privacy burden.
- Photo search **skips the LLM** unless the shopper adds words. The LLM is the most expensive part of every request.
- Catalog embeddings are **precomputed offline**; the server holds one small ONNX model.
- Product images come from **Shopify's CDN**, not our server.
- **Rate limits** per IP on photo search and chat (`slowapi`).
- Results return **IDs + small payload**; live price/stock lookup stays batched and cached (existing bridge cache).

**What keeps the developer load light**

- `uv sync` → `docker compose up` → working app; one `.env.example` documents every setting.
- One `Settings` class; no `os.getenv` scattered through modules.
- Each pipeline step is a CLI command, rerunnable and checkpointed.
- CI runs lint, tests and a small eval on every PR; nobody runs them by hand.

---

## 5. Project layout (target)

```
shopify-agent/
├── pyproject.toml          # deps + dependency groups: dev, ingest, evals
├── uv.lock
├── .python-version         # 3.12
├── .env.example            # every setting, documented
├── compose.yaml            # qdrant, api, web
├── Makefile                # make dev | test | evals | ingest | lint
├── backend/
│   └── app/
│       ├── main.py         # FastAPI app, routers, rate limits
│       ├── config.py       # the only Settings class
│       ├── api/            # chat.py, search.py (photo + similar), webhooks.py, history.py, health.py
│       ├── agent/          # agent.py, tools.py, prompts.py, sessions.py
│       ├── search/         # embeddings.py (text + image), qdrant.py, ranking.py
│       └── shopify/        # client.py (GraphQL), live_data.py
├── pipelines/              # abo_select.py, normalise.py, to_shopify.py, ingest.py (Typer CLI)
├── evals/
│   ├── datasets/           # YAML/JSON cases checked into git
│   ├── image_search.py     # photo → product evals
│   ├── text_search.py      # WANDS-style relevance evals
│   └── agent.py            # grounding, tool use, multi-turn
├── tests/
├── frontend/               # Next.js (unchanged stack)
└── docs/
```

Also in Phase 0: move `CHAT_MODEL` (hard-coded in `agents.py` today) into settings, upgrade `SHOPIFY_API_VERSION` from `2024-10` to a currently supported version, and stop tracking `frontend/.env.local`.

Remove from the repo root: `problems.md`, `Instructions.md`, `Progress-tracker.md`, `report-introspection.md`, `requirements.txt` (replaced by `pyproject.toml`), `backend/introspect.*`, `backend/tracing.py` (replaced by OpenTelemetry).

---

## 6. Packaging with uv

```toml
[project]
name = "shopify-agent"
requires-python = ">=3.12"
dependencies = [            # what the API server needs — nothing else
  "fastapi", "uvicorn[standard]", "pydantic-settings", "pydantic-ai-slim[google]",
  "qdrant-client", "fastembed", "pillow", "httpx", "tenacity", "slowapi",
  "logfire[fastapi]",
]

[dependency-groups]
dev    = ["ruff", "pytest", "pytest-asyncio", "pre-commit"]
ingest = ["polars", "typer", "tqdm"]
evals  = ["pydantic-evals", "typer"]
```

Exact versions are pinned by `uv.lock`, not in this file. The server image installs only the default group, so data and eval libraries never ship to production.

---

## 7. Docker

- **One Cloud Run image (linux/amd64):** stage 1 builds the Next.js UI as static files; stage 2 copies `uv` from `ghcr.io/astral-sh/uv` and runs `uv sync --locked --no-dev`; runtime is `python:3.12-slim` with the `.venv`, `backend/` and the static UI, which FastAPI serves. One service, one URL, one cold start. Listens on `$PORT`; non-root user.
- **Model weights:** downloaded at build time into the image so a cold start never downloads them; Artifact Registry keeps only the latest two images (a few cents a month above the free 0.5 GB).
- **Deploy:** `gcloud run deploy --source .` from Cloud Shell (Cloud Build free minutes), settings `--cpu 2 --memory 4Gi --min-instances 0 --max-instances 2 --concurrency 8`; secrets from Secret Manager. Max 2 instances caps the bill.
- **Local dev:** `compose.yaml` still runs Qdrant + API + UI on a laptop.
- **Secrets:** from `.env` at runtime only; `.dockerignore` excludes `.env*`.

---

## 8. Evals for photo search

| Eval | Gold data | Metric | Target to publish |
|---|---|---|---|
| **Other-angle match** | ABO products with 2+ images: query = a non-main image, answer = that product | Recall@1, Recall@5, MRR | e.g. "Recall@5 0.9 on 1,000 held-out photos" |
| **360° spin frames** (hard, optional) | ABO spin images taken from unusual angles — spins are mostly furniture, so likely skipped for jewelry and shoes | Recall@5 | Shows robustness |
| **Phone-photo realism** | 50 photos you take of real furniture at home / in shops, labelled by hand | Recall@5 against nearest-category products | The honest "real world" number |
| **Text → photo** | Product titles as queries against image vectors | Recall@5 | Proves cross-modal search |
| **Model comparison** | Same evals for CLIP-B/32, SigLIP2-base, Marqo-Ecommerce-B | Recall@5 vs latency vs image size | The chart for LinkedIn |
| **Latency and cost** | All of the above | p50 / p95 ms, LLM calls per search | "0 LLM calls for photo search" |

Text-search, grounding and multi-turn evals from the earlier plan run in the same `evals/` suite. CI runs a 100-case smoke set on each PR; the full set runs nightly or by hand.

---

## 9. UX (decent, not deep)

- Camera / upload button inside the chat composer; drag a photo onto the page also works.
- After upload: a small thumbnail in the user bubble, results on the existing product shelf.
- Each product card gets **"Find similar"**.
- Optional text with the photo; if present the agent answers, otherwise results only.
- Inspector shows: model used, embedding ms, Qdrant ms, cache hit, LLM called yes/no.
- Footer: "Product data and images: Amazon Berkeley Objects (CC BY-NC 4.0). Prices are synthetic."

---

## 10. Build order

| Phase | Deliverable | Done when |
|---|---|---|
| 0. Foundation | `pyproject.toml` + `uv.lock`, single `Settings`, Shopify token refresh (client credentials), Ruff, pre-commit, Cloud Run Dockerfile (UI served by FastAPI), `scripts/deploy.sh` (Secret Manager + `gcloud run deploy`), Qdrant keep-alive (Cloud Scheduler), local `compose.yaml`, repo clean-up. CI on GitHub Actions only once the quota resets. | `docker compose up` works from a clean clone; CI green |
| 1. Data | `pipelines/` CLI: select → normalise → Shopify CSV → ingest (text + image vectors) | 3–5k ABO products live in the dev store and Qdrant |
| 2. Photo search API | `POST /search/image`, `GET /search/similar/{id}`, cache, rate limits | p95 < 1 s on a 2-CPU box |
| 3. UI | Upload/camera, thumbnails, "Find similar", Inspector timings | Works on phone and desktop |
| 4. Evals | `evals/` suite + CI smoke run + results table in README | Model comparison chart produced |
| 5. Tracing | Logfire; remove `tracing.py` | One trace per request across agent, Qdrant, Shopify |

Each phase is one pull request.

---

## 11. Decisions (21 Dec 2026)

| Topic | Decision |
|---|---|
| Catalog | **3,000 jewelry and shoes**: ABO type `FINENECKLACEBRACELETANKLET` (all ~916) + `SHOES` (the rest); duplicates removed by brand + title or main photo; photos shared by 2+ listings left out), selected by `scripts/abo_select.py` — see `docs/setup/01-accounts-and-data.md`. |
| Image model | **SigLIP 2 base** (`google/siglip2-base-patch16-224`, FastEmbed, 768-dim) as default; **CLIP ViT-B/32** kept as the eval baseline. Words-to-photo search uses the matching text encoder only if FastEmbed ships it; otherwise words use the existing Gemini text vectors. |
| Tracing | **Logfire** (free Personal plan) — Pydantic AI instruments itself; no self-hosted Phoenix container. |
| Text embeddings | Gemini free tier, batched (existing `embed_batch` + token bucket). Estimate for 3,000 products: ~20–30 min, bound by tokens per minute. |
| Shopify auth | New **dev store** `abo-home-demo` and a **Dev Dashboard app** (admin-created custom apps can no longer be made since 1 Jan 2026). The backend exchanges client ID + secret for a 24-hour token and refreshes it (Phase 0). |
| Hosting | **Google Cloud Run** (API + photo model + static chat UI in one container, scale to zero, `europe-west1`), **Qdrant Cloud** free cluster, **Cloud Build** for images (no GitHub Actions — those minutes are used up), **Cloud Shell** for one-off data steps, **Secret Manager** for keys, $1 budget alert. Oracle dropped: free Arm capacity unavailable. |
