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
| Image embeddings | **FastEmbed** (Qdrant) with **Marqo Fashion SigLIP** (Apache 2.0, 768-dim) | ONNX on CPU — no PyTorch, model loaded once |
| Compared with | `google/siglip2-base-patch16-224` (used until 29 Dec 2026) and CLIP ViT-B/32 | Right product first on 713 unseen product photos: 75%, 67% and 34% |
| Vector search | **Qdrant** (already used) — named vectors `text` + `image` on the same point, Query API with prefetch + RRF fusion | Hybrid text+image ranking and "recommend from this product" are built in; no custom ranking code |
| Image handling | **Pillow** | Validate, strip EXIF, resize server-side as a safety net |
| Data prep (offline only) | **Polars** | Fast reading of ABO's gzipped JSON listings; kept out of the server image |
| CLI for pipelines | **Typer** | `uv run shop ingest`, `uv run shop evals` with `--help` for free |
| HTTP + retries | **httpx** (already used) + **tenacity** | Shopify rate limits and flaky downloads handled by a decorator |
| Rate limiting | **slowapi** | Per-IP limits on the chat in a few lines |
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

1. **Select:** 3,000 jewelry and shoe products with a title and a main photo. Listings of the same product are combined, and shoe sizes become variants. Done: `pipelines/abo_select.py`.
2. **Describe:** Gemini writes the title, description and labels (type, color, material, who it is for) from the main photo and ABO's text, in fixed vocabularies. Material and stones come only from the text. Gemini 3.1 Flash-Lite with one photo tied with 3.8 Flash in two blind votes, at about a third of the price. Eval questions must not be written from these texts.
3. **Load into Shopify:** `pipelines/load_store.py` creates products with `productSet`, passing ABO's image links. Shopify downloads the images and serves them from its CDN — we never host product images.
4. **Prices and stock:** ABO has neither. Both are generated, the same way every time, and the chat page says so.
5. **Embed:** `pipelines/ingest.py` stores a text vector (Gemini) and a photo vector (Fashion SigLIP, main photo only) per product. The other photos stay out of the index so the evals can use them as unseen queries.
6. **Webhooks** (`pipelines/register_webhooks.py`) keep it in sync; a changed text or photo re-embeds only that product.

**Licence:** ABO is CC BY-NC 4.0 — portfolio and demo use only. Attribution goes in the README and the UI footer.

---

## 4. Request flows and load reduction

| User action | Server work | LLM call? | Notes |
|---|---|---|---|
| **Upload photo** | 1 Fashion SigLIP embedding (CPU) → the agent calls `search_by_photo` → 1 Qdrant query | Yes | Changed 29 Dec 2026: the agent explains what each product shares with the photo. The cards appear before the text |
| **Unclear photo** (cut off, blurred, only a sole) | The agent sees it before searching, says what is wrong and how to take it again | Yes | No search. `search_by_photo` makes the agent say what the photo shows, and returns no products unless it is one whole item |
| **"Find similar"** on a card | The agent calls `search_similar` → 1 Qdrant query with the stored photo vector | Yes | No embedding. The agent explains the results compared with that product |
| **Photo + text** ("this, but in blue") | The same, with a filter; later messages reuse the photo's vector | Yes | |

**What keeps the server light**

- Photo is resized **in the browser** to 768 px before upload; the server refuses anything over 5 MB.
- Photos are processed **in memory and discarded** — no storage, no privacy burden.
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

## 5. Project layout

```
backend/                 # the app: ten short files, no sub-folders
├── main.py              # FastAPI app, /health, serves the chat page
├── config.py            # every setting
├── chat.py              # POST /api/chat, live events, sessions
├── agent.py             # the agent and its search tool
├── search.py            # filters, vector search, live price merge
├── catalog.py           # Shopify product → one Qdrant point
├── vectors.py           # Gemini embeddings and the Qdrant collection
├── photos.py            # photo embeddings (Fashion SigLIP)
├── shopify.py           # access token, GraphQL, live prices
└── webhooks.py          # POST /webhooks/shopify
pipelines/               # abo_select, describe, load_store, ingest, lookalikes, register_webhooks
evals/                   # run (score table), judge (page to judge by hand), gemini (judges the rest), data
frontend/                # Next.js, built to static files
scripts/                 # dev.sh, deploy.sh, real_photos.sh
tests/
```

Each phase adds the libraries it needs to `pyproject.toml` (for example
`fastembed` and `pillow` in Phase 2); nothing is installed ahead of time.

