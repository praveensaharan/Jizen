#!/usr/bin/env bash
# Before each rehearsal / the real demo: forget learned items (shared Neo4j).
#   ./reset_demo.sh          graph only (then restart the local server yourself for an empty inbox)
#   ./reset_demo.sh --cloud  graph + restart the Cloud Run service (empty inbox there)
set -euo pipefail
cd "$(dirname "$0")"
.venv/bin/python -I scripts/seed_jizen.py --demo-reset
if [ "${1:-}" = "--cloud" ]; then
  gcloud run services update jizen --region asia-northeast1 --update-env-vars "RESET_AT=$(date +%s)" --quiet >/dev/null
  echo "Cloud Run restarted with an empty inbox"
fi
