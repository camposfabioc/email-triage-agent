#!/usr/bin/env bash
# Phase 6 cron wrapper — reply handler tick (Phase 5.5).
# Invoked by the Pi's user crontab every 5 min during waking hours:
#   */5 7-22 * * *  /home/<user>/EmailTriage/scripts/run_replies.sh
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR/.."

# shellcheck disable=SC1091
source .venv/bin/activate

set -a
[ -f .env ] && . ./.env
set +a

LOG="${EMAILTRIAGE_LOG:-$HOME/.local/state/emailtriage/run.log}"
mkdir -p "$(dirname "$LOG")"

exec python -m emailtriage.replies >> "$LOG" 2>&1
