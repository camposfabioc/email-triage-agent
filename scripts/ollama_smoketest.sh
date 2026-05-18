#!/usr/bin/env bash
# Smoke-test the local Ollama install + configured model.
set -euo pipefail
cd "$(dirname "$0")/.."
set -a; [ -f .env ] && . ./.env; set +a

HOST="${OLLAMA_HOST:-http://localhost:11434}"
MODEL="${OLLAMA_MODEL:-qwen3.5:9b}"

echo "POST ${HOST}/api/generate (model=${MODEL})"
curl -sS "${HOST}/api/generate" \
  -H 'Content-Type: application/json' \
  -d "{\"model\":\"${MODEL}\",\"prompt\":\"Reply with the single word: ok\",\"stream\":false}"
echo
