# Setup guide 1 — Accounts, Google Cloud and data

**Goal:** by the end you have every account and key the app needs, a Google
Cloud project ready to run it on Cloud Run, a free Qdrant Cloud database, and
the chosen 3,000 necklaces, bracelets, anklets and shoes from the Amazon Berkeley Objects (ABO)
dataset selected and ready to load.

Time: about 1–2 hours, mostly sign-ups and downloads. Everything runs in your
browser — **no GitHub Actions, no Codespaces, no server to manage.**

Keep a private note open (a password manager is ideal) and paste each value
into it as you go. You copy them into `.env` in step 6.

| You will collect | Goes into `.env` as |
|---|---|
| Shopify dev store domain | `SHOPIFY_STORE_URL` |
| Shopify app Client ID | `SHOPIFY_CLIENT_ID` |
| Shopify app Client secret | `SHOPIFY_CLIENT_SECRET` (and `SHOPIFY_API_SECRET`) |
| Gemini API key | `GEMINI_API_KEY` |
| Logfire write token | `LOGFIRE_TOKEN` |
| Qdrant Cloud URL and API key | `QDRANT_URL`, `QDRANT_API_KEY` |
| Google Cloud project ID | `GCP_PROJECT_ID` |
| A random admin password for the trace dashboard | `ADMIN_TOKEN` |

> **Never** paste these into chat, GitHub issues or commits. `.env` is in `.gitignore`.

### Where things run

| Piece | Runs on | Cost |
|---|---|---|
| API + photo model + chat UI (one container) | Google **Cloud Run** | Free tier: 180,000 vCPU-seconds, 360,000 GiB-seconds and 2M requests a month |
| Vector database | **Qdrant Cloud** free cluster | Free (1 GB RAM, 4 GB disk) |
| Building the container | Google **Cloud Build** | Free: 2,500 build-minutes a month |
| One-off data steps | Google **Cloud Shell** (browser terminal) | Free: 50 hours a week, 5 GB saved home folder |
| Container storage | **Artifact Registry** | Free up to 0.5 GB, then $0.10 per GB a month — a few cents (see step 4e) |

---

## Step 1 — Shopify: a new dev store and an app

Use a **new development store** for this catalog so the old mattress test data
doesn't mix with the jewelry and shoes. Dev stores are free.

### 1a. Create the dev store

1. Go to the **Dev Dashboard**: <https://dev.shopify.com/dashboard>
2. **Stores → Create store → Dev store.**
3. Name it, for example `abo-home-demo`. This becomes `abo-home-demo.myshopify.com`.
4. Leave *Generate test data* **off** — we load our own products.
5. Note the domain → `SHOPIFY_STORE_URL=abo-home-demo.myshopify.com`

### 1b. Create the app

Since 1 January 2026 Shopify no longer lets you create custom apps inside the
store admin. Apps are created in the Dev Dashboard instead.

1. In the Dev Dashboard: **Apps → Create app**. Name: `shopify-agent`.
2. App URL: `https://shopify.dev/apps/default-app-home` (we have no embedded admin page).
3. Leave *Embed app in Shopify admin* **unchecked**.
4. Open the app's **version / configuration** and select these Admin API access scopes:

   | Scope | Why |
   |---|---|
   | `read_products`, `write_products` | Read and create the catalog |
   | `read_inventory`, `write_inventory` | Stock levels |
   | `read_locations` | Inventory location for stock |
   | `read_files`, `write_files` | Product images from URLs |
   | `read_publications`, `write_publications` | Publish products to the Online Store |

5. **Release** the version, then **Install** the app on `abo-home-demo`.
6. Open the app's **Settings** and copy **Client ID** and **Client secret**.

> The app and the store must be in the **same organization** in the Dev
> Dashboard, or the token request fails with `shop_not_permitted`.

### 1c. Test that a token works

Dev Dashboard apps don't show a token. The app asks for one with its client ID
and secret, and each token lasts **24 hours**. (Phase 0 adds automatic refresh
to the backend; this is just a manual test.)

