#!/usr/bin/env bash
# Build the container with Cloud Build and release it on Cloud Run.
# Run from Cloud Shell with .env filled in. Safe to run again for every release.
set -euo pipefail
cd "$(dirname "$0")/.."
set -a; . ./.env; set +a

: "${GCP_PROJECT_ID:?is empty in .env}" "${QDRANT_URL:?is empty in .env}"
REGION=${GCP_REGION:-europe-west1}
SERVICE=${CLOUD_RUN_SERVICE:-shopify-agent}
IMAGE=$REGION-docker.pkg.dev/$GCP_PROJECT_ID/shopify-agent/app
gcloud config set project "$GCP_PROJECT_ID" --quiet

# New projects build and run as this account. It needs permission to build, and
# below, to read each secret.
NUMBER=$(gcloud projects describe "$GCP_PROJECT_ID" --format='value(projectNumber)')
ACCOUNT=serviceAccount:$NUMBER-compute@developer.gserviceaccount.com
gcloud projects add-iam-policy-binding "$GCP_PROJECT_ID" --member="$ACCOUNT" \
  --role=roles/cloudbuild.builds.builder --condition=None --quiet >/dev/null

echo "── Secrets"
SECRETS=()
for name in GEMINI_API_KEY SHOPIFY_CLIENT_SECRET QDRANT_API_KEY LOGFIRE_TOKEN; do
  value=${!name:-}
  [ -n "$value" ] || { echo "$name is empty, skipped"; continue; }
  gcloud secrets describe "$name" >/dev/null 2>&1 ||
    gcloud secrets create "$name" --replication-policy=automatic --quiet
  # Only store a new version when the value changed: six versions are free.
  if [ "$(gcloud secrets versions access latest --secret="$name" 2>/dev/null)" != "$value" ]; then
    printf %s "$value" | gcloud secrets versions add "$name" --data-file=- --quiet
  fi
  gcloud secrets add-iam-policy-binding "$name" --member="$ACCOUNT" \
    --role=roles/secretmanager.secretAccessor --quiet >/dev/null
  SECRETS+=("$name=$name:latest")
done

echo "── Build"
gcloud builds submit --tag "$IMAGE" --timeout=30m --quiet

echo "── Release"
# One instance at most: it caps the bill, and chat sessions live in its memory.
gcloud run deploy "$SERVICE" --image="$IMAGE" --region="$REGION" --quiet \
  --allow-unauthenticated --min-instances=0 --max-instances=1 --cpu=2 --memory=2Gi \
  --set-secrets="$(IFS=,; echo "${SECRETS[*]}")" \
  --set-env-vars="APP_ENV=production,SHOPIFY_STORE_URL=$SHOPIFY_STORE_URL,SHOPIFY_CLIENT_ID=$SHOPIFY_CLIENT_ID,QDRANT_URL=$QDRANT_URL"
URL=$(gcloud run services describe "$SERVICE" --region="$REGION" --format='value(status.url)')

echo "── Keep Qdrant awake"
# The free cluster is suspended after a week without use; /health queries it every 3 days.
gcloud scheduler jobs describe keep-qdrant-awake --location="$REGION" >/dev/null 2>&1 && ACTION=update || ACTION=create
gcloud scheduler jobs "$ACTION" http keep-qdrant-awake --location="$REGION" \
  --schedule="0 6 */3 * *" --uri="$URL/health" --http-method=GET --quiet >/dev/null

curl -fsS "$URL/health" && echo && echo "Live at $URL"
