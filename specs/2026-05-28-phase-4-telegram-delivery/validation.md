# Phase 4 — Telegram delivery: Validation

## Automated
- `python -m pytest tests/test_telegram_client.py -v` — all cases pass:
  - config loading + missing-env error path
  - `send` success on first attempt (no retries, no sleeps)
  - `send` retry on HTTP 5xx then success (exponential backoff respected)
  - `send` retry on `httpx.HTTPError` (network/timeout) then success
  - `send` retry on HTTP 429 honors `Retry-After` header
  - `send` retry on HTTP 429 honors `parameters.retry_after` JSON field when header absent
  - `send` caps `Retry-After` at `_RETRY_AFTER_CAP_S`
  - `send` raises `TelegramSendError` immediately on HTTP 400 (no retry)
  - `send` raises `TelegramSendError` after exhausting 3 attempts
  - `send` error message never contains the bot token
  - `send` calls the correct `/bot<token>/sendMessage` URL
  - `send_digest` with N chunks → N POSTs and N-1 inter-chunk sleeps
  - `send_digest` stops on first chunk failure (later chunks not attempted)
  - `send_digest` no-ops on empty input
- `python -m pytest` — full suite still green (Phase 1/2/3 unaffected).

## Manual
- `python scripts/telegram_smoketest.py` against the real chat:
  - Prints `OK` and exits 0.
  - A real test message lands in the configured Telegram chat within ~1 second.
- Force a configuration failure: rename or blank out `TELEGRAM_BOT_TOKEN` in `.env`, rerun the smoketest:
  - Exits 2 (config error) with a clear message naming the missing env var.
- Force a delivery failure: replace `TELEGRAM_BOT_TOKEN` with an obviously invalid value, rerun the smoketest:
  - Exits 1 within a few seconds (no long backoff, since the API returns 4xx → fail fast).
  - Error output mentions HTTP 4xx / unauthorized but does **not** contain the bad token string.

## Done when
- All automated checks above pass.
- Manual smoketest delivered a real message to the chat.
- Both failure modes (config / delivery) produce the expected exit codes and redacted output.
- README has a "Phase 4 — Telegram delivery" section documenting `send`, `send_digest`, the failure model, and the smoketest.
- [../roadmap.md](../roadmap.md) Phase 4 bullets reflect the actual deliverables (two-function API, surgical retry, `TelegramSendError`).
- Commit landed with the message specified in [plan.md](plan.md) §9.
