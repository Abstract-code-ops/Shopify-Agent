# Observability & Evaluation — Shopify-Agent

How to see **what the LLM returns**, **what it searches the vector store with**, and **what the store returns** — for validation and evaluation.

---

## 1. What exists today (status quo)

| Where | What's logged | Format |
|---|---|---|
| `backend/ingestion/retrieval_bridge.py:233,246,328` | Live fetch batch size, null batch, fetch failure | `print()` |
| `backend/tools/search_products.py:105,252,298` | Vocab load failure, 0-hit filter fallback, tool error | `print()` |
| `backend/utils/chatStreamer.py` | Streams `text` / `tool_call` / `tool_return` / `products` SSE events to the browser | SSE |
| `backend.log` | uvicorn access log (HTTP status, timing per request) | text |
| Qdrant `:6333` | REST console, collection info, `/metrics` (Prometheus) | JSON / Prom |
| `resolve_live_data()` return `meta` | `total_hits`, `live_fetch_success`, `cache_hits`, `query_text` | dict |

**The gap:** no single per-request trace tying together
`user message → LLM prompt → tool-call args (query/filters/limit) → Qdrant hits (ids/scores) → live merge → final answer + latency + token usage`.

---

## 2. Approach A — JSONL trace log (recommended, cheapest)

Add a tiny `backend/tracing.py` that appends JSON lines to `logs/traces.jsonl` (gitignored):

```python
# backend/tracing.py
import json, threading, time, os
from contextvars import ContextVar

_request_id: ContextVar[str] = ContextVar("request_id", default="")
_log_path = os.getenv("TRACE_LOG", "logs/traces.jsonl")

def set_request_id(rid: str): _request_id.set(rid)

def trace(stage: str, **data):
    os.makedirs(os.path.dirname(_log_path), exist_ok=True)
    rec = {"ts": time.time(), "request_id": _request_id.get(), "stage": stage, **data}
    with open(_log_path, "a") as f:
        f.write(json.dumps(rec, default=str) + "\n")
```

Instrument the three layers:

- **`backend/routers/chat.py`** — on POST: `set_request_id(uuid4())`, `trace("chat.request", message=..., session_id=...)`.
- **`backend/tools/search_products.py`** — before/after resolve: `trace("tool.search_products", query=query, filters=filters, limit=limit)` and `trace("tool.search_products.result", n=len(products), titles=[p["title"] for p in products], scores=[p["score"] for p in products])`.
- **`backend/ingestion/retrieval_bridge.py`** — inside `resolve_live_data`: after Qdrant search log raw hits (`trace("qdrant.hits", ids=[h["id"] for h in hits], scores=[...], titles=[...])`); after merge log `trace("qdrant.merged", kept=len(results), dropped_oos=..., live_fetch_success=..., cache_hits=...)`.
- **`backend/utils/chatStreamer.py`** — at the end: `trace("llm.answer", text=full_text)` + `trace("llm.usage", usage=result.usage().__dict__)`.

Consume with `jq`:

```bash
tail -f logs/traces.jsonl | jq -c 'select(.request_id=="<id>")'
jq -r 'select(.stage=="qdrant.hits") | .titles[]' logs/traces.jsonl
```

Why it's the best first step: ~1–2h of work, no infra, gives the full end-to-end trace for every request, and the JSONL doubles as a dataset for offline evaluation.

---

## 3. Approach B — pydantic_ai message-history + usage dump (no changes to tools)

`chatStreamer.py` already iterates `result.all_messages()` to find tool calls. The same list is a complete record of **everything the model saw and said**:

- `ModelRequest` parts → the exact prompt text sent to the model (`TextPart`).
- `ToolCallPart` → the exact `search_products` args the model emitted (`part.args` — query/filters/limit).
- `ToolReturnPart` → the exact tool result the model received (`part.content`).
- `ModelResponse` text parts → the streamed answer.
- `result.usage()` → `RunUsage` (`input_tokens`, `output_tokens`, `requests`, `request_times`) for cost/eval metrics.

Sketch:

```python
# in chatStreamer.py, after the stream completes
trace("llm.messages", messages=result.all_messages(include_metadata=True), model="gemini-3.1-flash-lite")
usage = result.usage()
trace("llm.usage", input_tokens=usage.input_tokens, output_tokens=usage.output_tokens, requests=usage.requests)
```

