# Setup guide 3 — Score the photo search and the agent

**Goal:** numbers for how well the photo search works, on three kinds of photos the app has never seen.

| Photos | How they are scored | Cost |
|---|---|---|
| Another photo of 1,000 of our own products | Automatic: is that product found? | Free |
| 1,000 real photos from the internet | Gemini says which results are good matches, after a check against you | About $1.10 |
| Your own photos | You say which results are good matches | Free |

Run everything in Cloud Shell, inside the repo, after [guide 2](02-load-the-catalog.md). It needs
`data/abo/selected.jsonl` from that guide. Every command can be stopped and run again.

## 1. The first score

```bash
uv sync
uv run python -m evals.run --only-live
```

## 2. Get the real photos

```bash
./scripts/real_photos.sh
```

It downloads the 1,000 photos in `evals/real_photos.csv`, cuts each to the shoe or necklace, and keeps
them in a private bucket, `gs://YOUR-PROJECT-test-photos`. The next time they come from the bucket.

They are Flickr photos from Google's Open Images, listed there as CC BY 2.0: free to use when the
photographer is named. The list has the name and page of each one, and goes into the bucket as
`credits.csv`. When you show one of these photos, name its photographer.

How they were picked: 400 necklaces and 600 shoes (boots, high heels, sandals, other shoes), by
Google's own labels. One item that fills at least a tenth of the photo; no drawings, groups or items
cut off; no labelled face inside the cut; at most two photos per photographer. Open Images has no label
for bracelets or anklets on their own. Three clothes photos at the end of the list are for the agent's
chats (step 6).

## 3. Score all three photo models

```bash
uv run python -m evals.run
```

This compares Fashion SigLIP, which the app uses, with SigLIP 2 and CLIP. The other two must first read
every product photo, so the first time takes much longer.

## 4. Judge 50 of the real photos, and your own

```bash
uv run python -m evals.judge
```

When it says Ready, click **Web Preview → Preview on port 8080**. For each photo, click every product
that is a good match: the same kind of item, close in shape and color. Then click **Save**. The page
mixes the results of all three models without saying which is which, so the comparison is fair. Judge all
photos by the same standard, also the disappointing ones.

To add your own, click **Add photos or a zip**, or drop them on the page. JPEG, PNG, WebP and iPhone
photos (HEIC) work, and a zip may have folders inside. Bracelets and anklets are the most useful,
because the real photos have none.

If a big zip doesn't go through, upload it with Cloud Shell's **⋮ → Upload** instead and name it:

```bash
uv run python -m evals.judge ~/photos.zip       # a zip
uv run python -m evals.judge ~/photos           # a folder
uv run python -m evals.judge ~/a.jpg ~/b.heic   # single photos
```

Your own photos stay in `data/evals/own` in Cloud Shell. They are never committed, put in the bucket or
sent to Gemini, and the location inside them is removed.

## 5. Check Gemini, then let it judge the rest

```bash
uv run python -m evals.gemini --check    # the 50 you judged, about 6 cents
```

Go on only when kappa is above 0.6. Below that Gemini judges too differently from you, and its
instructions in `evals/gemini.py` need work first.

```bash
uv run python -m evals.gemini            # the rest; stops by itself at $1.50 in total
uv run python -m evals.run               # the full score
```

## Reading the score

- **Other angle:** how often the right product is first, and in the top 5. Amazon's grey size figures,
  on which jewelry is a few pixels, are skipped. A product with no other photo is left out.
- **Real photos** and **my own photos:** how often a good match is first, and in the top 5. When no
  model found a good match, the store may simply not sell anything like it. It still counts as a miss.
- **In brackets:** the range the true number is in, 95 times out of 100. With few photos it is wide.

To see what went wrong, start `evals.judge` again and add `/misses` to its address.

## 6. Test the agent

```bash
uv run python -m evals.agent             # all 41 chats, about $0.20
uv run python -m evals.agent --smoke     # the 12 most important, about $0.06
uv run python -m evals.agent --only sole # chats with "sole" in their name
uv run python -m evals.agent --only sole --repeat 5   # the same chat five times
```

Real chats through the app's own chat endpoint: searches by words, good and bad photos, follow-ups, and
questions where the honest answer is no. The bad photos are good ones that we blur, darken or cut, plus
a real sole, so we know exactly what is wrong with each.

- **Checked by code:** the right search, products that have what was asked for, links that work, and
  prices that match a product, in the store's currency.
- **Checked by a stronger Gemini model:** whether every claim is true according to the product data and
  the photo, and whether the reply does what the chat asks for.

A chat passes only when all its checks pass. Every failure is printed with its reason, and the report is
kept in `data/evals/agent.md`. Gemini doesn't always answer the same, so one failed chat in a run can be
chance; the same chat failing twice is a problem.

## 7. On GitHub

`Checks` runs the code checks, the tests and the page build on every pull request. `Agent evals` runs the
12 chats when a pull request that touches the backend is opened, and fails below 80%. To run it by hand,
use **Actions → Agent evals → Run workflow**. It needs these repository secrets, with the values from
`.env`, under **Settings → Secrets and variables → Actions**:

`GEMINI_API_KEY`, `SHOPIFY_STORE_URL`, `SHOPIFY_CLIENT_ID`, `SHOPIFY_CLIENT_SECRET`, `QDRANT_URL`,
`QDRANT_API_KEY`
