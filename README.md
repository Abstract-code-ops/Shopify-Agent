# Shopify Agent

A shopping assistant for Shopify stores. Shoppers describe what they want or send a photo; the agent
searches the catalog by meaning or by look, checks live prices and stock, and answers with product
cards. For a photo it explains what each product shares with it and what differs
([plan](docs/plans/shop-by-photo.md)).

**Built with** FastAPI, Pydantic AI, Gemini, Fashion SigLIP, Qdrant, Next.js, Logfire. Runs on Google Cloud Run.

## How it works

```
chat page ── POST /api/chat ──► agent (Gemini) ── search_products ──► Qdrant: which products fit
                                              ├── search_by_photo
                                              └── search_similar
    ▲                                                                Shopify: price and stock now
    └────────── live events: tool_call, products, text, done ◄──────────────┘

Shopify ── webhook when a product changes ──► re-index that product
```

- **Filters come from the catalog.** The agent is told which brands, types, colors and sizes exist.
  A value that doesn't exist is dropped and reported, not guessed.
- **Photos are compared with photos.** Fashion SigLIP turns the shopper's photo into a vector on our own
  CPU; Qdrant finds the product photos closest to it. Gemini sees the photo too, and explains the
  match from the products' descriptions. "The same in blue" searches again with a filter.
- **The photo model was chosen by test.** On 713 product photos the app had never seen, Fashion SigLIP
  put the exact product first for 75%, SigLIP 2 for 67% and CLIP for 34% ([evals](docs/setup/03-evals.md)).
- **A bad photo gets help, not random products.** Gemini checks the photo first. If the shoe is cut off,
  blurred or only shows its sole, it says so and explains how to take it again, without searching.
- **"Find similar" on every card** costs no embedding: the product's photo vector is already stored.
- **Product names are links to their cards.** Gemini writes each name with the product's id, and the
  chat page scrolls to that card. So a product from earlier needs no new search, only its link.
- **No product is explained twice.** If a search brings back a product that Gemini already read in
  this chat, it gets only the name, live price and stock, not the whole description again.
- **Shoppers' photos aren't kept.** The browser shrinks them, the server drops their metadata, and
  they leave the chat's memory an hour after the last message. They stay out of the Logfire traces.
- **Prices are live.** They are read from Shopify for every search (15-second cache). If Shopify is
  down, the last synced price is shown and marked.
- **Only changes are embedded.** Each product stores a hash of its text, so a price change or a
  second ingest costs no embedding calls.
- **The Inspector** beside the chat follows the agent live: each search, its filters, match scores and
  timings, and what the reply cost in tokens and dollars. Full traces are in Logfire.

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
| `uv run python -m evals.agent` | Tests the agent with 35 real chats: right search, true claims, real links and prices ([guide](docs/setup/03-evals.md)) |
| `uv run python -m evals.run` | Scores the photo search and compares three photo models ([guide](docs/setup/03-evals.md)) |
| `uv run pre-commit install` | Lint, format and secret scan before each commit |
| `docker compose up` | The app as in production, on http://localhost:8080 |
| `./scripts/deploy.sh` | Release to Cloud Run (from Cloud Shell) |

To show the chat on a Shopify storefront, paste `frontend/embed/shopify-agent.liquid` into
`theme.liquid`.

## Limits

- Read-only: it can't add to cart or take orders.
- Chat memory lives in the server's memory, so the app runs as one instance.

## Photo credits

Demo data and images: Amazon Berkeley Objects (CC BY-NC 4.0). Prices and stock are made up. Real test
photos: Open Images, by the Flickr photographers named in `evals/real_photos.csv` (CC BY 2.0).

The example photos on the start page are cropped or resized, [CC BY 2.0](https://creativecommons.org/licenses/by/2.0/):
[boots](https://www.flickr.com/photos/56883654@N04/6933057609) by Eli Naeher,
[loafers](https://www.flickr.com/photos/wicker-furniture/8448869250) by Wicker Paradise and
[necklace](https://www.flickr.com/photos/133191363@N08/18597481591) by Enzo Marinari.
