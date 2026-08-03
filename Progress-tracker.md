# 📊 Progress Tracker — Shopify-Agent

> **Last updated:** 2026-08-02  
> **Repository:** `/workspaces/Shopify-Agent`

---

## Current Phase

**Phase 7 — Production Bringup & Bugfixing**

**Current Goal:** Get the full stack (Qdrant + Backend + Frontend) running and talking to each other in Codespaces, fix pydantic_ai API migration issues, re-ingest store data.

---

## Completed ✅

### Phase 1 — Schema Introspection ✅
- [x] Introspect Shopify Admin GraphQL schema for Product/ProductVariant/InventoryItem/InventoryLevel
- [x] Produced `report-introspection.md` with field classification (static/volatile/identifier)
- [x] Queried metafield definitions for Product and ProductVariant
- [x] **Files:** `backend/introspect.py`, `backend/introspect.mjs`, `report-introspection.md`

### Phase 2 — Ingestion Pipeline ✅
- [x] Bulk export via Shopify Bulk Operations API (`bulk_export.py`)
- [x] Transform records into embedding_text + metadata pairs (`transform.py`)
- [x] Generate embeddings via Gemini (`embed.py`)
- [x] Create/manage Qdrant collection with payload indexes (`qdrant_store.py`)
- [x] Orchestrator script (`run_ingestion.py`)
- [x] Incremental sync via webhooks (`webhook_handler.py`)
- [x] Qdrant storage populated with product data
- [x] Direct GraphQL export fallback (`direct_export.py`) — faster for small stores, bypasses async Bulk Operations API

### Phase 3 — Retrieval Bridge ✅
- [x] `resolve_live_data()` function: embed query → search Qdrant → batch live fetch via `nodes(ids: [...])`
- [x] In-memory LRU cache with configurable TTL (default 15s)
- [x] Fail-open fallback to Qdrant snapshot with stale flag
- [x] Storefront API support (optional, with separate token)
- [x] **File:** `retrieval_bridge.py`

### Phase 4 — Chat Backend Tool Integration ✅
- [x] `backend/tools/search_products.py` — tool function that embeds query, searches Qdrant, calls `resolve_live_data()`
- [x] Agent-driven filter extraction — the LLM extracts structured `filters` (vendor, product_type, opt_* options, status, category, tags, sku) from the user's query; available fields/values are injected into the agent's system prompt from the live Qdrant vocabulary (see Session Notes 2026-08-02)
- [x] `backend/utils/agents.py` — pydantic_ai agent with `search_products` registered as callable tool
- [x] `backend/utils/chatStreamer.py` — SSE streaming with tool-call events:
  - `text` events for streamed tokens
  - `tool_call` events when agent invokes tool
  - `tool_return` events with results
  - `products` events with structured data for frontend card rendering
  - `done` event to signal completion
- [x] `backend/routers/chat.py` — `GET /chat/stream_chat` (backward-compatible) + `POST /chat/api/chat` (structured contract)
- [x] `backend/main.py` — CORS reads from `CORS_ORIGINS` env var (comma-separated), includes webhook router
- [x] `backend/core/config.py` — comprehensive settings with pydantic-settings

### Phase 5 — Frontend Product Cards ✅
- [x] Updated `frontend/src/components/chat.tsx`:
  - Uses `fetch` + `ReadableStream` instead of `EventSource` for POST-based streaming
  - Handles new SSE event types (`text`, `tool_call`, `tool_return`, `products`, `done`)
  - Renders product cards inline when `products` events arrive
  - Reads `NEXT_PUBLIC_CHAT_API_URL` env var (falls back to relative URL for proxy)
  - Shows loading states, typing animation, error messages
  - Empty state with example prompts
- [x] `frontend/src/components/ProductCard.tsx`:
  - Image with lazy loading and fallback placeholder
  - Availability badge (In Stock / Out of Stock / Low Stock)
  - Similarity score badge
  - Price with sale/discount display
  - Vendor, product type, tags
  - Stale data warning when live fetch failed
  - Storefront link (opens in new tab)
  - Responsive grid layout
- [x] `frontend/.env.local` with `NEXT_PUBLIC_CHAT_API_URL` (set empty to use proxy)

### Phase 6 — Shopify Theme Embed ✅
- [x] `frontend/embed/shopify-agent.liquid` — Liquid snippet for Shopify themes
  - Floating chat button with toggle animation
  - Iframe loading the frontend widget
  - Mobile-responsive (full-screen on small devices)
  - Configurable position, primary color, widget title
  - Message listener for `close-chat` command
  - Z-index management for overlay

