# Shopify Agent

An AI shopping assistant for Shopify stores that finds products from a photo or a description. It explains
why each product fits, reads price and stock live from Shopify, and shows its own work: every search,
score, second and cent.

**Built with** FastAPI, Pydantic AI, Gemini, Fashion SigLIP, Qdrant, Next.js and Logfire, on Google Cloud Run.

## What it does

- **Shop by photo.** Send a photo of clothes, shoes or jewelry and get the closest products, with what each one
  shares with the photo and what differs. Three example photos are ready to try.
- **Shop by words.** Color, size, material, type, brand and budget, in English or Arabic.
- **Go on from any product.** "The same in black", "Find similar" on every card, and links in the answer
  that lead to the card.
- **Say no when that's the answer.** It doesn't invent products, discounts or features, and explains how
  to retake a photo that is cut off or blurred.
- **Browse the store.** A shop with filters, and a page for each product with live sizes, prices and similar
  products. They are the app's own pages, because Shopify hides a development store behind a password.
- **Show its work.** The Inspector follows the agent live: searches, filters, match scores, response time,
  tokens and cost.
- **Light and dark.** It follows the device, with a switch.

## Results

**Photo search.** 713 product photos the app had never seen, from a catalog of 2,980 products:

| Model | Exact product first | In the top 5 |
|---|---|---|
| **Fashion SigLIP, in use** | **75%** (72 to 78) | **87%** |
| SigLIP 2 | 67% (64 to 70) | 84% |
| CLIP | 34% (30 to 37) | 48% |

In brackets: the range the true number is in, 95 times out of 100. On 1,000 photos from the internet,
some of things the store doesn't sell, a strict judge (Gemini) found a good match in the top 5 for 33%, 32%
and 14%: there the two SigLIPs are equal.

**The agent.** Real chats through the app's own endpoint, checked by code (right search, links, prices) and
by a stronger model (true claims, does its job). All checks of a chat must pass:

| Run | Chats passed |
|---|---|
| 10 most important, on GitHub, 29 Dec 2026 | 9: links, prices and claims were right in all 10 |
| Full run before the last fixes, 29 Dec 2026 | 29 of 36 |

Half the replies took under 3.9 seconds, and one costs $0.0018. The 12 most important run again when
a pull request that touches the backend is opened. How to run it all: [evals guide](docs/setup/03-evals.md).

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
  match from the products' descriptions. "The same in blue" searches again with a filter. The design is
  in the [plan](docs/plans/shop-by-photo.md).
- **A bad photo gets help, not random products.** Gemini checks the photo first. If the shoe is cut off,
  blurred or only shows its sole, it says so and explains how to take it again, without searching.
- **"Find similar" on every card** costs no embedding: the product's photo vector is already stored.
- **Product names are links to their cards.** Gemini writes each name with the product's id, and the
  chat page scrolls to that card. So a product from earlier needs no new search, only its link.
- **No product is explained twice.** If a search brings back a product that Gemini already read in
  this chat, it gets only the name, live price and stock, not the whole description again.
- **Shoppers' photos aren't kept.** The browser shrinks them, the server drops their metadata, and
  they leave the chat's memory an hour after the last message. They stay out of the traces in Logfire.
- **Prices are live.** They are read from Shopify for every search (15-second cache). If Shopify is
  down, the last synced price is shown and marked.
- **The store needs no AI call.** Filters and their counts come from Qdrant, similar products from the photo
  vectors already stored, and prices from Shopify. A product's name and photo are in its page's HTML, so a
  link shared on LinkedIn shows them.
- **Only changes are embedded.** Each product stores a hash of its text, so a price change or a
  second ingest costs no embedding calls.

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
| `uv run python -m evals.agent` | Tests the agent with 41 real chats: right search, true claims, real links and prices ([guide](docs/setup/03-evals.md)) |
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

Demo data and images: Amazon Berkeley Objects (CC BY 4.0) and the
[Livostyle open catalog](https://github.com/arturayupov/womens-fashion-catalog-open-data) (MIT).
Prices and stock are made up. Real test
photos: Open Images, by the Flickr photographers named in `evals/real_photos.csv` (CC BY 2.0).

The example photos on the start page are cropped or resized, [CC BY 2.0](https://creativecommons.org/licenses/by/2.0/):
[boots](https://www.flickr.com/photos/56883654@N04/6933057609) by Eli Naeher,
[loafers](https://www.flickr.com/photos/wicker-furniture/8448869250) by Wicker Paradise and
[necklace](https://www.flickr.com/photos/133191363@N08/18597481591) by Enzo Marinari.
