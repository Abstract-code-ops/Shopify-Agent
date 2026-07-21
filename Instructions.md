You are building a pipeline that:
1. Discovers all queryable Shopify Admin API fields for products/variants/inventory and reports them to me.
2. After I tell you which fields matter, fetches that data, generates embeddings, and stores it in a vector DB alongside the queryable fields as metadata.
3. Bridges vector search results back to LIVE Shopify data at query time, so retrieval is semantically smart but price/stock are always fresh.

Credentials: Admin API key, secret, and access token are available as environment variables
(SHOPIFY_STORE_DOMAIN, SHOPIFY_ADMIN_API_TOKEN, SHOPIFY_API_VERSION). Never hardcode them or print them in logs.

Use the Shopify Admin GraphQL API (2024-10+), not REST — REST is legacy for Product/Variant resources.




Task: Introspect the Shopify Admin GraphQL API schema and produce a report of every queryable field
on the `Product` type and its nested types, so I can choose what to store.

Steps:
1. Run a GraphQL introspection query against the Admin API endpoint
   (https://{store}.myshopify.com/admin/api/{version}/graphql.json) for the `Product` type,
   walking into nested object/connection types: ProductVariant, InventoryItem, InventoryLevel,
   SelectedOption, Image/MediaImage, Metafield, SEO, ProductOption.
2. For each field found, capture: field name, GraphQL type, whether it's a list/connection,
   and a one-line description (introspection provides `description` — include it).
3. Explicitly flag fields that are:
   - static/descriptive (title, description, productType, tags, vendor, handle, options) — good embedding candidates
   - volatile/live (price, compareAtPrice, inventoryQuantity, availableForSale) — should NOT be embedded,
     only stored as metadata or fetched live
   - identifiers (id, variant id, sku, barcode) — needed as join keys back to Shopify
4. Also introspect Metafields if any custom metafield definitions exist on Product/ProductVariant
   (query `metafieldDefinitions(ownerType: PRODUCT)` and `ownerType: PRODUCTVARIANT`) — these are
   often store-specific and important (e.g. material, care instructions, custom attributes).
5. Output the report as a markdown table grouped by: Product fields / Variant fields /
   Inventory fields / Metafields, with the static-vs-volatile flag on each row.
6. Stop after the report. Do not fetch product data yet or write the embedding pipeline —
   wait for my field selections first.




Task: Using the field selections I've marked (attached/pasted below), build the ingestion pipeline.

Requirements:
1. Bulk export first: for the initial full sync, use Shopify's Bulk Operations API
   (`bulkOperationRunQuery` + polling `currentBulkOperation`) rather than paginated queries —
   it's the efficient path for full-catalog pulls and avoids rate-limit churn.
2. For each product/variant, build:
   - `embedding_text`: a concatenation of the STATIC fields only (title, description, tags,
     productType, vendor, option names/values, relevant metafields) — normalize/clean HTML
     out of description before embedding.
   - `metadata`: a flat object with the fields marked "store as metadata" — include the Shopify
     GID for product and variant (these are the join keys back to live data), sku, handle,
     productType, vendor, tags, and price/inventory AS OF INDEXING TIME (labeled as a snapshot,
     not authoritative).
3. Generate embeddings via gemini and
   upsert into Qdrant (self-hosted via Docker) with the metadata attached as payload for
   filtering (e.g. filter by productType or vendor before/alongside semantic search).

   Qdrant-specific setup:
   - Run via `docker run -p 6333:6333 -p 6334:6334 -v $(pwd)/qdrant_storage:/qdrant/storage qdrant/qdrant`
     with the volume mount so data persists across container restarts.
   - Create one collection (e.g. `shopify_products`) with `VectorParams(size=<embedding dim>,
     distance=Distance.COSINE)` — size must match the embedding model's output dimension exactly.
   - Qdrant point IDs must be an unsigned int or a UUID, not a free-form string. Derive a
     deterministic UUID from each Shopify GID with
     `uuid.uuid5(uuid.NAMESPACE_URL, "gid://shopify/ProductVariant/456")` so re-running ingestion
     overwrites the existing point instead of creating a duplicate.
   - Payload = the metadata object from step 2 above (product_gid, variant_gid, sku, title,
     productType, vendor, tags, price_snapshot, etc.) — explicitly label any volatile field as a
     snapshot (e.g. key name `price_snapshot`, not `price`) so nothing downstream mistakes it for
     authoritative data.
   - Call `create_payload_index` for every field you'll filter on often (productType, vendor,
     tags) BEFORE bulk-loading — indexing after the fact still works but filtered queries scan
     linearly until the index exists.
   - Use `client.upsert(collection_name=..., points=[...])` in batches (a few hundred points per
     call) rather than one point at a time.
4. Chunk sensibly: one embedding per product is usually right unless descriptions are long
   and variants differ meaningfully (e.g. size/material variants with distinct descriptions) —
   in that case consider one embedding per variant with product-level fields inherited.
5. Set up incremental sync via Shopify webhooks (`products/update`, `products/delete`,
   `inventory_levels/update`) so the vector DB doesn't need a full resync each time — webhook
   payload updates just the metadata (fast path) and only re-embeds if a static field changed
   (slow path).
6. Write this as a standalone script/service, not inline notebook code, with clear separation
   between: bulk export, transform, embed, upsert, and webhook listener.




Task: Design and implement the retrieval-time bridge so that after a vector DB hit, we fetch
authoritative live data efficiently.

