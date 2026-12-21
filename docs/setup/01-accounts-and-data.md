# Setup guide 1 — Accounts, server and data

**Goal:** by the end you have every account and key the app needs, an Oracle
Cloud server ready to run it, and the chosen 3,000 chairs and lamps from the
Amazon Berkeley Objects (ABO) dataset sitting on that server.

Time: about 1–2 hours, mostly waiting for downloads and sign-ups.

Keep a private note open as you go (a password manager is ideal) and paste
each value into it as you get it. You will copy them into `.env` in step 6.

| You will collect | Goes into `.env` as |
|---|---|
| Shopify dev store domain | `SHOPIFY_STORE_URL` |
| Shopify app Client ID | `SHOPIFY_CLIENT_ID` |
| Shopify app Client secret | `SHOPIFY_CLIENT_SECRET` |
| Gemini API key | `GEMINI_API_KEY` |
| Logfire write token | `LOGFIRE_TOKEN` |
| A random admin password for the trace dashboard | `ADMIN_TOKEN` |
| Oracle server public IP | (for SSH and the browser) |

> **Never** paste these into chat, GitHub issues or commits. `.env` is already
> in `.gitignore`.

---

## Step 1 — Shopify: a new dev store and an app

Use a **new development store** for this catalog so the old mattress test data
doesn't mix with chairs and lamps. Dev stores are free.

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

Run this in a bash terminal (the Oracle server works). First set the three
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
> `set -a; source .env; set +a` (run it in the repo folder). Codespaces
> secrets only appear in the terminal after the Codespace restarts.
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

1. Open <https://aistudio.google.com/apikey> and **Create API key** (a new project is fine).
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

## Step 4 — Oracle Cloud server

### 4a. Create the instance

1. Oracle Cloud console → **Compute → Instances → Create instance**.
2. Name: `shopify-agent`.
3. **Image:** Canonical **Ubuntu 24.04** (the aarch64/Arm build).
4. **Shape:** `VM.Standard.A1.Flex` (Ampere Arm). Set **2 OCPU and 12 GB RAM** —
   the current Always Free limit for free-tier accounts.
   If you see *Out of capacity*, try another availability domain or try again
   later; capacity frees up regularly.
5. **Networking:** keep the default VCN and public subnet, and make sure
   *Assign a public IPv4 address* is on.
