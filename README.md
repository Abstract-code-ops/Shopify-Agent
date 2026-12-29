# Shopify Agent

A shopping assistant for Shopify stores. Shoppers describe what they want; the agent searches the
catalog by meaning, checks live prices and stock, and answers with product cards. Next up: search by
photo ([plan](docs/plans/shop-by-photo.md)).

**Built with** FastAPI, Pydantic AI, Gemini, Qdrant, Next.js, Logfire. Runs on Google Cloud Run.

## How it works

```
chat page ── POST /api/chat ──► agent (Gemini) ── search_products ──► Qdrant: which products fit
    ▲                                                                Shopify: price and stock now
    └────────── live events: tool_call, products, text, done ◄──────────────┘

Shopify ── webhook when a product changes ──► re-index that product
```

- **Filters come from the catalog.** The agent is told which brands, types, colors and sizes exist.
  A value that doesn't exist is dropped and reported, not guessed.
- **Prices are live.** They are read from Shopify for every search (15-second cache). If Shopify is
  down, the last synced price is shown and marked.
- **Only changes are embedded.** Each product stores a hash of its text, so a price change or a
  second ingest costs no embedding calls.
- **The Inspector** beside the chat shows each search, its filters, match scores and timings. Full
  traces are in Logfire.

## Run it

Accounts and keys: [setup guide](docs/setup/01-accounts-and-data.md).

```bash
cp .env.example .env                 # fill in the keys
uv sync && npm --prefix frontend ci
uv run python -m pipelines.ingest    # Shopify → Qdrant (loading the demo catalog: docs/setup/02)
./scripts/dev.sh                     # chat page on http://localhost:3000
```

| Command | What it does |
|---|---|
| `uv run pytest` | Tests; no keys or network needed |
| `uv run pre-commit install` | Lint, format and secret scan before each commit |
| `docker compose up` | The app as in production, on http://localhost:8080 |
| `./scripts/deploy.sh` | Release to Cloud Run (from Cloud Shell) |

To show the chat on a Shopify storefront, paste `frontend/embed/shopify-agent.liquid` into
`theme.liquid`.

## Limits

- Read-only: it can't add to cart or take orders.
- Chat memory lives in the server's memory, so the app runs as one instance.

Demo data and images: Amazon Berkeley Objects (CC BY-NC 4.0). Prices and stock are made up.