### Phase 7 — Production Bringup & Bugfixing ✅
- [x] Fixed `.env` comment syntax (`//` → `#`) to stop python-dotenv warnings
- [x] Updated `agents.py` — provider name `google-gla` → `google` (pydantic_ai 2.14.1 API change)
- [x] Switched model from `gemini-2.0-flash` → `gemini-3.1-flash-lite`
- [x] Rewrote `chatStreamer.py` for pydantic_ai 2.14.1 (removed `.stream()`, uses `stream_text(delta=True)` + `all_messages()`)
- [x] Fixed null-handling bugs causing `'NoneType' object is not subscriptable`:
  - `search_products.py:118` — `r.get("description", "")[:300]` when key exists with `None` value
  - `retrieval_bridge.py` — `prod.get("seo", {}).get("title")` when `seo` is GraphQL null
  - `qdrant_store.py` — `hits.points or []` guard against None
- [x] `embed.py` — increased retries (5→10) and max backoff (120s→300s) for Gemini rate limits
- [x] `main.py` — auto-detect Codespaces frontend URL for CORS origins via `CODESPACE_NAME`
- [x] `next.config.ts` — added rewrite proxy for `/chat/*` and `/health/*` to backend (avoids CORS issues)
- [x] `chat.tsx` — changed default `API_BASE` from `http://127.0.0.1:8000` to `''` (relative, proxied)
- [x] `QUICKSTART.md` — fixed Qdrant health check endpoint (`/` or `/healthz`, not `/health`)
- [x] `direct_export.py` — created direct GraphQL export for small stores (bypasses slow Bulk Operations API)

### Cross-cutting ✅
- [x] `DEPLOY.md` — comprehensive deployment guide covering:
  - Architecture diagram
  - Local development setup
  - Docker deployment
  - Frontend deployment (Vercel)
  - Shopify theme embed instructions
  - Webhook setup guide
  - API endpoint reference
  - SSE event type reference
  - Complete env vars reference
- [x] `requirements.txt` — Python dependencies
- [x] `Progress-tracker.md` — this file

---

## In Progress

- **Testing:** Search relevance + response style fixes shipped (2026-08-02) — verified live end-to-end. Further testing of edge cases ongoing.
- **Data re-ingestion:** ✅ Complete — `shopify_products` collection fully re-populated (3,979 points, status green). Gemini free-tier rate-limit workaround (12 RPM × batch 10, checkpoint/resume) is in place for future re-syncs.
- **Rate-limit discovery:** The real bottleneck is **TPM (tokens per minute)** and **RPD (requests per day)**, not RPM:
  - Free tier: RPM=100, TPM=30K, RPD=1K
  - Each store text is ~200 tokens (750 chars avg), so batch_size=100 hits TPM immediately
  - Batch_size=10 × 12 RPM = 24K tokens/min (safe under 30K TPM)
  - 3,979 points ÷ 10 = 398 batches × 1 RPD each = 398 RPD (tight but fits in 1K daily)
  - Previous test runs burned through remaining RPD quota

---

## Next Up

- **Production hardening:**
  - Add rate limiting to `/chat/api/chat`
  - Add authentication to backend endpoints
  - Add proper error tracking/logging
  - Add health check with component status (Qdrant, Shopify API, Gemini)
- **Potential enhancements:**
  - Cart integration (using Storefront API `cartCreate` / `cartLinesAdd`)
  - Multi-language support
  - Analytics tracking for search queries
  - A/B testing for embedding models
  - Hybrid search (vector + keyword)

---

## Open Questions

1. **Storefront API readiness:** Does the test store have a Storefront access token configured? The bridge falls back to Admin API if not.
2. **Webhook URL:** What URL will receive Shopify webhooks in production? (Needed before enabling incremental sync.)
3. **CORS domains:** What domains should be in `CORS_ORIGINS` for production? (Frontend URL + store domain.)
4. **Authentication:** Should the chat API require API keys for production use?

---

## Architecture Decisions

