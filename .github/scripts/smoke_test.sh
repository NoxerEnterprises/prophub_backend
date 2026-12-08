#!/usr/bin/env bash
# Post-deploy smoke test. Required env: APP_URL (e.g. https://api.example.com)
set -euo pipefail
: "${APP_URL:?APP_URL is not set (GitHub environment variable)}"
base="${APP_URL%/}"

check() {
  local path="$1" body
  for attempt in $(seq 1 10); do
    if body=$(curl -sS --fail --max-time 15 "${base}${path}"); then
      echo "$body"; return 0
    fi
    echo "  ${path} not ready (attempt ${attempt}/10), retrying..." >&2
    sleep 10
  done
  echo "::error::${path} did not return 200" >&2; return 1
}

echo "GET ${base}/health"
check /health >/dev/null

echo "GET ${base}/api/v1/status"
status=$(check /api/v1/status)
echo "$status" | jq .
db=$(echo "$status" | jq -r '.data.database')
if [ "$db" != "ok" ]; then
  echo "::error::API is up but database status is '${db}'"; exit 1
fi
echo "Smoke test passed — version $(echo "$status" | jq -r '.data.version')"
