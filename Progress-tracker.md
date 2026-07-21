# 📊 Progress Tracker — Shopify-Agent

> **Last updated:** 2025-07-18  
> **Repository:** `/workspaces/Shopify-Agent`

---

## Current Phase

**Phase 4 / 5 / 6** — Chat Backend Tool Integration, Frontend Product Cards, Shopify Embed

**Current Goal:** Complete Phase 4 (tool integration), Phase 5 (frontend cards), and Phase 6 (shopify embed snippet).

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

### Phase 3 — Retrieval Bridge ✅
- [x] `resolve_live_data()` function: embed query → search Qdrant → batch live fetch via `nodes(ids: [...])`
- [x] In-memory LRU cache with configurable TTL (default 15s)
- [x] Fail-open fallback to Qdrant snapshot with stale flag
- [x] Storefront API support (optional, with separate token)
- [x] **File:** `retrieval_bridge.py`

### Phase 4 — Chat Backend Tool Integration ✅
- [x] `backend/tools/search_products.py` — tool function that embeds query, searches Qdrant, calls `resolve_live_data()`
- [x] Natural-language filter extraction (vendor, product_type from query text)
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
  - Reads `NEXT_PUBLIC_CHAT_API_URL` env var (falls back to `http://127.0.0.1:8000`)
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
- [x] `frontend/.env.local` with `NEXT_PUBLIC_CHAT_API_URL`

### Phase 6 — Shopify Theme Embed ✅
- [x] `frontend/embed/shopify-agent.liquid` — Liquid snippet for Shopify themes
  - Floating chat button with toggle animation
  - Iframe loading the frontend widget
  - Mobile-responsive (full-screen on small devices)
  - Configurable position, primary color, widget title
  - Message listener for `close-chat` command
  - Z-index management for overlay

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

_Nothing currently in progress._

---

## Next Up

- **Testing:** End-to-end testing once dependencies can be installed
  - Verify Qdrant connection
  - Run ingestion pipeline against test store
  - Verify chat agent tool calling with actual queries
  - Verify frontend product card rendering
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

---

## Session Notes

- **2025-07-18:** Completed Phases 4-6. Created `backend/tools/search_products.py`, updated `agents.py` with tool registration, rewrote `chatStreamer.py` with SSE tool-call events, updated `chat.py` with POST endpoint, fixed CORS in `main.py`, rewrote `config.py`. Updated frontend chat component to use fetch+ReadableStream with product card rendering. Created `ProductCard.tsx`. Created Shopify embed Liquid snippet. Wrote `DEPLOY.md` and `Progress-tracker.md`.
- **Previous sessions:** Completed Phases 1-3 (introspection, ingestion pipeline, retrieval bridge). Qdrant storage populated. Backend skeleton (FastAPI + basic chat) already in place.
- **Known limitation:** Cannot run `bash` commands on this machine (sandbox blocked). Code is ready for deployment but untested in runtime.
