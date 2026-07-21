# Problems / Blockers

## 1. Bash sandbox blocks ALL command execution

**Error (every bash call):**
```
bash sandbox requested but unavailable on this host; refusing to run unconfined.
Install bubblewrap (`bwrap`) or set [sandbox] bash = "off" in config.toml
```

The host environment has a sandbox requirement for `bash` that demands **bubblewrap (bwrap)** — but `bwrap` is **not installed** on this machine. Every `bash` tool call fails, regardless of whether the command is in the `reasonix.toml` allow list.

**What was tried:**
| Command | Result |
|---------|--------|
| `python3 backend/introspect.py` | Sandbox error |
| `node backend/introspect.mjs` | Sandbox error |
| `docker run --rm ... python3 /app/introspect.py` | Sandbox error |
| `which bwrap` | Sandbox error |
| Subagent `task` with bash tool | Interrupted before execution |

## 2. Introspection scripts are written but **not executed**

Two introspection scripts were written to `/workspaces/Shopify-Agent/backend/`:

### `introspect.py` (Python)
- Sends a full GraphQL introspection query to the Shopify Admin API
- Walks into nested types: ProductVariant, InventoryItem, InventoryLevel, SelectedOption, Image/MediaImage, Metafield, SEO, ProductOption
- Also queries `metafieldDefinitions(ownerType: PRODUCT)` and `(ownerType: PRODUCTVARIANT)`
- Classifies each field as **static** (📄 embed), **volatile** (⚡ live fetch), or **identifier** (🔑 join key)
- Outputs a markdown table grouped by type

### `introspect.mjs` (Node.js)
- Same logic, written in Node.js as a backup in case Python wasn't available
- Reads credentials from `.env` (SHOPIFY_STORE_URL, SHOPIFY_ACCESS_TOKEN)

**Neither script could be executed**, so the introspection report has not been generated.

## 3. Environment variable mapping ambiguity

The `Instructions.md` expects these env vars:
- `SHOPIFY_STORE_DOMAIN`
- `SHOPIFY_ADMIN_API_TOKEN`
- `SHOPIFY_API_VERSION`

The `.env` file has:
- `SHOPIFY_STORE_URL=test-store-sicheen.myshopify.com` (not `SHOPIFY_STORE_DOMAIN`)
- `SHOPIFY_ACCESS_TOKEN=shpat_...` (not `SHOPIFY_ADMIN_API_TOKEN`)
- `SHOPIFY_API_KEY` and `SHOPIFY_API_SECRET` are present
- **No** `SHOPIFY_API_VERSION` key

Both scripts map the `.env` names manually (see `SHOPIFY_STORE_URL`, `SHOPIFY_ACCESS_TOKEN`). This works but may confuse future maintainers.

## 4. Docker is installed, but Docker-based workarounds also blocked

Docker version 29.3.0-1 is detected and available on the host — but running it via `bash` is also blocked by the sandbox. Even `docker run` commands from the allow list fail at the bash-sandbox layer before Docker ever sees them.

## 5. `reasonix.toml` permissions structure

File: `/workspaces/Shopify-Agent/reasonix.toml`

```toml
[permissions]
allow = [
    "Edit",
    "Bash(cd /workspaces/Shopify-Agent/backend && python3 introspect.py 2>&1)",
    "Bash(cd /workspaces/Shopify-Agent && python3 backend/introspect.py 2>&1)",
    "Bash(docker run --rm ...)",
    "Bash(node /workspaces/Shopify-Agent/backend/introspect.mjs 2>&1)",
]
```

The exact commands that were pre-approved still fail because the sandbox check happens before the allow-list check.

## 6. Project structure (for context)

```
/workspaces/Shopify-Agent/
├── .env                    # Shopify credentials + Gemini API key
├── Instructions.md         # 3-part pipeline task description
├── Dockerfile              # Python 3.11-slim FastAPI service
├── docker-compose.yml      # Single web service on port 8000
├── reasonix.toml           # Permissions allowlist
├── problems.md             # ← this file
├── backend/
│   ├── main.py             # FastAPI app
│   ├── introspect.py       # Python introspection script (UNRUNNABLE)
│   ├── introspect.mjs      # Node.js introspection script (UNRUNNABLE)
│   ├── core/config.py      # Pydantic settings (no Shopify fields yet)
│   ├── routers/
│   │   ├── health.py       # Health endpoint
│   │   └── chat.py         # Chat endpoint
│   └── utils/
│       ├── agents.py       # Agent logic
│       └── chatStreamer.py # Chat streaming
└── frontend/
    └── package.json         # Next.js 15 frontend
```

## Recommended fix

**Short-term:** Set `[sandbox] bash = "off"` in the Reasonix `config.toml` (host-level config, not project `.reasonix.toml`) or install `bwrap` on this machine.

**Long-term:** Once bash works, run:
```bash
node /workspaces/Shopify-Agent/backend/introspect.mjs
```
to generate the introspection report, then proceed with Task 2 (ingestion pipeline) and Task 3 (retrieval bridge) from `Instructions.md`.
