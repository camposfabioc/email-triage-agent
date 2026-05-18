#!/usr/bin/env bash
# Phase 6 cron wrapper — fleshed out later.
set -euo pipefail
cd "$(dirname "$0")/.."
# shellcheck disable=SC1091
source .venv/bin/activate
set -a; [ -f .env ] && . ./.env; set +a
exec python -m emailtriage.main
