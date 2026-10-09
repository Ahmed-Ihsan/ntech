#!/usr/bin/env bash
# Quick start: set up the environment, build the magazine, and serve it locally.
#
#   ./start.sh               build from live sources, then serve on port 8000
#   ./start.sh --offline     build from tests/fixtures/items.json (no network)
#   ./start.sh --no-build    serve the last build as-is
#   ./start.sh --port 9000   serve on another port
set -euo pipefail

cd "$(dirname "$0")"

PORT=8000
MODE=live
while [[ $# -gt 0 ]]; do
  case "$1" in
    --offline) MODE=offline ;;
    --no-build) MODE=none ;;
    --port) PORT="${2:?--port needs a number}"; shift ;;
    -h|--help) sed -n '2,7p' "$0"; exit 0 ;;
    *) echo "Unknown option: $1 (see --help)" >&2; exit 2 ;;
  esac
  shift
done

if [[ ! -f trend-radar-main/pyproject.toml ]]; then
  echo "Fetching the trend-radar submodule..."
  git submodule update --init --recursive
fi

if [[ ! -x .venv/bin/python ]]; then
  echo "Creating the virtual environment..."
  python3 -m venv .venv
fi

# Reinstall only when the dependency files change.
STAMP=.venv/.ntech-installed
if [[ ! -f "$STAMP" || pyproject.toml -nt "$STAMP" || trend-radar-main/pyproject.toml -nt "$STAMP" ]]; then
  echo "Installing dependencies..."
  .venv/bin/pip install -q --upgrade pip
  .venv/bin/pip install -q -e ./trend-radar-main -e ".[dev]"
  touch "$STAMP"
fi

case "$MODE" in
  live)    .venv/bin/ntech build ;;
  offline) .venv/bin/ntech build --offline tests/fixtures/items.json --data "$(mktemp -d)" ;;
  none)    [[ -f site/index.html ]] || { echo "No build found in site/. Run without --no-build first." >&2; exit 1; } ;;
esac

URL="http://localhost:${PORT}/"
if command -v xdg-open >/dev/null 2>&1; then
  (sleep 1 && xdg-open "$URL" >/dev/null 2>&1) &
fi
exec .venv/bin/ntech serve --out site --port "$PORT"