6. **SSH keys:** upload your public key, or let Oracle generate a pair and
   **download the private key now** (you can't get it later).
7. **Boot volume:** 100 GB (Always Free includes 200 GB of block storage in total).
8. Create, wait for *Running*, and note the **public IP**.

### 4b. Open ports 80 and 443 (two places)

Oracle blocks web traffic twice — in the cloud network and on the server itself.
Both must be opened.

**In the console:** Instance → **Subnet** → **Security Lists** → *Default
Security List* → **Add Ingress Rules**:
- Source CIDR `0.0.0.0/0`, protocol TCP, destination ports `80,443`.

**On the server** (after you SSH in, step 4c):

```bash
sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 80 -j ACCEPT
sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 443 -j ACCEPT
sudo netfilter-persistent save
```

Keep ports **6333 (Qdrant)** and **8000 (API)** closed to the internet; only
the web front door (80/443) is public.

### 4c. First login and tools

```bash
# From your laptop (Windows: PowerShell; Mac/Linux: Terminal)
ssh -i path/to/private.key ubuntu@<PUBLIC_IP>
```

Then on the server:

```bash
# System updates
sudo apt update && sudo apt -y upgrade && sudo apt -y install git make unzip

# Docker (official convenience script) + run docker without sudo
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker $USER
newgrp docker
docker run --rm hello-world

# uv (Python package manager)
curl -LsSf https://astral.sh/uv/install.sh | sh
source ~/.local/bin/env
uv --version

# A 4 GB swap file — protects the 12 GB box during image embedding
sudo fallocate -l 4G /swapfile && sudo chmod 600 /swapfile
sudo mkswap /swapfile && sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
```

### 4d. Get the code onto the server

```bash
git clone https://github.com/Abstract-code-ops/Shopify-Agent.git
cd Shopify-Agent
```

(The repository is public, so no key is needed to clone. For pushing from the
server later, add a GitHub deploy key or use `gh auth login`.)

---

## Step 5 — Optional: a free domain with HTTPS

You can use the bare IP for now. When you want a shareable `https://` link:

1. Create a free subdomain at <https://www.duckdns.org> (e.g. `abo-home.duckdns.org`) and point it at the server's public IP.
2. Phase 0 adds **Caddy** to `compose.yaml`; it gets and renews the HTTPS certificate automatically.

---

## Step 6 — Create `.env` on the server

```bash
cd ~/Shopify-Agent
cp .env.example .env
chmod 600 .env          # only your user can read it
nano .env               # paste the values from your note
```

Generate the admin password for the trace dashboard:

```bash
openssl rand -hex 24    # paste the output into ADMIN_TOKEN
```

Fill at least: `SHOPIFY_STORE_URL`, `SHOPIFY_CLIENT_ID`, `SHOPIFY_CLIENT_SECRET`,
`GEMINI_API_KEY`, `LOGFIRE_TOKEN`, `ADMIN_TOKEN`. For webhooks, set
`SHOPIFY_API_SECRET` to the same value as the client secret.

---

## Step 7 — Get the data (chairs and lamps)

The ABO data is public — no AWS account needed. Run these on the server, inside
the repo folder. The script uses only standard Python, so it works before any
other setup.

### 7a. See what's available

```bash
python3 scripts/abo_select.py stats
```

This downloads the listing files and the image index into `data/abo/` (a few
minutes), then prints the chair and lamp counts:

- **usable** — has an English title and a main image
- **2+ images** — also has another photo; these power the photo-search evals

It also writes the full table to `data/abo/stats.csv` (every product type).
Check the matched types look right — for example, that `CHAIR` didn't pull in
something odd. If it did, tell me and I'll tighten the matching words.

### 7b. Select the catalog

```bash
python3 scripts/abo_select.py select --total 3000 --types CHAIR,LAMP
```

- Splits 3,000 evenly between chairs and lamps; if one family is short, the
  other fills the gap.
- Removes duplicate listings (the same product sold in several countries).
- Puts products with extra photos first.
- Uses a fixed random seed (`--seed 42`), so running it again gives the same 3,000.

Results:

| File | What it is |
|---|---|
| `data/abo/selected.jsonl` | The 3,000 products, one per line: title, brand, bullets, colour, material, style, dimensions, image links |
| `data/abo/selected_summary.txt` | Counts per family, photo coverage, 360° spins, 3D models |
| `data/abo/stats.csv` | All product types with counts |

### 7c. Check one image link opens

```bash
head -1 data/abo/selected.jsonl | python3 -c "import sys,json; p=json.load(sys.stdin); print(p['main_image']); print(p['main_image_small'])"
```

Open both links in your browser. The `small` one is up to 256 px (used for
embedding); the `original` one is full size (used for the Shopify product page).

`data/` is not committed to git — it's rebuilt from the script.

---

## Step 8 — Done checklist

- [ ] Shopify dev store created, app installed, token test returns the shop name
- [ ] Gemini key created and rate limits noted
- [ ] Logfire project and write token
- [ ] Oracle server running; SSH works; `docker run hello-world` works; `uv --version` works
- [ ] Ports 80/443 open in the Security List **and** iptables
- [ ] `.env` filled and `chmod 600`
- [ ] `data/abo/selected.jsonl` has 3,000 lines (`wc -l data/abo/selected.jsonl`)
- [ ] `selected_summary.txt` shared with me so we can confirm the split

**Next (Phase 0):** uv project, single settings file with automatic Shopify
token refresh, Docker Compose with Qdrant + Caddy, CI. Then Phase 1 loads these
3,000 products into the Shopify store and Qdrant.

---

## Troubleshooting

| Problem | Fix |
|---|---|
| `shop_not_permitted` when requesting a token | App and store are in different organizations in the Dev Dashboard — create the store under the same org as the app |
| `application_cannot_be_found` with your client ID shown | App not installed on this store, or wrong store domain — release the app version and install it (step 1b) |
| `Invalid API key or access token` | You sent the client ID/secret to the GraphQL API. Exchange them for a token first (step 1c) |
| Oracle *Out of capacity* for A1 | Another availability domain, or retry later; keep 2 OCPU / 12 GB |
| Browser can't reach the server on port 80 | One of the two firewalls is still closed — check the Security List **and** `sudo iptables -L INPUT -n --line-numbers` |
| `docker: permission denied` | Log out and back in (or `newgrp docker`) after `usermod` |
| Fewer than 3,000 products selected | The summary shows a ⚠ line. Lower `--total`, or add a third family, e.g. `--types CHAIR,LAMP,TABLE` |

**Data licence:** ABO is CC BY-NC 4.0 — non-commercial use with attribution.
The app shows "Product data and images: Amazon Berkeley Objects (CC BY-NC 4.0).
Prices are synthetic." in its footer.