This is the single most informative hook — no tool/DB instrumentation needed. Caveat: message payloads can be large; truncate `TextPart.content` and `ToolReturnPart.content` to N chars in the log.

---

## 4. Approach C — Qdrant-side observation

- **Prometheus `/metrics`** already exposed on `:6333` (confirmed: `app_info{name="qdrant",version="1.18.3"}`). Scrape it (or just `curl` periodically) for vector-search latency, request counts, segment/optimizer state — signals for "search is slow / collection unhealthy".
- **Raw-hit logging in `resolve_live_data`** — log the Qdrant hits *before* the live merge (id, score, title, product_type, snapshot availability). Then you can compare **vector rank vs. presented rank** and see exactly how many candidates were dropped as out-of-stock (the current OOS filter) — great for evaluating whether the filter is too aggressive.
- **Extend the `meta` block** — add `filters_applied`, `candidate_limit`, `dropped_oos` to the `resolve_live_data()` return so the numbers are inspectable by the LLM/caller, not just logs.

---

## 5. Approach D — Frontend-side visibility

The SSE stream already carries `tool_call` (with args), `tool_return`, and `products` events. Today `chat.tsx` only logs failures (`console.error`/`console.warn` at lines 305/311).

- Add `console.debug('[chat]', event)` on every SSE event in `chat.tsx` — instant devtools trace of what the model searched and what cards were rendered.
- Or a hidden **trace drawer**: if `?debug=1` in the URL, render the raw `tool_call.args` (query/filters) and the `products` payload JSON — lets you validate card content without touching the backend.
- The Next.js rewrites proxy is transparent to this — browser sees only port 3000, so nothing extra to configure.

---

## 6. Approach E — Golden-query eval harness (script)

A repeatable regression/eval script that drives the real backend:

```bash
python3 scripts/eval.py queries.jsonl
```

- `queries.jsonl`: list of `{ "query": "foam mattress queen size", "expect": { "min_products": 1, "no_out_of_stock": true, "filters": {"opt_color": "Red"} } }`.
- For each query: `POST /chat/api/chat`, capture the SSE `text`/`tool_call`/`products` events, latency, and (via Approach B) usage.
- Assertions catch exactly the regressions you care about today:
  - `no_out_of_stock` → every product in the `products` event has `available_for_sale !== false`
  - `filters` → the `tool_call.args` filters match expectations (validates LLM filter extraction)
  - `min_products` → store returned enough relevant hits
- Output: `logs/eval_report.md` (or CSV) with pass/fail per query + the raw search args and answers; diff reports between runs to spot behavior drift after prompt/tool changes.
- Optional: have a second LLM call grade answer quality (relevance, hallucination — products not in tool results, conciseness) and append a score.

---

## 7. Approach F — OpenTelemetry / structured tracing (heavier)

- Wrap `chat → search_products → Qdrant → live fetch` in OTel spans (Python SDK), export to console or OTLP (Jaeger/Grafana Tempo).
- Scales if you deploy to real hosting; overkill for the current single-process codespace setup.
- Lightweight alternative: `contextvars` request_id threaded through the existing `print()` sites (search_products/retrieval_bridge) with a `TRACE=1` env toggle, so the prints become correlated lines in `backend.log` instead of a separate sink.

---

## Recommendation (order of implementation)

1. **A + B together** — one `tracing.py` JSONL sink, plus the message-history + usage dump. Covers "what did the LLM say, what did it search, what did Qdrant return" end-to-end in ~1–2h. This is the foundation everything else reads from.
2. **E** — golden-query harness, especially assertions for the out-of-stock filter and filter-extraction correctness (the two behaviors you care about most right now).
3. **C's meta extension** — `dropped_oos` / `filters_applied` surfaced in results so evaluation can assert on them programmatically.
4. **D** — `console.debug` in chat.tsx is a 5-minute win for interactive validation.
5. **F** — only when/if you deploy and need aggregated metrics.

---

## One-line cheat sheet

- What the LLM returns → `chatStreamer` message-history dump (B) + SSE `text` events.
- What it searches with → `ToolCallPart.args` (B) or `tool_call` SSE event (D).
- What the store returns → `qdrant.hits` raw-hit log (A/C) + `products` SSE event.
- Is it still good after changes → golden-query harness (E).