---

## 6. Docker

- **One Cloud Run image:** stage 1 builds the chat page to static files, stage 2 installs from `uv.lock` and runs FastAPI, which serves both.
- **Model weights:** downloaded at build time so a cold start never downloads them.
- **Deploy:** `scripts/deploy.sh` from Cloud Shell. One instance at most, 2 CPUs and 2 GB for the photo model.
- **Secrets:** Secret Manager in production, `.env` locally.

---

## 8. Evals for photo search

| Eval | Gold data | Metric | Target to publish |
|---|---|---|---|
| **Other-angle match** | ABO products with 2+ images: query = a non-main image, answer = that product | Recall@1, Recall@5, MRR | e.g. "Recall@5 0.9 on 1,000 held-out photos" |
| **360° spin frames** (hard, optional) | ABO spin images taken from unusual angles — spins are mostly furniture, so likely skipped for jewelry and shoes | Recall@5 | Shows robustness |
| **Real photos** | 1,000 Flickr photos from Open Images (CC BY 2.0), kept in a private bucket. Gemini judges the mixed top 5 of every model, after its verdicts on 50 photos are compared with ours | A good match first, a good match in the top 5; agreement with us (kappa) | The honest "real world" number |
| **Your own photos** | Your phone photos, above all bracelets and anklets, judged by hand (`evals/judge.py`) | The same | A second real-world number |
| **Text → photo** | Product titles as queries against image vectors | Recall@5 | Proves cross-modal search |
| **Model comparison** | Same evals for CLIP-B/32, SigLIP2-base, Marqo Fashion SigLIP | Recall@5 vs latency vs image size | The chart for LinkedIn |
| **Latency and cost** | All of the above | p50 / p95 ms, LLM calls per search | Time until the cards appear |

The agent has its own evals (`evals/agent.py`): 35 chats through the real chat endpoint, for text search, photos, follow-ups and honesty. Ten of them run on GitHub when a pull request is opened.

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
| 0. Foundation | uv, one settings file, Shopify token refresh, live event streaming, one container, `scripts/deploy.sh`, Qdrant keep-alive, Logfire, clean-up | `scripts/deploy.sh` prints a working address |
| 1. Data | Load the 3,000 ABO products into Shopify, register the webhooks, ingest text + image vectors, check for near-identical photos | 3,000 products live in the dev store and Qdrant |
| 2. Photo search | A `search_by_photo` tool for the agent, photo upload in the chat, explained matches | A phone photo gets sensible, explained matches |
| 3. UI | "Find similar" on the product cards, Inspector timings | Works on phone and desktop |
| 4. Evals | `evals/` suite + CI smoke run + results table in README | Model comparison chart produced |
| 5. CI | Lint, tests and a small eval on every pull request, once the GitHub Actions quota resets | Checks run on pull requests |

Each phase is one pull request.

---

## 11. Decisions (21 Dec 2026)

| Topic | Decision |
|---|---|
| Catalog | **3,000 jewelry and shoes**: ABO type `FINENECKLACEBRACELETANKLET` (all ~916) + `SHOES` (the rest); descriptions written by Gemini; listings of one product are combined, with shoe sizes as variants; photos shared by several products left out), selected by `pipelines/abo_select.py` — see `docs/setup/01-accounts-and-data.md`. |
| Image model | **Marqo Fashion SigLIP** (FastEmbed, 768-dim) since 29 Dec 2026. It beat SigLIP 2 base on product photos, tied with it on real photos, and is as fast. |
| Tracing | **Logfire** (free Personal plan) — Pydantic AI instruments itself; no self-hosted Phoenix container. |
| Text embeddings | Gemini free tier, batched (existing `embed_batch` + token bucket). Estimate for 3,000 products: ~20–30 min, bound by tokens per minute. |
| Shopify auth | New **dev store** `abo-home-demo` and a **Dev Dashboard app** (admin-created custom apps can no longer be made since 1 Jan 2026). The backend exchanges client ID + secret for a 24-hour token and refreshes it (Phase 0). |
| Hosting | **Google Cloud Run** (API + photo model + static chat UI in one container, scale to zero, `europe-west1`), **Qdrant Cloud** free cluster, **Cloud Build** for images (no GitHub Actions — those minutes are used up), **Cloud Shell** for one-off data steps, **Secret Manager** for keys, $1 budget alert. Oracle dropped: free Arm capacity unavailable. |
