#!/usr/bin/env bash
# Run the API and web dev server together. Ctrl-C kills both.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

if ! command -v uv >/dev/null 2>&1; then
  echo "uv not found; install from https://docs.astral.sh/uv/" >&2
  exit 1
fi

if [ ! -d "apps/web/node_modules" ]; then
  echo "[dev.sh] installing web deps with npm…"
  (cd apps/web && npm install --no-audit --no-fund)
fi

cleanup() {
  echo
  echo "[dev.sh] stopping…"
  if [ -n "${API_PID:-}" ]; then kill "$API_PID" 2>/dev/null || true; fi
  if [ -n "${WEB_PID:-}" ]; then kill "$WEB_PID" 2>/dev/null || true; fi
  wait 2>/dev/null || true
}
trap cleanup INT TERM

echo "[dev.sh] starting flexi-api on http://127.0.0.1:8000"
FLEXI_API_RELOAD=0 uv run flexi-api &
API_PID=$!

echo "[dev.sh] starting Next.js on http://localhost:3000"
(cd apps/web && npm run dev) &
WEB_PID=$!

wait "$API_PID" "$WEB_PID"
