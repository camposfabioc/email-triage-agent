# Phase 5 — End-to-end orchestration: Validation

## Automated
- `python -m pytest tests/test_main.py -v` — all cases pass:
  - happy path (2 accounts, 3 emails, exit 0, no alerts)
  - empty-day heartbeat (`build_digest([])` sent, exit 0)
  - one account's fetch fails → partial digest + separate alert, exit 1
  - one account's classify fails mid-loop → partial digest + alert, exit 1
  - all accounts fail → empty digest still sent + alert listing all, exit 1
  - `load_accounts` raises `ValueError` → exit 2, no Telegram interaction
  - `send_digest` raises `TelegramSendError` → top-level alert sent, exit 1
  - `send_digest` AND alert `send` both raise → no exception escapes `main`, `alert_failed` logged, exit 1
  - unexpected exception in `build_digest` → caught, alert sent, exit 1
  - JSON-lines log format: every event line parses as JSON with `event`, `ts`, `run_id`
  - `run_id` is stable across all events in a single `main()` invocation
  - orchestrator does not retry: `send_digest` failure path calls `send_digest` exactly once
- `python -m pytest` — full suite still green (Phase 1/2/3/4 unaffected).

## Manual
- `python -m emailtriage.main` against the real stack (Gmail OAuth tokens, Ollama running, Telegram bot configured):
  - A digest message lands in the configured Telegram chat.
  - Stdout is a stream of JSON-lines events; piping through `jq -r .event` shows the expected sequence ending in `run_finished`.
  - Every event shares the same `run_id`.
  - Exit code `0`.
- Empty inbox path (run after deliberately marking all unread mail as read, or on a quiet morning):
  - A single "EmailTriage — DD/MM/YYYY — 0 e-mails" message with `ACTION: 0 | FYI: 0 | NOISE: 0` footer arrives.
  - Exit code `0`.
- Partial-failure path: point one account's `token.json` path to a nonexistent file, rerun:
  - The other account's digest still arrives.
  - A second short Telegram message arrives naming the failed account.
  - Exit code `1`.
  - Logs contain `account_fetch_failed` for the broken account and `partial_failure_alert_sent`.
- Config-error path: blank `GMAIL_ACCOUNTS` in `.env`, rerun:
  - Exit code `2`.
  - Stderr names the missing/empty config var.
  - No Telegram messages sent.
- Delivery-failure path: corrupt `TELEGRAM_BOT_TOKEN`, rerun:
  - Exit code `1` within a few seconds (Phase 4 fails fast on 4xx).
  - Logs include `digest_send_failed` and `alert_failed` (the alert uses the same bad token).
  - The corrupted token value does **not** appear anywhere in stdout (Phase 4 redaction inherited).

## Done when
- All automated checks above pass.
- Manual run delivered a real digest, with JSON-lines events on stdout sharing a single `run_id`.
- Empty, partial-failure, config-error, and delivery-failure paths each produced the expected exit codes and Telegram surface.
- README has a "Phase 5 — End-to-end orchestration" section documenting the entry command, exit codes, failure model, logging shape, and the empty-day heartbeat.
- [../roadmap.md](../roadmap.md) Phase 5 bullets reflect the actual deliverables (JSON-lines logging with `run_id`, partial-digest-on-failure, empty-day heartbeat, top-level + partial-failure alerts).
- Commit landed with the message specified in [plan.md](plan.md) §12.
