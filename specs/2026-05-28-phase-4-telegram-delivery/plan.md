# Phase 4 — Telegram delivery: Plan

Numbered task groups, executed in order. Each group ends in a verifiable state.

## 1. Roadmap update
- Refresh [../roadmap.md](../roadmap.md) Phase 4 bullets to reflect the agreed surgical retry policy (network + 5xx + 429 w/ `Retry-After`), exponential backoff `1s/2s/4s`, the two-function API (`send` + `send_digest`), and the `TelegramSendError` exit-via-Phase-5 pattern.

## 2. `telegram_client.py` skeleton
In `src/emailtriage/telegram_client.py`:
- `from __future__ import annotations`, imports for `logging`, `os`, `time`, `httpx`, `dataclasses.dataclass`.
- Module logger `logger = logging.getLogger("emailtriage.telegram_client")`.
- Constants:
  - `_API_BASE = "https://api.telegram.org"`
  - `_HTTP_TIMEOUT_SECONDS = 30.0`
  - `_MAX_ATTEMPTS = 3`
  - `_BACKOFF_SCHEDULE = (1.0, 2.0, 4.0)`  # waits *between* attempts
  - `_RETRY_AFTER_CAP_S = 60.0`
  - `_INTER_CHUNK_SLEEP_S = 0.25`
- `class TelegramSendError(RuntimeError): pass`
- `@dataclass(frozen=True) class TelegramConfig: bot_token: str; chat_id: str`
- `_load_config() -> TelegramConfig`: read `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID`; strip; raise `ValueError` with a clear message if either is empty.

## 3. Core `send`
- `def send(text: str, *, config: TelegramConfig | None = None) -> None:`
  - Resolve config; build URL `f"{_API_BASE}/bot{cfg.bot_token}/sendMessage"`.
  - Build JSON body `{"chat_id": cfg.chat_id, "text": text, "disable_web_page_preview": True}`.
  - Retry loop (`for attempt in range(1, _MAX_ATTEMPTS + 1)`):
    - `try` an `httpx.Client(timeout=_HTTP_TIMEOUT_SECONDS).post(url, json=body)`.
    - On `httpx.HTTPError`: classify as transient → schedule retry.
    - On response: inspect `status_code`.
      - `2xx` → return.
      - `429` → read `Retry-After` header or `parameters.retry_after` JSON field; wait `min(retry_after, _RETRY_AFTER_CAP_S)` if present, else `_BACKOFF_SCHEDULE[attempt-1]`. Continue loop.
      - `5xx` → wait `_BACKOFF_SCHEDULE[attempt-1]`, continue.
      - other `4xx` → raise `TelegramSendError(f"Telegram rejected request: HTTP {code} — {short_body}")` immediately. **No retry.**
  - After loop exits without success → raise `TelegramSendError(f"Telegram send failed after {_MAX_ATTEMPTS} attempts: {last_reason}")`.
- Helper `_short_body(response) -> str`: return at most ~200 chars of the response text, with newlines collapsed; never include any URL or the bot token (the body itself never contains the token, but defensive: strip any `bot<token>` substring via simple `cfg.bot_token` replacement before logging if it slipped in).
- All log calls at `WARNING` for retries, `ERROR` on final failure. Never log `cfg.bot_token` or the constructed URL.

## 4. `send_digest`
- `def send_digest(chunks: list[str], *, config: TelegramConfig | None = None) -> None:`
  - If `chunks` is empty: return immediately (no-op; Phase 3 guarantees ≥1 chunk, but defensive).
  - Resolve config once; pass through to each `send` so env is read once per digest.
  - `for i, chunk in enumerate(chunks):`
    - `send(chunk, config=cfg)` — propagates `TelegramSendError`.
    - If not the last chunk: `time.sleep(_INTER_CHUNK_SLEEP_S)`.

## 5. Unit tests
New file `tests/test_telegram_client.py`. Mock `httpx.Client` via `monkeypatch`, similar to `tests/test_classifier.py`. Patch `time.sleep` to a no-op so the suite stays fast.

Cases:
- `_load_config` reads env; raises `ValueError` when either var is missing/empty.
- `send` success on first attempt: one POST, returns `None`, no sleeps.
- `send` retries on 5xx then succeeds on 2nd attempt: 2 POSTs, 1 sleep of `1.0`.
- `send` retries on `httpx.ConnectError` then succeeds: 2 POSTs, 1 sleep of `1.0`.
- `send` retries on 429 honoring `Retry-After` header `"3"`: sleeps `3.0` (not the exponential `1.0`).
- `send` retries on 429 honoring `parameters.retry_after` JSON field when header absent.
- `send` caps `Retry-After` at `_RETRY_AFTER_CAP_S` when Telegram returns a huge value.
- `send` raises `TelegramSendError` immediately on HTTP 400 (no retry, no sleep).
- `send` raises `TelegramSendError` after exhausting 3 attempts of 5xx; total sleeps = `1.0 + 2.0` (no sleep after the final attempt).
- `send` error message contains the status code but does NOT contain the bot token, even if the test token is `secret_token_xyz`.
- `send` uses the URL `https://api.telegram.org/bot<token>/sendMessage` (assert by inspecting the mocked request).
- `send_digest` with 3 chunks: 3 successful POSTs, 2 inter-chunk sleeps of `0.25`.
- `send_digest` failure on chunk 2 raises `TelegramSendError`; only 2 POSTs total; chunk 3 not attempted.
- `send_digest` empty list: no POSTs, no sleeps, returns `None`.

## 6. Smoke-test script
`scripts/telegram_smoketest.py`:
- Loads `.env` via `python-dotenv`.
- Calls `send("EmailTriage smoke test ✓ — " + datetime.now().isoformat(timespec='seconds'))`.
- On success: prints `OK` and exits 0.
- On `TelegramSendError`: prints the error and exits 1.
- On `ValueError` from missing env: prints a friendly hint about `TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID` and exits 2.

## 7. README update
New "Phase 4 — Telegram delivery" section in `README.md`:
1. Pre-reqs — `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` set in `.env` (refer back to Phase 0 §6).
2. Library usage: `send(text)` and `send_digest(chunks)` examples.
3. Failure model — raises `TelegramSendError` after retries; bad tokens fail fast.
4. Smoke-test: `python scripts/telegram_smoketest.py`, expected `OK` output and a real message landing in the chat.
5. Exit codes for the smoketest (0 OK / 1 send failure / 2 config error).

## 8. Manual verification
- `python -m pytest tests/test_telegram_client.py -v` — all green.
- `python -m pytest` — full suite still green (Phase 1/2/3 unaffected).
- `python scripts/telegram_smoketest.py` against the real Telegram chat — confirm message arrives.
- Negative path: temporarily corrupt `TELEGRAM_BOT_TOKEN` to an obvious wrong value, rerun the smoketest, confirm exit 1 with a clear error and no token in the output.

## 9. Commit
- `git add` curated paths:
  - `src/emailtriage/telegram_client.py`
  - `tests/test_telegram_client.py`
  - `scripts/telegram_smoketest.py`
  - `README.md`
  - `specs/roadmap.md`
  - `specs/2026-05-28-phase-4-telegram-delivery/`
- Commit message: `Phase 4: Telegram delivery with surgical retry policy and digest chunk loop`
