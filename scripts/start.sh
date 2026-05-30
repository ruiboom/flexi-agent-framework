#!/usr/bin/env bash
# Start Flexi-Agent (API + web). Runs preflight checks, bootstraps deps if
# needed, then launches both servers. Ctrl-C kills both cleanly.
#
# Usage:   ./scripts/start.sh [--open]
# Flags:   --open   open http://localhost:$WEB_PORT in the default browser
#                   once both servers are responding.
# Env:     API_PORT (default 8000), WEB_PORT (default 3000),
#          OLLAMA_HOST (default http://localhost:11434),
#          SKIP_OLLAMA_CHECK=1 to bypass the model preflight.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

OPEN_BROWSER=0
for arg in "$@"; do
  case "$arg" in
    --open) OPEN_BROWSER=1 ;;
    -h|--help)
      sed -n '2,10p' "$0" | sed 's/^#//;s/^ //'
      exit 0
      ;;
    *) echo "unknown flag: $arg" >&2; exit 2 ;;
  esac
done

API_PORT="${API_PORT:-8000}"
WEB_PORT="${WEB_PORT:-3000}"

# OLLAMA_HOST may be set to a bind address (e.g. "0.0.0.0" or "0.0.0.0:11434")
# by the Ollama install. The client needs a full URL — normalize.
raw_ollama="${OLLAMA_HOST:-http://localhost:11434}"
case "$raw_ollama" in
  http://*|https://*) OLLAMA_URL="$raw_ollama" ;;
  *)
    host_part="${raw_ollama%%:*}"
    port_part="${raw_ollama##*:}"
    [ "$host_part" = "$port_part" ] && port_part=11434  # no colon -> default port
    [ "$host_part" = "0.0.0.0" ] && host_part=localhost  # 0.0.0.0 isn't reachable as a client
    OLLAMA_URL="http://${host_part}:${port_part}"
    ;;
esac

bold() { printf "\033[1m%s\033[0m\n" "$*"; }
warn() { printf "\033[33m[warn]\033[0m %s\n" "$*"; }
err()  { printf "\033[31m[err]\033[0m  %s\n" "$*" >&2; }
ok()   { printf "\033[32m[ok]\033[0m   %s\n" "$*"; }

bold "==> preflight"

# 1. uv installed
if ! command -v uv >/dev/null 2>&1; then
  err "uv not found. Install: https://docs.astral.sh/uv/"
  exit 1
fi
ok "uv $(uv --version | awk '{print $2}')"

# 2. python deps in sync (cheap if already installed)
if [ ! -d ".venv" ]; then
  bold "==> installing python deps"
  uv sync
else
  uv sync --quiet
fi
ok "python deps ready"

# 3. node + web deps
if ! command -v node >/dev/null 2>&1; then
  err "node not found. Install Node 20+ from https://nodejs.org/"
  exit 1
fi
if [ ! -d "apps/web/node_modules" ]; then
  bold "==> installing web deps"
  (cd apps/web && npm install --no-audit --no-fund)
fi
ok "web deps ready"

# 4. ports free
for p in "$API_PORT" "$WEB_PORT"; do
  if lsof -nP -iTCP:"$p" -sTCP:LISTEN >/dev/null 2>&1; then
    err "port $p already in use. Stop the other process or set API_PORT/WEB_PORT."
    exit 1
  fi
done
ok "ports $API_PORT (api) and $WEB_PORT (web) free"

# 5. Ollama reachable + at least one model pulled
if [ "${SKIP_OLLAMA_CHECK:-0}" != "1" ]; then
  if ! curl -fsS -m 2 "$OLLAMA_URL/api/tags" >/dev/null 2>&1; then
    warn "ollama not reachable at $OLLAMA_URL"
    warn "  start it:    ollama serve   (in another terminal)"
    warn "  or skip:     SKIP_OLLAMA_CHECK=1 ./scripts/start.sh"
    err  "aborting."
    exit 1
  fi
  models=$(curl -fsS "$OLLAMA_URL/api/tags" | grep -o '"name":"[^"]*"' | wc -l | tr -d ' ')
  if [ "$models" = "0" ]; then
    warn "ollama is up but no models are pulled."
    warn "  recommended: ollama pull llama3.1:8b   (5 GB, tool-capable)"
    warn "  or:          ollama pull llama3:latest (no tools, smaller test)"
    err  "aborting."
    exit 1
  fi
  ok "ollama reachable at $OLLAMA_URL ($models model(s) pulled)"
fi

cleanup() {
  echo
  bold "==> stopping"
  if [ -n "${API_PID:-}" ]; then kill "$API_PID" 2>/dev/null || true; fi
  if [ -n "${WEB_PID:-}" ]; then kill "$WEB_PID" 2>/dev/null || true; fi
  wait 2>/dev/null || true
}
trap cleanup INT TERM

bold "==> starting flexi-api on http://127.0.0.1:$API_PORT"
# Pass the normalized Ollama URL so the framework's HTTP client uses it
# (overrides any bind-address-shaped OLLAMA_HOST in the user's shell env).
FLEXI_API_RELOAD=0 API_PORT="$API_PORT" OLLAMA_HOST="$OLLAMA_URL" uv run flexi-api &
API_PID=$!

bold "==> starting Next.js on http://localhost:$WEB_PORT"
(cd apps/web && npm run dev -- -p "$WEB_PORT") &
WEB_PID=$!

# Optionally pop the browser once both servers respond.
if [ "$OPEN_BROWSER" = "1" ]; then
  (
    api_url="http://127.0.0.1:$API_PORT/api/health"
    web_url="http://localhost:$WEB_PORT"
    for _ in $(seq 1 60); do
      if curl -fsS -m 1 "$api_url" >/dev/null 2>&1 \
         && curl -fsS -m 1 "$web_url" >/dev/null 2>&1; then
        if command -v open >/dev/null 2>&1; then
          open "$web_url"
        elif command -v xdg-open >/dev/null 2>&1; then
          xdg-open "$web_url" >/dev/null 2>&1 || true
        fi
        break
      fi
      sleep 1
    done
  ) &
fi

ok "open http://localhost:$WEB_PORT  (Ctrl-C to stop both)"
wait "$API_PID" "$WEB_PID"
