#!/usr/bin/env bash
# Phase 6 cron wrapper — daily digest run.
# Invoked by the Pi's user crontab at 07:00 Europe/Amsterdam:
#   0 7 * * *  /home/<user>/EmailTriage/scripts/run_cron.sh
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR/.."

# shellcheck disable=SC1091
source .venv/bin/activate

# Cron's environment is nearly empty — export .env so the app sees its config.
set -a
[ -f .env ] && . ./.env
set +a

LOG="${EMAILTRIAGE_LOG:-$HOME/.local/state/emailtriage/run.log}"
mkdir -p "$(dirname "$LOG")"

exec python -m emailtriage.main >> "$LOG" 2>&1
