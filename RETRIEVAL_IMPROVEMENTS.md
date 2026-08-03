# Retrieval Pipeline Improvements — Plan

> Status: **proposal — not implemented yet** (last updated 2026-08-03, session 5)
>
> Context: the chat agent searches Shopify products via `gemini-embedding-001` (3072d) → Qdrant cosine top-k (+ optional exact filters) → live Shopify merge → out-of-stock drop → LLM presents. Current results are "not too good". This file records the diagnosis and the improvement plan to come back to.

---

## 1. Diagnosis (from real traces in `logs/traces.jsonl`)

| # | Weakness | Evidence |
|---|----------|----------|
| 1 | **Semantic-only matching, no keyword signal** | Query "foam mattress queen size" returned Canvas Sneaker / Laceless Sneaker. *Caveat: the store may genuinely sell no mattresses — the vector search then returns "nearest thing anyway", which is worse than saying "we don't have that".* |
| 2 | **Filter fallback throws away precision** | "red dresses" → agent sent `filters={"opt_color": "Red", "product_type": "Dresses"}` → **0 hits** (stored value is `"women's dresses"`, exact match missed) → retried **unfiltered** → Rose Necklace + Sandals shown. |
| 3 | **Duplicate variants crowd the top-N** | One point per variant ⇒ same product fills multiple slots (Canvas Sneaker ×3, Laceless Sneaker ×2 in one top-8). |
| 4 | **No re-ranking / threshold** | Results are raw cosine order; no score threshold, no term-overlap check ⇒ irrelevant-but-close vectors get shown. |

Current pipeline files to touch when implementing:
- `backend/ingestion/retrieval_bridge.py` — query-time search + merge (`resolve_live_data`)
- `backend/tools/search_products.py` — tool wrapper, filter sanitize/fallback
- `backend/ingestion/transform.py` — `build_embedding_text()` (line ~58), one point per variant
- `backend/ingestion/qdrant_store.py` — collection schema, `search()` (dense only today)
- `backend/ingestion/run_ingestion.py` — re-ingest entry point (needed for re-embedding)

---

## 2. Improvements (grouped by effort)

### A. Quick wins — backend-only, **no re-ingest** (do these first)

1. **Dedup by product** — collapse variant points by `product_gid`, keep best-scoring variant per product, then fill to `limit`. Immediate perceived-quality jump.
2. **Term-overlap gate** — after retrieval, if **none** of the top-k results share ≥1 meaningful query token (title/tags/type/category), return nothing and let the LLM say *"we don't carry X"* instead of showing nearest-neighbor junk. Directly fixes mattress→sneakers-style garbage (vocabulary gap or genuine miss).
3. **Qdrant-side pre-filter** — add `status=ACTIVE` + `available_for_sale_snapshot=true` to the query filter (when not overridden), so OOS/draft points never become candidates. Complements the existing live OOS drop.
4. **`min_score` threshold** (~0.35–0.45) — suppress low-similarity noise; return 0 if everything is below it.
5. **Filter relaxation instead of drop-all** — on 0 hits, drop one filter at a time (least specific first) and re-search; plus **substring matching** for `product_type` values ("Dresses" ⊂ "women's dresses"). LLM should say "these match your color/type, but not both".

### B. Hybrid search — biggest relevance jump, **needs re-ingest**

6. **Sparse + dense (BM25-style) with RRF fusion** — Qdrant 1.18 supports sparse vectors + `prefetch` + `fusion: rrF` natively. Add a sparse vector per point built from title/tags/type/category; query both dense and sparse, fuse. Catches exact-term matches the embedding misses ("queen", "foam"). The classic fix for semantic-only misses.
7. **Better `embedding_text`** (`transform.py:58`) — repeat/front-load the title ("Product: Queen Size Foam Mattress — queen mattress, foam…"), trim description to first ~200–300 chars, add a computed attributes line (category path + options + tags as `label: value` pairs). Needs re-ingest (batch when Gemini quota allows).
8. **Optionally switch embedding model** (`text-embedding-004`-class, newer MTEB) — one-time re-ingest, same pipeline.

### C. Query-side (LLM-assisted) — most accurate, token cost

9. **Query rewrite before embedding** — let the agent rewrite the user query into catalog language ("queen size foam mattress" → "mattress queen 160x200 foam cooling"), or **multi-query**: embed 2–3 phrasings and merge results (RRF).
10. **LLM re-rank of top-20** — give the model the 20 candidates (title/price/type), have it pick/order the best 8. Single most accurate lever, costs tokens per query.
11. **HyDE** — embed a hypothetical ideal product description instead of the raw query. Sometimes helps, sometimes hurts; only try after 6–7.

### D. Evaluation loop (use the observability layer we already built)

12. **Golden-query harness** (Approach E in `OBSERVABILITY.md`) — `queries.jsonl` with ~15–25 queries + expected behavior; run before/after every change; diff reports. Measure recall@8, "no-OOS" violations, filter-match rate. Without this you're tuning blind.
13. **Read your traces** — `jq 'select(.stage=="qdrant.hits")' logs/traces.jsonl` shows raw scores/titles; low scores (<0.4) in results are your threshold candidates.

---

## 3. Recommended order

| Step | Change | Re-ingest? | Impact |
|---|---|---|---|
| 1 | Dedup by product + `min_score` + term-overlap gate | No | High (kills duplicates & junk) |
| 2 | Filter relaxation + substring values | No | High (fixes "red dresses") |
| 3 | Snapshot pre-filter (ACTIVE + in-stock) | No | Medium |
| 4 | Golden-query harness | No | Medium (measures everything) |
| 5 | Hybrid sparse+dense + `embedding_text` rework | **Yes** | High (biggest relevance jump) |
| 6 | LLM re-rank / query rewrite | No | Highest accuracy, token cost |

---

## 4. How to measure success (once harness exists)

- **Recall@8**: for each golden query, the expected product (or one of the expected set) appears in the top-8.
- **Precision**: fraction of returned products that plausibly match the query (manual or LLM-graded).
- **No-OOS violations**: any product card with `available_for_sale === false` → regression.
- **Filter-match rate**: for queries with an intended filter ("red dresses"), did the tool-call filters match expectations, and did the fallback keep any filter?
- **Latency**: `chat.complete.latency_ms` from traces; keep an eye on LLM re-rank cost.

---

## 5. Open questions to resolve when you pick this back up

- Does the store actually sell mattresses? (Decides whether mattress→sneakers is a vocab gap or a "no match" case that the term-overlap gate should catch.)
- Budget for tokens/requests: hybrid re-ingest (RPD) vs LLM re-rank per query (RPM/TPM).
- Keep one point per variant (current) or switch to one point per product + variant metadata? (Dedup handles the duplicate-slot problem either way; per-product points halve collection size.)