| Decision | Choice | Rationale |
|----------|--------|-----------|
| **Embedding model** | `gemini-embedding-001` (3072d) | High dimension good for product search, integrates with existing Gemini setup |
| **Vector DB** | Qdrant (self-hosted) | Per Instructions.md; good self-hosted option with rich filtering |
| **LLM framework** | pydantic_ai | Native tool calling support, Google Gemini integration, async streaming |
| **Live data bridge** | Shopify `nodes(ids: [...])` batch fetch | Single query for K candidates instead of K separate requests |
| **Cache** | In-memory LRU (15s TTL) | Simple, no infra dependency; most queries overlap on popular items |
| **Fail-open** | Return snapshot with stale flag | Better UX than blocking on live fetch failure |
| **Embedding strategy** | One point per variant | Variants have different prices/inventory; product fields inherited |
| **Point ID** | UUID v5 from GID | Deterministic — re-running ingestion overwrites existing points |
| **Streaming** | SSE via POST + ReadableStream | Modern browser API, no EventSource limitations on POST |
| **Frontend** | Next.js (same repo) | Existing project structure; Vercel deployment ready |
| **API proxy** | Next.js rewrites | Avoids CORS issues in Codespaces; browser talks to same origin |

---

## Session Notes

- **2026-08-03 (session 5):** Observability — JSONL trace log (Approach A) + message-history/usage dump (Approach B) + frontend history dashboard:
  - Added `backend/tracing.py` — `request_id` (contextvar) + `trace(stage, **data)` writing JSON lines to `logs/traces.jsonl` (`TRACE_LOG` env, `""` disables; `logs/` gitignored). Never raises.
  - Instrumented the full pipeline per request: `chat.request` (message/session_id, latency via wrapped SSE stream → `chat.complete`), `tool.search_products` (the exact query/limit/filters the LLM sent) + `.result` (titles, scores, filters_dropped), `qdrant.hits` (raw vector hits: id/score/title/product_type, candidate_limit) + `qdrant.merged` (kept, dropped_out_of_stock, live_fetch_success, cache_hits), and `llm.messages` (truncated full pydantic_ai history incl. tool-call args + tool returns), `llm.usage` (input/output tokens, requests), `llm.answer` (final text).
  - 🐛 `result.usage` is an **attribute** (RunUsage) in pydantic_ai 2.14.x — calling it raised `'RunUsage' object is not callable`; fixed.
  - Added `backend/routers/history.py` — `GET /history?limit=N` (newest request summaries) + `GET /history/{request_id}` (raw trace lines), registered in `main.py`; proxied in `frontend/next.config.ts` (`/history/:path*`).
  - Frontend dashboard `frontend/src/pages/dashboard.tsx` — list of conversations with chips (search query, filters, product count, OOS dropped, latency, tokens), expandable detail (LLM answer, products with scores, raw trace), refresh + auto-refresh toggle; "📊 History" link on the chat page.
  - **Verified end-to-end:** 3 chat requests → full 9-stage traces; filter-fallback shows both searches (filtered 0-hit → unfiltered retry); `/history` + `/history/{id}` via proxy return data; dashboard compiles (tsc clean) and renders (HTTP 200).
