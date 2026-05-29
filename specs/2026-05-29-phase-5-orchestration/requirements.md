# Phase 5 — End-to-end orchestration: Requirements

## Context
Seventh slice of work toward the EmailTriage agent described in [../mission.md](../mission.md). Phase 5 of [../roadmap.md](../roadmap.md) wires the previously built modules — `gmail_client` (Phase 1), `classifier` (Phase 2), `formatter` (Phase 3), `telegram_client` (Phase 4) — into a single `python -m emailtriage.main` entrypoint that the Pi's cron job will run once per day.

Phase 5 is glue. No new domain logic, no new dependencies. It owns: the pipeline order, structured logging, partial-failure handling, the empty-day heartbeat, and the failure-alert path.

## Scope

### In scope
- `emailtriage.main.main() -> int` — single function that runs fetch → classify (per account, per email) → format → send. Returns an exit code (`0` ok, `1` partial / send failure, `2` config error). Module callable via `python -m emailtriage.main`.
- `if __name__ == "__main__": raise SystemExit(main())` wiring.
- Per-account loop: for each `Account` from `load_accounts()`, call `fetch_unread_last_24h`, then `classify` each `Email`, accumulating `ClassifiedEmail` items in the input order of accounts (which is the order `build_digest` relies on for its account grouping).
- Per-account failure handling: a `try/except Exception` around each account's fetch+classify block. On failure, record `(account.name, exception_repr)` in a `failed_accounts` list and continue. Successful accounts still contribute to the digest.
- Empty-day heartbeat: if all accounts succeed and the merged `items` list is empty, still call `build_digest([])` and `send_digest(...)`. The formatter already produces a one-chunk "0 e-mails" message with a `ACTION: 0 | FYI: 0 | NOISE: 0` footer — that *is* the heartbeat. No special-case branch in `main`.
- Partial-failure alert: if `failed_accounts` is non-empty after the digest send, call `telegram_client.send(f"EmailTriage — failed accounts: {names} — see logs")` as a *second* message. Errors from this alert are caught and logged but do not crash `main`; exit code remains `1`.
- Top-level failure alert: any uncaught exception escaping the digest-send path (digest itself failed after retries, or formatter/classifier raised something unexpected) is caught at the top of `main`, logged, and triggers a short Telegram alert:
  `EmailTriage failed: <stage> — <ExceptionType>: <first 200 chars of message>`
  If `telegram_client.send` *also* raises while delivering the alert, log that secondary failure and proceed to exit. Never raise out of the alert path.
- Structured logging — JSON-lines to stdout, one event per stage boundary:
  - `run_started` (with `run_id` = UUID4, ISO timestamp)
  - `accounts_loaded` (count)
  - `account_fetch_ok` / `account_fetch_failed` (account name, count, duration_ms, error on failure)
  - `account_classify_ok` / `account_classify_failed` (account name, count, duration_ms)
  - `digest_built` (chunk count, total chars, duration_ms)
  - `digest_sent` (chunk count, duration_ms)
  - `alert_sent` / `alert_failed` (only when relevant)
  - `run_finished` (exit_code, total_duration_ms, classified_total, failed_account_count)
- `.env` loading via `python-dotenv` at the top of `main()` (same pattern as `scripts/triage_dryrun.py`).
- Unit tests with mocked module-level dependencies (`load_accounts`, `fetch_unread_last_24h`, `classify`, `build_digest`, `send_digest`, `send`) covering: happy path, empty-day heartbeat, single-account failure with partial digest, all-accounts-failed (no digest, alert sent), digest-send failure raises and triggers alert, alert-send failure is swallowed, exit codes.
- README "Phase 5 — End-to-end orchestration" subsection.

### Out of scope (later phases)
- Cron entry, `scripts/run_cron.sh` wrapper, `.env` location on the Pi, RPi deployment (Phase 6).
- Persisting run history, per-run JSON files, sender heuristics (Phase 7).
- Per-email classify-error handling beyond what `classifier.classify` already does — Phase 2's `classify` is contractually total: it returns a `NOISE`-flagged `Classification` rather than raising. Phase 5 trusts that contract and does not wrap each `classify` call in `try/except`. (If the contract changes, the per-account `try/except` still catches it and degrades to "account failed".)
- Replacing or refactoring `scripts/triage_dryrun.py`. It stays as a Telegram-free debug tool. Any future code-sharing between `main` and `triage_dryrun` is deferred.
- A `--dry-run` flag on `main`. The dryrun script already covers that need.
- Anything beyond plain JSON-lines logging (no log rotation, no log file path config — cron will redirect stdout in Phase 6).

## Key decisions

- **Partial digest over fail-fast.** When one account fails (Gmail auth expired, network blip, Ollama down mid-loop on one account), still send what we have for the surviving accounts and surface the failures separately. Rationale: the owner gets *some* signal every morning rather than a black hole; a per-account failure is the most common operational degradation and shouldn't suppress the rest. Exit code `1` ensures cron's mail-on-failure (if ever enabled) still fires.

