"# Shopify-Agent

An AI-powered conversational product search agent for Shopify stores. It combines natural-language understanding, vector search, live Shopify data, and server-sent events to help customers find products and view current prices and inventory.

Built with FastAPI, Pydantic AI, Google Gemini, Qdrant, and Next.js.

## Highlights

- Conversational product discovery using Google Gemini and Pydantic AI
- Semantic search over Shopify catalog data stored in Qdrant
- Exact-match filtering by brand, product type, category, tags, SKU, and dynamic variant attributes such as color or size
- Live Shopify price and inventory enrichment using the Admin or Storefront GraphQL API
- Graceful stale-data fallback when Shopify is unavailable
- Streaming responses and structured product cards through Server-Sent Events
- Shopify webhook handlers for product updates, deletions, and inventory changes
- Request tracing and an agent history dashboard for debugging and observability
- Batch ingestion with direct GraphQL or Bulk Operations export and resume support

## How It Works

```text
Customer
   |
   | Natural-language question
   v
Next.js chat interface
   |
   | POST /chat/api/chat
   v
FastAPI + Pydantic AI agent
   |
   | search_products tool
   v
Gemini embeddings + Qdrant
   |
   | Variant/Product GIDs
   v
Shopify GraphQL API
   |
   | Live price, inventory, media, and store URL
   v
SSE text stream + product cards
```

1. The ingestion pipeline exports and transforms Shopify products and variants.
2. Gemini creates embeddings from catalog text, and the vectors are stored in Qdrant.
3. The agent interprets the customer query and decides whether to use the search tool.
4. Qdrant performs semantic vector search with optional exact-match payload filters.
5. Shopify GraphQL resolves the matched GIDs and returns fresh price and availability data.
6. The backend streams the generated response and product data to the Next.js interface.

## Core Features

### Semantic product search

The search tool converts a natural-language query into a vector embedding and searches the `shopify_products` Qdrant collection. It can combine semantic relevance with exact catalog filters and automatically retries without filters if a requested filter does not match the catalog.

### Live Shopify enrichment

Catalog vectors provide discovery, but product identity and storefront data come from Shopify's live GraphQL responses. The retrieval bridge:

- Fetches multiple Product and ProductVariant GIDs in one batch
- Prefers the Storefront API when a token is available
- Uses an in-memory LRU cache for recently fetched live data
- Marks returned data as stale if a live fetch fails
- Drops out-of-stock variants or preserves vector snapshot data where appropriate

### Incremental catalog synchronization

Shopify webhooks are available for:

- `products/create`
- `products/update`
- `products/delete`
- `inventory_levels/update`

Webhooks are verified with Shopify's base64 HMAC header (rejected when `SHOPIFY_API_SECRET` is missing), acknowledged immediately, and processed in a background task. Each stored point carries a hash of its embedded text: when the hash changes the variant is re-embedded, otherwise only the payload (price, inventory, status) is updated. Variants deleted in Shopify are removed from Qdrant.

### Streaming chat interface

The frontend consumes SSE events for text, tool calls, tool results, product cards, and completion. It also includes typing animation, responsive product cards, product links, RTL/LTR switching, and an agent history dashboard.

### Observability

Request traces are written as JSONL and exposed through read-only history endpoints. The dashboard shows:

- Search queries and extracted filters
- Returned product count and similarity scores
- Live-fetch success and stale inventory handling
- LLM token usage
- Request latency
- Raw trace stages for a request

## Tech Stack

| Area | Technology |
|---|---|
| Frontend | Next.js 15, React 19, TypeScript, Tailwind CSS |
| Backend | Python, FastAPI, Pydantic, Pydantic AI |
| AI | Google Gemini models and embeddings |
| Vector database | Qdrant |
| Shopify integration | Shopify Admin API and Storefront GraphQL APIs |
| Streaming | Server-Sent Events |
| Deployment | Docker, Docker Compose, Codespaces, local development |

## API Endpoints

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/health/` | Backend health check |
| `GET` | `/chat/stream_chat?prompt=...` | Backward-compatible SSE chat endpoint |
| `POST` | `/chat/api/chat` | Structured chat request with SSE response |
| `GET` | `/history?limit=50` | Summaries of recent agent requests |
| `GET` | `/history/{request_id}` | Raw trace records for one request |
| `POST` | `/webhook/products/create` | Shopify product create webhook |
| `POST` | `/webhook/products/update` | Shopify product update webhook |
| `POST` | `/webhook/products/delete` | Shopify product delete webhook |
| `POST` | `/webhook/inventory_levels/update` | Shopify inventory webhook |

Example chat request:

```bash
curl -N -X POST http://localhost:8000/chat/api/chat \
  -H "Content-Type: application/json" \
  -d '{"message":"Find a queen-size foam mattress under $500","session_id":"demo"}'
```

## Try it in GitHub Codespaces

1. On GitHub: **Code → Codespaces → Create codespace on main**. The dev container installs Python, Node and Docker and forwards ports 3000 (chat UI), 8000 (API docs at `/docs`) and 6333 (Qdrant dashboard).
2. Add your keys, either as Codespaces secrets (`GEMINI_API_KEY`, `SHOPIFY_STORE_URL`, `SHOPIFY_ACCESS_TOKEN`, `SHOPIFY_API_SECRET`) or in a `.env` file as below.
3. Ingest the catalog once: `python3 backend/ingestion/run_ingestion.py --direct`
4. Start everything: `./scripts/dev.sh` — the chat UI opens on port 3000.

The **Inspector** panel beside the chat shows, for every message, the search query and filters the agent used, each result's match score, whether price and stock were live or from the last sync, time to first word, and the request id to look up under **All traces**.

## Getting Started

### Prerequisites

- Python 3.12 or compatible
- Node.js 18+ and npm
- Docker
- A Shopify store with Admin API access
- A Google Gemini API key

### 1. Clone and configure the environment

```bash
git clone https://github.com/Abstract-code-ops/Shopify-Agent.git
cd Shopify-Agent
touch .env
```

Add credentials to `.env`:

```env
SHOPIFY_STORE_URL=your-store.myshopify.com
SHOPIFY_ACCESS_TOKEN=your-admin-api-access-token
SHOPIFY_API_VERSION=2024-10
SHOPIFY_STOREFRONT_TOKEN=your-storefront-token
SHOPIFY_API_SECRET=your-shopify-webhook-secret

