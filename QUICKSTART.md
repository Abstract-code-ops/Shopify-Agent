# 🚀 How to Run Shopify-Agent in GitHub Codespaces

This guide is tailored for **GitHub Codespaces**. Everything runs inside your codespace — you just need to forward the right ports and open the URLs.

---

## Prerequisites (already set up)

- ✅ **Docker** — installed (`docker --version`)
- ✅ **Python 3.12** — installed
- ✅ **Node.js** — installed
- ✅ **Your `.env` file** — already has Shopify credentials + Gemini API key
- ✅ **Qdrant storage** — already populated with product data (`qdrant_storage/`)

---

## Step 1 — Start Qdrant (vector database)

```bash
docker run -d --name qdrant \
  -p 6333:6333 -p 6334:6334 \
  -v $(pwd)/qdrant_storage:/qdrant/storage \
  qdrant/qdrant
```

Verify it's running:

```bash
# Returns version info on 200 — confirms Qdrant is up
curl -s http://localhost:6333/
```

> ✅ Expected: `{"title":"qdrant - vector search engine","version":"...","commit":"..."}`  
> ℹ️ Alternatively use `curl -s http://localhost:6333/healthz` → `"healthz check passed"`  
> ⚠️ Note: The `/health` path does **not** exist in Qdrant 1.18.x — use `/` or `/healthz` instead.

---

## Step 2 — Install Python dependencies

```bash
pip install -r requirements.txt
```

---

## Step 3 — Ingest Shopify products into Qdrant

> ⚠️ **Skip this step** if Qdrant already has data (check with `curl -s http://localhost:6333/collections/shopify_products | jq .`).  
> Run it only for a fresh sync.

```bash
# For small stores (recommended — faster):
python3 backend/ingestion/run_ingestion.py --direct

# For large stores (Bulk Operations API):
python3 backend/ingestion/run_ingestion.py
```

---

## Re-running Ingestion

You may need to re-run ingestion to pick up product changes from Shopify. Here's how:

### Option A — Full re-sync (wipes and re-imports everything)

```bash
# 1. Stop Qdrant (optional — you can also delete just the collection via the API)
docker stop qdrant && docker rm qdrant

# 2. Delete old storage to start clean
rm -rf qdrant_storage

# 3. Restart Qdrant
docker run -d --name qdrant \
  -p 6333:6333 -p 6334:6334 \
  -v $(pwd)/qdrant_storage:/qdrant/storage \
  qdrant/qdrant

# 4. Re-run ingestion
python3 backend/ingestion/run_ingestion.py --direct
```

> The pipeline uses deterministic UUIDs (derived from Shopify GIDs), so re-running against an **existing** collection overwrites matching points and adds new ones — no duplicates. If you want to keep the existing Qdrant container running, just delete the collection and re-ingest:
> ```bash
> curl -X DELETE http://localhost:6333/collections/shopify_products
> python3 backend/ingestion/run_ingestion.py --direct
> ```

### Option B — Resume after interruption

If ingestion was interrupted (rate limit, timeout, crash), resume from the last checkpoint:

```bash
python3 backend/ingestion/run_ingestion.py --direct --resume
```

This skips already-embedded batches so you don't waste Gemini API quota.

### Option C — Override the Gemini API key

Use a different Gemini API key than the one in `.env`:

```bash
python3 backend/ingestion/run_ingestion.py --direct --gemini-api-key "AIzaSy..."
```

This overrides `GEMINI_API_KEY` in the environment at runtime — useful when you have a separate key with more quota for the re-ingestion pass.

### Option D — Quick re-sync without deleting Qdrant

If Qdrant is already running with an old `shopify_products` collection, just delete and re-ingest without restarting Docker:

```bash
# Delete the old collection
curl -X DELETE http://localhost:6333/collections/shopify_products

# Re-ingest fresh
python3 backend/ingestion/run_ingestion.py --direct
```

---

## Step 4 — Start the backend (FastAPI)

```bash
uvicorn backend.main:app --host 0.0.0.0 --port 8000 --reload
```