- **Empty-day heartbeat.** Always send a digest, even if `items == []`. `build_digest([])` already produces a tidy "0 e-mails" message — reuse it. Rationale: the daily Telegram message doubles as a liveness probe. Silence on cron-day is ambiguous (no mail? cron broken? Pi off? Ollama hung?); a "0 e-mails" message rules out two of those.

- **Separate alert message for partial failures.** Failed-account info goes in a second `send(...)` call *after* the digest, not stitched into the digest's last chunk. Rationale: keeps the formatter's chunking contract clean (Phase 3 has no notion of run-time failures), and the digest stays scannable. Two messages 250ms apart is fine.

- **Short alert, swallow secondary failures.** The top-level failure alert is one line, no traceback (`EmailTriage failed: <stage> — <ExceptionType>: <msg[:200]>`). If sending that alert *itself* raises, we log it and exit non-zero anyway. Rationale: matches the "fail loud but never crash twice" pattern. Tracebacks live in the JSON logs on disk (Phase 6); the Telegram alert just gets the owner's attention.

- **JSON-lines to stdout.** One event per stage boundary, each a single JSON object with `event`, `run_id`, `ts`, and stage-specific fields. Rationale: trivially greppable on the Pi (`jq` is already installed in the deployment plan), survives later log shipping if ever added, and keeps the formatter unburdened by a logging dependency. Use stdlib `logging` with a JSON formatter helper local to `main.py` — no new dependency.

- **`run_id` per invocation.** UUID4 generated once at `main()` entry, threaded into every log event. Rationale: when we eventually persist or analyze runs, correlating events across stages is free instead of retrofitted.

- **Module-level entry, no smoke-test script.** Cron will call `python -m emailtriage.main` per the Phase 6 roadmap; running it manually *is* the smoke test (a real digest lands in the chat). No `scripts/main_smoketest.py` — the existing per-module smoketests (`classifier_smoketest.py`, `telegram_smoketest.py`, `triage_dryrun.py`) already cover the sub-flows.

- **`load_accounts` failure is config error (exit 2).** A missing `GMAIL_ACCOUNTS` env var or malformed config is a setup problem, not a delivery problem. Distinguish from runtime failures so the operator can react differently. No Telegram alert in this case (we can't even prove credentials are valid; alerting via Telegram requires `TELEGRAM_*` env which may also be missing on a fresh setup).

- **`load_dotenv()` once at the top of `main`.** Matches the dryrun pattern. Subsequent `_load_config()` calls inside `classifier` and `telegram_client` then see the env they expect.

- **Inter-stage timing via `time.perf_counter()`.** Standard, monotonic, dependency-free.

- **No retries at the orchestration layer.** Per-stage retries already live where they belong: `classifier` retries the LLM parse once; `telegram_client` retries network/5xx/429 up to 3×. `main` does not loop. Rationale: surgical retry only, per the Phase 4 principle.

## Environment variables
No new env vars in Phase 5. Already required by upstream modules:
- `GMAIL_ACCOUNTS`, plus per-account token/credentials paths (Phase 1)
- `OLLAMA_BASE_URL`, `OLLAMA_MODEL` (Phase 2)
- `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` (Phase 4)

`main` does *not* read any env directly; it delegates to each module's `_load_config()`.

## Dependencies
- None new. `python-dotenv` already in `requirements.txt`.
- Stdlib only for orchestration: `logging`, `json`, `time`, `uuid`, `sys`, `traceback`.

## Exit codes
- `0` — full success: digest sent, no failed accounts, no alerts.
- `1` — partial or send failure: some accounts failed and a partial digest + alert was sent, OR digest send itself failed after retries and the failure alert was sent.
- `2` — config error: `load_accounts()` raised `ValueError`, or `_load_config()` for Telegram raised `ValueError` *before* any send attempt. No Telegram interaction.

## References
- Mission and principles (single owner, single chat, fail loud, local-first): [../mission.md](../mission.md)
- Phase ordering and the "structured logging + error alert" bullets: [../roadmap.md](../roadmap.md)
- Phase 1 (Gmail fetch, `Account` / `Email`, `load_accounts`): [../2026-05-18-phase-1-gmail-fetch/](../2026-05-18-phase-1-gmail-fetch/)
- Phase 2 (classifier contract: total function, never raises on classify): [../2026-05-27-phase-2-llm-classification/](../2026-05-27-phase-2-llm-classification/)
- Phase 2.5 (read-only fetch+classify integration script — Telegram-free reference): [../2026-05-27-phase-2.5-fetch-classify-integration/](../2026-05-27-phase-2.5-fetch-classify-integration/)
- Phase 3 (formatter chunking, empty input handling): [../2026-05-28-phase-3-digest-formatting/](../2026-05-28-phase-3-digest-formatting/)
- Phase 4 (`send`, `send_digest`, `TelegramSendError`, retry policy): [../2026-05-28-phase-4-telegram-delivery/](../2026-05-28-phase-4-telegram-delivery/)
