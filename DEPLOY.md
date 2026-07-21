# Shopify-Agent Deployment Guide

## Architecture

```
┌─────────────┐     ┌──────────────────┐     ┌──────────────┐
│  Next.js     │────▶│  FastAPI Backend │────▶│  Qdrant      │
│  Frontend    │ SSE │  (chat + tools)  │     │  Vector DB   │
│  (P5)        │     │  (P4)            │     │  (P2)        │
└─────────────┘     └────────┬─────────┘     └──────────────┘
                             │
                             ▼
                     ┌──────────────────┐
                     │  Shopify Admin   │
                     │  API (live data) │
                     └──────────────────┘
```

## Prerequisites

- Docker & Docker Compose (for Qdrant + backend)
- Node.js 18+ (for frontend development)
- Shopify Admin API access token
- Gemini API key
- A Shopify store with products

## Environment Setup

### 1. Clone and configure

```bash
git clone <repo-url>
cd Shopify-Agent
cp .env.example .env   # or use the existing .env
```

Edit `.env` with your credentials:

```env
# Shopify
SHOPIFY_STORE_DOMAIN=your-store.myshopify.com
SHOPIFY_ACCESS_TOKEN=shpat_xxxxxxxxxxxxxxxxxxxxxxxxxxxx
SHOPIFY_API_KEY=xxxxxxxxxxxxxxxxxxxxxxxx
SHOPIFY_API_SECRET=shpss_xxxxxxxxxxxxxxxxxxxxxxxxxxxx
SHOPIFY_API_VERSION=2024-10

# Gemini
GEMINI_API_KEY=AIzaSy_xxxxxxxxxxxxxxxxxxxxxxxxxxxxxx

# Qdrant (defaults for local Docker)
QDRANT_HOST=localhost
QDRANT_PORT=6333
QDRANT_COLLECTION=shopify_products

# CORS (comma-separated origins)
CORS_ORIGINS=http://localhost:3000,http://127.0.0.1:3000,https://your-frontend.vercel.app
```

## Running Locally

### 1. Start Qdrant

```bash
docker run -d --name qdrant \
  -p 6333:6333 -p 6334:6334 \
  -v $(pwd)/qdrant_storage:/qdrant/storage \
  qdrant/qdrant
```

### 2. Run the ingestion pipeline

```bash
# Install Python deps
pip install -r requirements.txt

# Run ingestion (bulk export + embed + upsert to Qdrant)
python3 backend/ingestion/run_ingestion.py
```

### 3. Start the backend

```bash
uvicorn backend.main:app --host 0.0.0.0 --port 8000 --reload
```

### 4. Start the frontend

```bash
cd frontend
npm install
echo "NEXT_PUBLIC_CHAT_API_URL=http://127.0.0.1:8000" > .env.local
npm run dev
```

Visit **http://localhost:3000** to use the chat interface.

## Deploying

### Backend (Docker)

```bash
# Build and push
docker build -t shopify-agent-backend .
docker tag shopify-agent-backend your-registry/shopify-agent-backend
docker push your-registry/shopify-agent-backend

# Deploy to your cloud provider (settings env vars)
```

Or using docker-compose:

```bash
docker-compose up -d
```

### Frontend (Vercel)

```bash
cd frontend
npx vercel

# Set env var in Vercel dashboard:
# NEXT_PUBLIC_CHAT_API_URL = https://your-backend.com
```

## Shopify Theme Embed (Phase 6)

To embed the chat widget on your Shopify store:

1. Deploy the frontend to Vercel and note the URL.
2. Deploy the backend and note its URL.
3. Copy `frontend/embed/shopify-agent.liquid` to your Shopify theme's `Snippets` folder.
4. Edit the snippet and update:
   - `CHAT_API_URL` → your backend URL
   - `FRONTEND_URL` → your frontend URL
5. In your theme's `theme.liquid`, add just before `</body>`:
   ```liquid
   {% render 'shopify-agent' %}
   ```
6. Save and publish the theme.

### Setting up Webhooks (for incremental sync)

In your Shopify Admin Dashboard:

1. Go to **Settings → Notifications → Webhooks**
2. Create webhooks:
   - **Event:** `products/update` — **URL:** `https://your-backend.com/webhook/products/update`
   - **Event:** `products/delete` — **URL:** `https://your-backend.com/webhook/products/delete`
   - **Event:** `inventory_levels/update` — **URL:** `https://your-backend.com/webhook/inventory_levels/update`
3. Format: JSON

The webhook handler (in `backend/ingestion/webhook_handler.py`) will:
- Re-embed products when static fields change (slow path)
- Update metadata only when price/inventory changes (fast path)
- Remove points when products are deleted

## API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| GET | `/health/` | Health check |
| GET | `/chat/stream_chat?prompt=...` | SSE chat stream |
| POST | `/chat/api/chat` | Chat API `{message, session_id}` → SSE |
| POST | `/webhook/products/update` | Shopify webhook |
| POST | `/webhook/products/delete` | Shopify webhook |
| POST | `/webhook/inventory_levels/update` | Shopify webhook |

## SSE Event Types (consumed by frontend)

- `text` — streamed text token (delta)
- `tool_call` — agent called search_products
- `tool_return` — agent received search results
- `products` — structured product data for card rendering
- `done` — stream complete

## Environment Variables Reference

| Variable | Default | Description |
|----------|---------|-------------|
| `SHOPIFY_STORE_DOMAIN` | — | Shopify store domain |
| `SHOPIFY_ACCESS_TOKEN` | — | Admin API access token |
| `SHOPIFY_API_KEY` | — | Admin API key |
| `SHOPIFY_API_SECRET` | — | Webhook HMAC secret |
| `SHOPIFY_API_VERSION` | `2024-10` | API version |
| `SHOPIFY_STOREFRONT_TOKEN` | — | Storefront API token (optional) |
| `GEMINI_API_KEY` | — | Google Gemini API key |
| `QDRANT_HOST` | `localhost` | Qdrant host |
| `QDRANT_PORT` | `6333` | Qdrant gRPC/HTTP port |
| `QDRANT_COLLECTION` | `shopify_products` | Qdrant collection name |
| `EMBEDDING_MODEL` | `gemini-embedding-001` | Embedding model |
| `EMBEDDING_DIM` | `3072` | Embedding dimension |
| `CORS_ORIGINS` | `http://localhost:3000,...` | Allowed CORS origins |
| `BRIDGE_CACHE_TTL` | `15` | Live data cache TTL (seconds) |
| `BRIDGE_CACHE_MAX` | `500` | Max cache entries |
| `NEXT_PUBLIC_CHAT_API_URL` | `http://127.0.0.1:8000` | Backend URL (frontend) |