This runs in the foreground. When Codespaces detects port 8000 is listening, it will ask if you want to forward it.

**Click "Open in Browser" when prompted by Codespaces**, or manually forward the port:

1. Open the **Ports** tab in the Codespaces panel (bottom panel, tab "Ports")
2. Find port **8000** — it should already show
3. Right-click it → **Port Visibility** → **Public**
4. Copy the URL — it looks like: `https://<your-codespace>-8000.preview.app.github.dev`

---

## Step 5 — Configure the frontend to reach the backend

In a **new terminal** (leave the backend running), tell the frontend where the backend is:

```bash
# Replace YOUR_CODESPACE_NAME with your actual codespace name
export CODESPACE_NAME=$(echo $CODESPACE_NAME)

# The public backend URL
export BACKEND_URL="https://${CODESPACE_NAME}-8000.preview.app.github.dev"

echo "Backend URL: $BACKEND_URL"
```
Then set it in the frontend's env file:

```bash
echo "NEXT_PUBLIC_CHAT_API_URL=$BACKEND_URL" > frontend/.env.local
```

---

## Step 6 — Start the frontend (Next.js)

```bash
cd frontend
npm install
npm run dev -- -H 0.0.0.0
```

Once it's running, Codespaces will prompt you to open it.

1. Open the **Ports** tab again
2. Find port **3000**
3. Right-click → **Port Visibility** → **Public**
4. Click the globe icon (🌐) or copy the URL: `https://<your-codespace>-3000.preview.app.github.dev`

---

## Step 7 — Open the chat website

Click the URL for port 3000, or open:

```
https://<your-codespace>-3000.preview.app.github.dev
```

You should see the chat interface. Try typing:

- *"foam mattress queen size"*
- *"show me all products"*
- *"what mattresses do you have under $500?"*

The agent will:
1. Embed your query
2. Search Qdrant for similar products
3. Fetch **live** prices and inventory from Shopify
4. Stream the answer and show product cards inline

---

## Keep Things Running (Background Jobs)

To avoid tying up your terminal, start the services in the background:

```bash
# Start backend in background
nohup uvicorn backend.main:app --host 0.0.0.0 --port 8000 --reload > backend.log 2>&1 &

# Start frontend in background  
cd frontend
nohup npm run dev -- -H 0.0.0.0 > frontend.log 2>&1 &
cd ..
```

Check logs:

```bash
tail -f backend.log    # Backend logs
tail -f frontend.log   # Frontend logs
```

---

## Architecture (Codespaces)

```
Browser (your browser on your machine)
        │
        ▼  https://<codespace>-3000.preview.app.github.dev
Next.js Frontend (port 3000 inside codespace)
        │
        ▼  https://<codespace>-8000.preview.app.github.dev
FastAPI Backend (port 8000 inside codespace)
        │
        ├───► Qdrant (port 6333) ───► product vectors
        │
        └───► Shopify Admin API ───► live data
```

---

## Quick Troubleshooting

| Symptom | Fix |
|---------|-----|
| `docker: command not found` | Run `sudo apt-get update && sudo apt-get install -y docker.io` |
| Qdrant "port already allocated" | `docker stop qdrant && docker rm qdrant`, then re-run Step 1 |
| Backend won't start | Did `pip install -r requirements.txt` finish? Check `GEMINI_API_KEY` in `.env` |
| Frontend shows blank / errors | Open browser DevTools → Console. Likely CORS — make sure both ports are **Public** in the Ports tab |
| CORS error in browser | Set `CORS_ORIGINS` env var before starting backend: `export CORS_ORIGINS="https://${CODESPACE_NAME}-3000.preview.app.github.dev"` then restart backend |
| "No products found" | Run the ingestion pipeline: `python3 backend/ingestion/run_ingestion.py` |
| Port 3000 already in use | `lsof -ti:3000 | xargs kill -9` then restart |

---

## Finding Your Codespace Name

```bash
echo $CODESPACE_NAME
```

This gives you the subdomain. Your URLs will be:

- Backend: `https://<name>-8000.preview.app.github.dev`
- Frontend: `https://<name>-3000.preview.app.github.dev`