Run this in Cloud Shell (step 4c) or any bash terminal. First set the three
values — the secret is typed hidden and isn't saved in your shell history:

```bash
SHOP=abo-home-demo.myshopify.com     # your real store domain
read -p "Client ID: " SHOPIFY_CLIENT_ID
read -s -p "Client secret: " SHOPIFY_CLIENT_SECRET; echo

curl -s -X POST "https://$SHOP/admin/oauth/access_token" \
  -H 'Content-Type: application/x-www-form-urlencoded' \
  --data-urlencode "grant_type=client_credentials" \
  --data-urlencode "client_id=$SHOPIFY_CLIENT_ID" \
  --data-urlencode "client_secret=$SHOPIFY_CLIENT_SECRET"
```

You should get JSON with `"access_token": "..."` and the scopes from step 1b.
If you get an HTML page saying `application_cannot_be_found ... api_key ` with
nothing after `api_key`, the client ID variable was empty — run the `read`
lines again.

> Already filled `.env` (step 6)? Load it instead of the `read` lines:
> `set -a; source .env; set +a` (run it in the repo folder).

Then check the API answers:

```bash
TOKEN=paste-the-access-token
curl -s "https://$SHOP/admin/api/2026-07/graphql.json" \
  -H 'Content-Type: application/json' -H "X-Shopify-Access-Token: $TOKEN" \
  -d '{"query":"{ shop { name currencyCode } }"}'
```

### 1d. Store settings (2 minutes)

In the store admin (**Settings → General**): set currency to **AED** and the
store's country to the UAE. Prices will be synthetic but should look local.

---

## Step 2 — Gemini API key

1. Open <https://aistudio.google.com/apikey> and **Create API key**. If you
   create the Google Cloud project (step 4) first, pick that same project here.
2. Copy it → `GEMINI_API_KEY`.
3. Open **Rate limits** in AI Studio and note the numbers for `gemini-embedding-001`
   and the chat model. Embedding 3,000 products takes roughly 20–30 minutes on the free tier.

> Free-tier usage is governed by Google's free-tier terms, which allow Google to
> use inputs to improve its products. Fine for public catalog data; don't send
> private customer data through a free-tier key.

---

## Step 3 — Logfire (tracing)

1. Sign up at <https://logfire.pydantic.dev> (the free Personal plan).
2. Create a project named `shopify-agent`.
3. **Settings → Write tokens → New write token.** Copy it → `LOGFIRE_TOKEN`.

---

## Step 4 — Google Cloud project

### 4a. Project and billing

1. Open <https://console.cloud.google.com> with the same Google account you use for AI Studio.
2. **Create project** → name `shopify-agent`. Note the **project ID** (e.g.
   `shopify-agent-482113`) → `GCP_PROJECT_ID`.
3. **Billing:** link a billing account. A card is required even for free-tier
   use; new accounts get a 90-day $300 trial credit on top of the free tier.

### 4b. Budget alert (do this before anything else runs)

**Billing → Budgets & alerts → Create budget**

- Scope: project `shopify-agent`
- Amount: **$1** per month
- Alerts at 50%, 90% and 100% to your email

An alert doesn't stop spending by itself, but you'll know within a day if
anything leaves the free tier.

### 4c. Open Cloud Shell and set the defaults

Click the **>_ Activate Cloud Shell** icon at the top right of the console.
A terminal opens in your browser with `gcloud`, `git`, `docker` and Python
already installed. Your home folder (5 GB) is kept between sessions.

```bash
gcloud config set project YOUR_PROJECT_ID
gcloud config set run/region europe-west1
```

> **Region:** `europe-west1` (Belgium) is a lowest-price region, so the free
> allowance goes furthest. The Gulf regions (Doha, Dammam) are nearer but cost
> more per second, so the same free allowance covers less use.

### 4d. Turn on the services