- **2026-08-03 (session 4):** App bring-up, backend-URL fix, out-of-stock filtering, brief descriptions, pushed to GitHub:
  - Started app per `QUICKSTART.md` with **no re-ingest** — Qdrant container already running with `shopify_products` populated (3,979 points). Backend (`uvicorn backend.main:app`, port 8000) and frontend (`next dev`, port 3000) running in background.
  - 🐛 **Fixed "load failed — check backend server is running" in chat UI:** QUICKSTART's Step 5 sets `NEXT_PUBLIC_CHAT_API_URL` to the `-8000.preview.app.github.dev` URL, which is unreachable (HTTP 000, even from inside the codespace). The intended design (per comments in `next.config.ts` + `chat.tsx`) is the **Next.js rewrites proxy** — browser talks to same origin (port 3000), Next proxies `/chat/*` + `/health/*` to `127.0.0.1:8000`. Fix: `NEXT_PUBLIC_CHAT_API_URL=` (empty) + frontend restart. Verified: `GET /health/` → `{"status":"ok"}` and `POST /chat/api/chat` streams a real SSE response through the proxy.
  - **Out-of-stock filtering** in `retrieval_bridge.resolve_live_data()`: results where `available_for_sale is False` are dropped after the live merge (authoritative Shopify flag; unknown/stale availability kept — can't confirm OOS). Qdrant search now over-fetches candidates (`min(max(limit*2, limit+5), 40)`) and trims to `limit` in-stock results so the requested count still fills.
  - **Brief descriptions:** tool snippet truncated 300 → 120 chars in `search_products.py` ("small, not detailed"); `ProductCard.tsx` now renders a compact 2-line description snippet (was not shown at all).
  - **Verified live end-to-end:** `search_products` smoke tests (3 queries) → 0 out-of-stock in every result set, all descriptions ≤120 chars; SSE `products` event via running backend shows 8 in-stock products, desc ≤120.
  - **Pushed to GitHub:** commit `86f673dc` → `origin/main` (includes previous session's uncommitted filter-vocab work in `search_products.py`/`agents.py` + `Progress-tracker.md` + `reasonix.toml`). Secret scan before push: `.env`/`s.txt` gitignored; only redacted `shpat_...` mention in notes. Root `package.json`/`package-lock.json` (Reasonix tooling) intentionally left untracked.
- **2026-08-02 (session 3):** Reworked filter extraction — manual keyword heuristics replaced with LLM-driven filtering:
  - `search_products()` now takes a `filters: dict[str,str] | None` argument; the agent extracts structured filters from the user's semantic query and passes them to the tool for filtered vector search (exact-match Qdrant payload conditions, ANDed).
  - `get_filter_vocab()` (renamed from `_get_option_vocab`) collects distinct filterable values from the catalog — `product_type`, `vendor`, `category`, `status`, `sku`, `tags`, and all `opt_*` variant options (color/size/material...), cached 600s, fails open when Qdrant is down. Failures are **not** cached, so the prompt recovers as soon as Qdrant does.
  - `format_filter_vocab()` renders the vocabulary as an "Available filters" section appended to the agent's system prompt via a dynamic `@agent.system_prompt` — the model only filters on fields/values that actually exist in the store.
  - Removed `_parse_filters`, `_extract_option_filters`, `_category_words`/`_CATEGORY_TOKENS` and the category-refinement post-filter (semantics now handled by the LLM). 🐛 Side-discovery: the old `_FILTER_MAP` matched on camelCase `productType`, which never exists in the payload — the old manual filters were silently dead; agent filters use the real `product_type` key.
  - Kept + hardened: `_sanitize_filters()` (synonym aliases brand→vendor, type→product_type; drops invented fields; case-normalizes values to stored casing) and the 0-hit fallback — now retries unfiltered AND sets `filters_dropped=true` + a `filter_note` on every result so the LLM caveats that results are similar, not filter-exact.
  - `opt_title` excluded from vocab by exact key (not substring — `opt_subtitle` stays valid). `TOOL_DEFINITION` trimmed to name+description (pydantic_ai derives the JSON schema from the function signature + docstring).
  - **Qdrant restarted** (`docker start qdrant`) — v1.18.3, `healthz check passed`, `shopify_products` green: 3,979 points / 3,500 indexed, 3072-dim cosine.
  - **Verified live end-to-end** (with `.env` loaded): vocab loads 11 fields — `product_type` (76), `vendor` (108), `opt_color` (280), `opt_size` (134), plus `opt_material`, `opt_scent`, `opt_size_free`, `category`, `status` (ACTIVE), `sku`, `tags`. `search_products("lace dress", filters={"opt_color": "Red"})` → 3 Lace Dress results, live price 579.60, `price_is_stale=False`, `filters_dropped=None` (filters matched, no fallback). Unfiltered semantic search works; fail-open confirmed (missing `SHOPIFY_ACCESS_TOKEN` → stale snapshot + `price_is_stale=True`, no crash).
  - Verified via mocked smoke tests: schema exposes `filters` (query required, filters optional), sanitization, fallback, dynamic prompt.
- **2026-08-02 (session 2):** Security cleanup — removed the hardcoded Shopify Admin token (`shpat_...`) fallback from `retrieval_bridge.py`, `bulk_export.py`, and `direct_export.py`. Tokens now come only from `SHOPIFY_ACCESS_TOKEN` in `.env` (verified: all 3 modules resolve from env, app still works end-to-end). ⚠️ The old token value remains in git history — **rotate it in Shopify**. Also found `s.txt` at repo root containing what looks like a live Google API key — gitignored, not committed; move it into `.env` and rotate.
- **2026-08-02 (session 1 — current):** Chat UX + search relevance fixes:
  - Rewrote agent system prompt (`backend/utils/agents.py`) — concise by default: one line per product (name, price, availability), no stock/material commentary, no verbose descriptions unless the user explicitly asks about a specific product/tag/size/detail.
  - Added data-driven attribute filtering to `backend/tools/search_products.py`:
    - `_get_option_vocab()` scrolls Qdrant payloads (cached 600s) to learn the distinct `opt_*` values (color, size, material...) actually in the catalog.
    - `_extract_option_filters()` — "what dresses they have in red" now applies an exact Qdrant filter `opt_color=Red` instead of relying on vector similarity (which mixed red + black dresses). Longest-phrase wins ("off white" > "white"); ambiguous phrases matching multiple fields are skipped ("leather" = color AND material); single-char values skipped (avoids "women's" matching size "S"); `opt_title` excluded; "check" stoplisted.
    - Category refinement — queries naming a category ("dresses") keep only results whose title/product_type match, so "red dresses" doesn't surface red shoes/accessories (word-boundary match).
    - Empty-result fallback — if filters match nothing (e.g. a color the store doesn't sell), retry unfiltered so users still get results.
    - Hardened `_parse_filters`: no more IndexError on trailing "from ", vendor stopwords ("sorted by price", "made from wool"), and vendor/product_type values normalized to stored casing via vocab.
  - Verified end-to-end: "what dresses they have in red" → agent replies "We have the Lace Dress in red ($579.60), available in select sizes." with 4 product cards, all `women's dresses` / color Red (no black dresses, no red heels/necklaces). "show me some dresses" → concise one-line-per-product list + offer for more details.
- **2025-07-21 (session 2):** Production bringup session. Debugged backend startup failure (`.env` comment syntax, pydantic_ai provider rename). Switched model to `gemini-3.1-flash-lite`. Rewrote `chatStreamer.py` for pydantic_ai 2.14.1 API changes (`.stream()` removed). Fixed multiple `'NoneType' object is not subscriptable` bugs caused by GraphQL null values (`.get(key, default)` returns `None` when key exists with `null`). Added CORS auto-detection for Codespaces frontend URL. Set up Next.js rewrite proxy so frontend calls backend on same origin. Diagnosed poor search results: Qdrant collection had only 3 malformed points (no vectors). Created `direct_export.py` for faster data export. Deleted and began re-ingesting collection (3,979 points). Embedding step ongoing — rate limited by Gemini free tier (100 RPM).
- **2025-07-21 (session 1):** Fixed Qdrant health check in QUICKSTART.md — Qdrant 1.18.x does not expose `GET /health` (returns 404). Correct endpoints are `GET /` (version info) and `GET /healthz` ("healthz check passed"). Confirmed Qdrant container was already running with populated `shopify_products` collection from previous sessions.
- **Previous sessions:** Completed Phases 1-3 (introspection, ingestion pipeline, retrieval bridge). Qdrant storage populated. Backend skeleton (FastAPI + basic chat) already in place. Completed Phases 4-6 (tool integration, product cards, embed snippet). Wrote `DEPLOY.md` and `Progress-tracker.md`.
- **2025-07-22 (session 1 — current):** Improved rate limiting in embedding pipeline:
  - Rewrote `embed.py`: reduced retry backoff (10s→2s base), max (300s→60s), added jitter
  - Rewrote `run_ingestion.py`: TokenBucket 95→60→30→10→12 RPM (settled on 12 RPM × batch_size=10)
  - Discovered real bottleneck is **TPM (30K/min)** not RPM — store texts avg 200 tokens, so batch_size=10 keeps 24K tokens/min
  - Created `checkpoint.py`: saves batch progress + vectors incrementally to `.ingestion_checkpoint.json` + `.ingestion_vectors.jsonl`  
  - Updated `run_ingestion.py` with `--resume` flag — can pick up mid-way when quota resets
  - Added `--gemini-api-key` flag — override the Gemini API key from the command line (uses `set_api_key()` in embed.py to reinitialize the client)
  - Added `set_api_key()` to `embed.py` — allows runtime key override without re-import
  - Daily RPD quota (1K) exhausted during testing; ingestion will resume with `python3 backend/ingestion/run_ingestion.py --direct --resume` once it resets
- **Known limitations:**
  - Gemini free-tier API key: RPM=100, TPM=30K, RPD=1K. Bulk ingestion of 3,979 points needs ~398 requests (each embedding 10 texts). At ~5s/request, embedding takes ~33 minutes once daily quota resets.
  - Checkpoint files (`.ingestion_checkpoint.json`, `.ingestion_vectors.jsonl`) are created at project root — added to `.gitignore` recommended
  - Qdrant `/health` endpoint doesn't exist in 1.18.x — use `/` or `/healthz`
  - `dict.get(key, default)` returns `None` when key exists with GraphQL null — always use `(d.get(key) or default)` pattern
