# Setup guide 3 — Score the photo search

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
for bracelets or anklets on their own.

## 3. Score all three photo models

```bash
uv run python -m evals.run
```

This compares SigLIP 2, which the app uses, with CLIP and Fashion SigLIP. The other two must first read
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