```bash
gcloud services enable run.googleapis.com cloudbuild.googleapis.com \
  artifactregistry.googleapis.com secretmanager.googleapis.com \
  cloudscheduler.googleapis.com
```

### 4e. Container registry with automatic clean-up

Every deploy stores a new container image. Keeping only the latest two keeps
storage near the free 0.5 GB. The photo model makes each image roughly 1 GB, so
expect a few cents a month — the one non-zero item.

```bash
gcloud artifacts repositories create shopify-agent \
  --repository-format=docker --location=europe-west1

cat > /tmp/keep-two.json <<'EOF'
[
  {"name": "keep-latest-two", "action": {"type": "Keep"},
   "mostRecentVersions": {"keepCount": 2}},
  {"name": "delete-older", "action": {"type": "Delete"},
   "condition": {"tagState": "ANY"}}
]
EOF
gcloud artifacts repositories set-cleanup-policies shopify-agent \
  --location=europe-west1 --policy=/tmp/keep-two.json --no-dry-run
```

### 4f. Get the code into Cloud Shell

```bash
cd ~
git clone https://github.com/Abstract-code-ops/Shopify-Agent.git
cd Shopify-Agent
```

Install uv (the Python package manager) in your home folder so it survives restarts:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
source ~/.local/bin/env
uv --version
```

You deploy the app in step 9, with one script. Cloud Build builds the container,
so no GitHub Actions minutes are used.

---

## Step 5 — Qdrant Cloud (free vector database)

1. Sign up at <https://cloud.qdrant.io> (no card needed).
2. **Create cluster → Free.** Provider **GCP**, a **Europe West** region
   (closest to `europe-west1`). Name: `shopify-agent`.
3. When it's ready, copy the **cluster URL** → `QDRANT_URL`.
4. **API keys → Create** → copy it → `QDRANT_API_KEY`.

> A free cluster is **suspended after 1 week without use** and deleted after 4
> weeks. The deploy script (step 9) adds a Cloud Scheduler job that queries it
> every 3 days, within the free allowance. Until you deploy, open the Qdrant
> dashboard at least once a week.

---

## Step 6 — Create `.env` in Cloud Shell

```bash
cd ~/Shopify-Agent
cp .env.example .env
chmod 600 .env
cloudshell edit .env          # opens the file in the browser editor
```

Fill in every empty value. The app stops at startup and names any required
setting that is missing.

The data pipeline and the deploy script both read this file. The deploy script
copies the keys to **Secret Manager**, so they are never baked into the container.

---

## Step 7 — Get the data (jewelry and shoes)

The ABO data is public — no AWS account needed. Run these in Cloud Shell, inside
the repo folder. The script uses only standard Python.

> Cloud Shell closes a session after about 40 minutes without typing. The
> script skips files it has already downloaded, so if a session drops, run the
> same command again.

### 7a. See what's available

```bash
python3 pipelines/abo_select.py stats
```

This downloads the listing files and the image index into `data/abo/` (a few
minutes), then prints the counts for necklaces, bracelets, anklets and shoes:

- **usable** — has an English title and a main image
- **2+ images** — also has another photo; these power the photo-search evals

It also writes the full table to `data/abo/stats.csv`. The script matches the
exact type names, so if a count shows 0, look up the right name in `stats.csv`
(for example `SHOES` vs `BOOT`) and pass it with `--types`.

### 7b. Select the catalog

```bash
python3 pipelines/abo_select.py select --total 3000 --types FINENECKLACEBRACELETANKLET,SHOES
```

- ABO lists necklaces, bracelets and anklets as one type,
  `FINENECKLACEBRACELETANKLET` (about 916 usable). The script splits 3,000
  evenly; jewelry runs short, so shoes fill the gap (about 916 jewelry +
  2,084 shoes).
- Keeps every listing with a title and a main photo. Gemini writes the description later.
- Combines listings of the same product (same main photo, or same brand, title,
  color and model code). Shoe sizes are kept and become size choices. Photos used
  by several products (gift boxes, size charts) are left out.
- Puts products with extra photos first.
- Uses a fixed random seed (`--seed 42`), so running it again gives the same 3,000.

| File | What it is |
|---|---|
| `data/abo/selected.jsonl` | The 3,000 products, one per line: title, brand, bullets, colour, material, style, keywords, image links |
| `data/abo/selected_summary.txt` | Counts per type, photo coverage, duplicates skipped |
| `data/abo/stats.csv` | All product types with counts |

### 7c. Check one image link of each kind opens

```bash
head -1 data/abo/selected.jsonl | python3 -c "import sys,json; p=json.load(sys.stdin); print(p['images'][0]); print(p['images_small'][0])"
```

Open both links in your browser. The `small` one is up to 256 px (used for
embedding); the `original` one is full size (used on the Shopify product page).

### 7d. Free up Cloud Shell space

The raw download is only needed to make the selection:

```bash
du -sh data/abo
rm -f data/abo/abo-listings.tar     # keeps the extracted files and your selection
```

`data/` is not committed to git — the script rebuilds it.

---

## Step 8 — Done checklist

- [ ] Shopify dev store created, app installed, token test returns the shop name
- [ ] Gemini key created and rate limits noted
- [ ] Logfire project and write token
- [ ] Google Cloud project with billing **and a $1 budget alert**
- [ ] Cloud Run, Cloud Build, Artifact Registry, Secret Manager and Cloud Scheduler enabled
- [ ] Artifact Registry repo with the keep-two clean-up policy
- [ ] Qdrant Cloud free cluster, URL and API key
- [ ] `.env` filled in Cloud Shell and `chmod 600`
- [ ] `data/abo/selected.jsonl` has 3,000 lines (`wc -l data/abo/selected.jsonl`)

---

## Step 9 — Check the connections and deploy

In Cloud Shell, inside the repo:

```bash
uv sync                                # installs exactly what uv.lock lists
uv run pytest -q                       # needs no keys
uv run python -m pipelines.ingest      # tests your keys: Shopify and Qdrant
./scripts/deploy.sh                    # first run takes about 5 minutes
```

- **ingest** on the empty store prints `0 products checked, 0 texts embedded`.
  That proves the Shopify token and Qdrant both work, and creates the collection.
- **deploy.sh** stores the keys in Secret Manager, builds the image, releases it,
  sets up the Qdrant keep-alive and prints the app's address. Run it again for
  every new release.

The chat page opens at that address, but it has nothing to sell until Phase 1
loads the 3,000 products.

---

## Troubleshooting

| Problem | Fix |
|---|---|
| `shop_not_permitted` when requesting a token | App and store are in different organizations in the Dev Dashboard — create the store under the same org as the app |
| `application_cannot_be_found` with your client ID shown | App not installed on this store, or wrong store domain — release the app version and install it (step 1b) |
| `Invalid API key or access token` | You sent the client ID/secret to the GraphQL API. Exchange them for a token first (step 1c) |
| `Field required` when the app starts | That setting is empty in `.env` |
| deploy.sh stops at **Build** with a permission error | New permissions can take a minute or two to apply. Run it again |
| `gcloud services enable` asks for billing | Link the billing account to the project first (step 4a) |
| Cloud Shell says the weekly quota is used | It resets weekly (50 hours). Any terminal with `gcloud` installed works the same way |
| `No space left on device` in Cloud Shell | Run step 7d; check `du -sh ~/*` |
| Qdrant cluster shows *Suspended* | Resume it in the Qdrant Cloud console — data is kept for 4 weeks |
| Fewer than 3,000 products selected | The summary shows a ⚠ line. Lower `--total`, or add another type from `stats.csv`, e.g. `--types FINENECKLACEBRACELETANKLET,SHOES,EARRING` |

**Data licence:** ABO is [CC BY 4.0](https://amazon-berkeley-objects.s3.amazonaws.com/index.html), which asks for attribution.
The app shows "Product data and images: Amazon Berkeley Objects (CC BY 4.0).
Prices are synthetic." in its footer.
