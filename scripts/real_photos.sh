#!/usr/bin/env bash
# Get the 1,000 real test photos: from our bucket, or the first time from Open Images.
# Run from Cloud Shell with .env filled in. Safe to run again.
set -euo pipefail
cd "$(dirname "$0")/.."
set -a; . ./.env; set +a

BUCKET=gs://${GCP_PROJECT_ID:?is empty in .env}-test-photos
gcloud config set project "$GCP_PROJECT_ID" --quiet

# Private: nobody outside the project can open it.
gcloud storage buckets describe "$BUCKET" >/dev/null 2>&1 ||
  gcloud storage buckets create "$BUCKET" --location="${GCP_REGION:-europe-west1}" \
    --uniform-bucket-level-access --public-access-prevention

mkdir -p data/evals/real
if gcloud storage ls "$BUCKET/real/" >/dev/null 2>&1; then
  gcloud storage rsync "$BUCKET/real" data/evals/real
fi
uv run python -m evals.data    # downloads what is still missing
gcloud storage rsync data/evals/real "$BUCKET/real"
gcloud storage cp evals/real_photos.csv "$BUCKET/credits.csv"
echo "Stored in $BUCKET"