Design:
1. Query Qdrant with `client.query_points(collection_name=..., query=query_embedding,
   query_filter=Filter(must=[FieldCondition(key="product_type",
   match=MatchValue(value=...))]), limit=10)` — apply payload filters (productType, vendor,
   tags) in the same call as the vector search rather than filtering after the fact.
2. Pull `variant_gid` (and `product_gid`) out of each hit's payload
   (`hit.payload["variant_gid"]`) — this list of GIDs is the candidate set. Never trust the
   snapshot price/inventory in the payload for anything shown to a user or used in a
   transaction — it's a snapshot from indexing time only.
4. Batch the live fetch: use a single GraphQL query with Shopify's `nodes(ids: [...])` field to
   fetch all K candidates in ONE request, not K separate requests. This is the main lever for
   speed.
5. Prefer the Storefront API (not Admin API) for this live fetch when the data will be shown to
   end customers — it's built for public read-heavy traffic, has better caching characteristics,
   and doesn't share Admin API's rate-limit bucket with your ingestion pipeline. Requires a
   separate Storefront access token (public, unauthenticated-safe) alongside the Admin token.
6. Add a short-TTL cache (Redis or in-memory LRU, 5-30s TTL) in front of the live fetch keyed by
   product/variant GID — most vector queries in a short window will overlap on popular items,
   and inventory/price don't change fast enough to need sub-second freshness.
7. Fail-open strategy: if the live fetch fails or times out, fall back to the metadata snapshot
   but flag it clearly (e.g. `"price_is_stale": true`) rather than blocking the response.
8. Return a merged result: semantic rank + score from the vector DB, live price/availability from
   the bridge, and enough metadata (title, image, handle for the storefront URL) for the caller
   to render a result without another round trip.

Deliverable: a single async function `resolve_live_data(candidate_ids: list[str]) -> dict` that
the retrieval layer calls right after the vector query, plus the cache and fallback logic.




Task: Connect the existing FastAPI chat backend (backend/routers/chat.py,
backend/utils/agents.py, backend/utils/chatStreamer.py) to the Qdrant retrieval + live-data
bridge built in Phase 2/3, as a callable tool inside the chat agent loop — not a one-shot RAG
lookup bolted in front of it.

Requirements:
1. Define a `search_products(query: str, filters: dict | None) -> list[dict]` function that:
   - embeds `query` with the same model/dimension used in Phase 2
   - calls `client.query_points()` on Qdrant with any filters (productType, vendor, tags) mapped
     from natural language into `FieldCondition`s
   - passes the resulting candidate GIDs into `resolve_live_data()` from Phase 3
   - returns a compact list of dicts: title, price, availability, image, storefront URL
     (`https://{store}/products/{handle}`), and a short excerpt of why it matched
2. Register `search_products` as a tool the chat model can call mid-conversation (function/tool
   calling, not a fixed retrieve-then-generate pipeline) — the model decides when a user message
   needs a product lookup versus a plain conversational reply.
3. Keep the existing streaming behavior in `chatStreamer.py` intact: stream tokens as they
   generate, but pause/resume correctly around a tool call (stream "searching products..." or
   similar status, then stream the final answer once `search_products` returns).
4. Add a `/api/chat` (or reuse the existing chat route) request/response contract that the
   Next.js frontend in Phase 5 can consume: accept `{ message: str, session_id: str }`, respond
   with a streamed SSE or chunked response containing both text tokens and, when a tool was
   called, a structured `products` array the frontend can render as cards (not just inline text).
5. Add CORS config in FastAPI (`fastapi.middleware.cors.CORSMiddleware`) allowing the Next.js
   frontend's origin — read the allowed origin from an env var, not hardcoded, since it'll differ
   between local dev and deployed.
6. Do not implement cart/checkout in this phase — keep the tool read-only (search + info only).
   Note in code comments that cart integration (Shopify Storefront API `cartCreate` /
   `cartLinesAdd`, using the variant GIDs already stored in Qdrant payloads as the join key) is a
   deliberate later phase, not missing scope.




Task: Build a minimal Next.js frontend (in the existing frontend/ directory) to interact with
the chat backend from Phase 4.

Requirements:
1. A single chat page/route with: message list, input box, send button, streaming response
   rendering (append tokens as they arrive from the SSE/chunked response, don't wait for the
   full response before showing anything).
2. When a response includes a `products` array from the backend, render each as a card — image,
   title, price, availability, and a link to the storefront product URL — inline in the chat
   flow, not just as plain text describing the products.
3. Keep session state client-side (session_id in memory or localStorage) so the backend can
   maintain conversation context across messages without a database yet.
4. Use fetch with a ReadableStream reader (or EventSource for SSE) to consume the backend's
   streamed response — no polling.
5. Minimal styling only (Tailwind, since it's already likely available in a Next.js 15 setup) —
   this is a functional test harness for the pipeline, not the production storefront widget from
   Phase 6.
6. Read the backend URL from an env var (`NEXT_PUBLIC_CHAT_API_URL`) so local dev and a deployed
   backend both work without code changes.

Deliverable: `npm run dev` in frontend/ gives a working chat UI that can search the Shopify test
store's products, backed by the Phase 4 API.




Once Phase 4/5 work end-to-end locally, the same chat can be embedded on the actual Shopify test
store as a theme snippet loading the deployed frontend/backend, with CORS scoped to the store's
domain. Hold this until Phase 4/5 are verified — don't build the theme embed against an unproven
backend.