#!/usr/bin/env bash
# Build Jizen with Cloud Build and deploy it to Cloud Run (public URL). Keys come from .env and are never printed.
set -euo pipefail
cd "$(dirname "$0")"
PROJECT=$(gcloud config get-value project 2>/dev/null)
REGION=asia-northeast1
SERVICE=jizen
IMAGE="$REGION-docker.pkg.dev/$PROJECT/cloud-run-source-deploy/$SERVICE:$(date +%Y%m%d-%H%M%S)"
echo "== build $IMAGE"
gcloud builds submit --tag "$IMAGE" --quiet . >/dev/null
URL=$(gcloud run services describe "$SERVICE" --region "$REGION" --format='value(status.url)' 2>/dev/null || true)
ENVF=$(mktemp "${TMPDIR:-/tmp}/jizen-env.XXXXXX.yaml"); chmod 600 "$ENVF"; trap 'rm -f "$ENVF"' EXIT
.venv/bin/python -I - "$ENVF" "$URL" <<'PY'
import sys, json
keep = {"NEBIUS_API_KEY", "NEO4J_URI", "NEO4J_USERNAME", "NEO4J_PASSWORD", "NEO4J_DATABASE",
        "READER_A_MODEL", "READER_B_MODEL", "TEXT_MODEL", "EMBED_MODEL", "JIZEN_PICK_MODEL", "JIZEN_FX_USD"}
env = {}
for line in open(".env", encoding="utf-8"):
    line = line.strip()
    if line and not line.startswith("#") and "=" in line:
        k, v = line.split("=", 1)
        if k.strip() in keep and v.strip():
            env[k.strip()] = v.strip().strip('"').strip("'")
env.update({"ITSUMONO_GRAPH": "neo4j", "ITSUMONO_LLM": "nebius", "DEFAULT_CLERK": "田中"})
if sys.argv[2]:
    env["PUBLIC_BASE_URL"] = sys.argv[2]
with open(sys.argv[1], "w", encoding="utf-8") as f:
    for k, v in env.items():
        f.write(f"{k}: {json.dumps(v, ensure_ascii=False)}\n")
print("env keys:", ", ".join(sorted(env)))
PY
echo "== deploy"
gcloud run deploy "$SERVICE" --image "$IMAGE" --region "$REGION" --allow-unauthenticated \
  --min-instances 1 --max-instances 1 --no-cpu-throttling --cpu 2 --memory 2Gi --timeout 300 --concurrency 40 \
  --env-vars-file "$ENVF" --quiet >/dev/null
NEW=$(gcloud run services describe "$SERVICE" --region "$REGION" --format='value(status.url)')
if [ "$NEW" != "$URL" ]; then
  gcloud run services update "$SERVICE" --region "$REGION" --update-env-vars "PUBLIC_BASE_URL=$NEW" --quiet >/dev/null
fi
echo "== live: $NEW  (home $NEW/  ·  review $NEW/app  ·  phone $NEW/upload)"