GEMINI_API_KEY=your-gemini-api-key
EMBEDDING_MODEL=gemini-embedding-001
EMBEDDING_DIM=3072

QDRANT_HOST=localhost
QDRANT_PORT=6333
QDRANT_COLLECTION=shopify_products

BRIDGE_CACHE_TTL=15
BRIDGE_CACHE_MAX=500
CORS_ORIGINS=http://localhost:3000,http://127.0.0.1:3000

# Protects /history (it contains customer messages). Required in production.
ADMIN_TOKEN=choose-a-long-random-string
# Local testing only: accept webhooks without SHOPIFY_API_SECRET
# ALLOW_UNSIGNED_WEBHOOKS=1
```

Do not commit `.env` or credentials to source control.

### 2. Start Qdrant

```bash
docker run -d --name qdrant \
  -p 6333:6333 \
  -p 6334:6334 \
  -v "$(pwd)/qdrant_storage:/qdrant/storage" \
  qdrant/qdrant
```

Verify it is running:

```bash
curl http://localhost:6333/
```

### 3. Install dependencies and ingest the catalog

```bash
python3 -m pip install -r requirements.txt

# Direct GraphQL export: recommended for smaller stores
python3 backend/ingestion/run_ingestion.py --direct

# Bulk Operations export: useful for larger catalogs
python3 backend/ingestion/run_ingestion.py
```

Resume an interrupted embedding run:

```bash
python3 backend/ingestion/run_ingestion.py --direct --resume
```

### 4. Start the backend

```bash
uvicorn backend.main:app --host 0.0.0.0 --port 8000 --reload
```

Backend health: http://localhost:8000/health/

### 5. Start the frontend

```bash
cd frontend
npm install

# Leave NEXT_PUBLIC_CHAT_API_URL empty to use the Next.js proxy,
# or set it to a reachable FastAPI URL.
printf 'NEXT_PUBLIC_CHAT_API_URL=http://127.0.0.1:8000\n' > .env.local
npm run dev
```

Open http://localhost:3000.

For the same-origin proxy configuration, `NEXT_PUBLIC_CHAT_API_URL` can remain empty and Next.js rewrites `/chat`, `/health`, and `/history` to `http://127.0.0.1:8000`.

## Tests

```bash
pip install pytest
pytest -q tests
```

## Example Questions

- "Show me foam mattresses"
- "Find a queen-size mattress under $500"
- "Which mattresses are available from SleepCo?"
- "Do you have any products in red?"
- "What's the price and availability of this product?"

## Project Structure

```text
backend/
├── main.py                 # FastAPI application setup
├── core/config.py          # Application settings
├── routers/
│   ├── chat.py             # Streaming chat endpoints
│   ├── health.py           # Health endpoint
│   └── history.py          # Trace history API
├── tools/
│   └── search_products.py  # Agent search tool and filter handling
├── ingestion/
│   ├── run_ingestion.py    # Ingestion orchestrator
│   ├── direct_export.py    # Shopify direct GraphQL export
│   ├── bulk_export.py      # Shopify Bulk Operations export
│   ├── transform.py        # Catalog text and payload transformation
│   ├── embed.py            # Gemini embedding generation
│   ├── qdrant_store.py     # Qdrant collection and search operations
│   ├── retrieval_bridge.py # Semantic search plus live Shopify enrichment
│   ├── checkpoint.py       # Resume checkpoints
│   └── webhook_handler.py  # Incremental Shopify synchronization
├── utils/
│   ├── agents.py           # Pydantic AI agent configuration
│   └── chatStreamer.py     # SSE stream formatter
└── tracing.py              # JSONL request tracing

frontend/
└── src/
    ├── components/chat.tsx     # Streaming chat UI
    ├── components/ProductCard.tsx
    └── pages/dashboard.tsx     # Request history and observability dashboard
```

## Deployment Notes

The backend is container-ready and the frontend can be hosted separately. Configure public CORS origins and set `NEXT_PUBLIC_CHAT_API_URL` to the backend's public URL. Shopify webhooks require an externally reachable backend URL and the same `SHOPIFY_API_SECRET` used for HMAC validation.

The Shopify theme embed snippet is available at `frontend/embed/shopify-agent.liquid`.

See [QUICKSTART.md](QUICKSTART.md) and [DEPLOY.md](DEPLOY.md) for Codespaces and deployment guidance.

## Current Scope

- The agent is read-only and does not add items to cart or initiate checkout.
- Conversation memory is kept per `session_id` in process memory (last 20 messages, 1-hour idle expiry); use a shared store such as Redis before running several workers.
- Observability traces are stored locally as JSONL.
- Live Shopify data is cached briefly in process memory rather than in an external cache.

## Engineering Practices

- Deterministic UUIDs derived from Shopify GIDs prevent duplicate ingestion points
- Embedding batches include checkpoint and resume handling
- Qdrant payload filters are normalized and validated against catalog vocabulary
- Live Shopify failures use stale-data flags instead of silently failing
- Request traces correlate search arguments, tool results, LLM usage, answers, and latency

## License

License not specified."
