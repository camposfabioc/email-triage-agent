# Phase 4 — Telegram delivery: Requirements

## Context
Sixth slice of work toward the EmailTriage agent described in [../mission.md](../mission.md). Phase 4 of [../roadmap.md](../roadmap.md) closes the output side of the pipeline: it takes the chunk list produced by Phase 3's `build_digest()` and delivers it to the configured Telegram chat via Telegram's Bot API.

Phase 4 is a thin, well-tested HTTP client module. It does not fetch Gmail, classify, or format. The daily wiring (`main.py`: fetch → classify → format → send) lands in Phase 5.

## Scope

### In scope
- `telegram_client.send(text: str, *, config: TelegramConfig | None = None) -> None` — sends a single Telegram message via `https://api.telegram.org/bot<token>/sendMessage`. Returns nothing on success; raises `TelegramSendError` on final failure.
- `telegram_client.send_digest(chunks: list[str], *, config: TelegramConfig | None = None) -> None` — iterates `chunks` and calls `send` for each, with a ~250 ms pause between consecutive sends. Raises `TelegramSendError` if any chunk's send fails after retries.
- `TelegramConfig(bot_token: str, chat_id: str)` dataclass + private `_load_config()` reading `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` from env. Same injectable-config pattern as Phase 2's classifier.
- `TelegramSendError(RuntimeError)` exception type for final-failure surfacing.
- Retry-with-backoff for transient errors (max 3 attempts including the initial one):
  - Retried: `httpx.HTTPError` (network, timeout, etc.), HTTP 5xx, HTTP 429.
  - Backoff: exponential `1s → 2s → 4s`. On HTTP 429, prefer Telegram's `Retry-After` response header / `parameters.retry_after` JSON field if present and ≤ 60 s; otherwise fall back to the exponential schedule.
  - Not retried: HTTP 4xx other than 429 (bad token, invalid chat_id, message too long). Raises `TelegramSendError` immediately with a short, redacted reason — `bot_token` never logged.
- Plain-text delivery: no `parse_mode`, `disable_web_page_preview=True` so URLs in summaries don't blow up the message with large link previews.
- Unit tests with a mocked HTTP layer covering: success, retry on 5xx then succeed, retry on network error then succeed, retry on 429 honoring `Retry-After`, permanent failure on 4xx-not-429, exhaust-retries failure, multi-chunk `send_digest` success, `send_digest` failure on chunk 2 raises and stops (chunks 3+ not sent).
- Manual smoke-test script `scripts/telegram_smoketest.py` that sends one fixed message to the configured chat, then exits 0 on success / 1 on failure. Mirrors `scripts/classifier_smoketest.py`.
- README "Phase 4 — Telegram delivery" subsection.

### Out of scope (later phases)
- `main.py` orchestration / fetch → classify → format → send wiring (Phase 5)
- Structured logging of stage durations (Phase 5)
- Cron / RPi deployment wrapper (Phase 6)
- Token-refresh edge cases on the Telegram side — bot tokens don't expire (Phase 7 if ever)
- Persisting sent digests (Phase 7)
- MarkdownV2 / HTML formatting, inline buttons, replies (explicitly deferred per [../mission.md](../mission.md))

## Key decisions

- **Two-function API**: `send(text)` for one-shot messages (Phase 5 will use it for the error-alert path: "EmailTriage failed: …") and `send_digest(chunks)` for the happy-path digest. `send_digest` is a tiny loop over `send` with inter-chunk pacing — no duplication of retry logic.
- **Inter-chunk pacing**: 250 ms between consecutive `send` calls inside `send_digest`. Well under Telegram's per-chat soft limit (~1 msg/sec sustained, 30 msg/sec burst) so the daily digest of 1–3 chunks never trips rate limiting in practice. Constant lives in the module (`_INTER_CHUNK_SLEEP_S = 0.25`) — no env var.
- **Retry policy — surgical not blanket**: only retry failures that can recover. Bad tokens / wrong chat_ids fail on the first response and surface immediately. Network blips, Telegram-side 5xx, and 429 rate limits are retried with exponential backoff `1s → 2s → 4s`. Max 3 attempts total (initial + 2 retries) to bound total wall-time at ≤ ~7 s per chunk.
- **`Retry-After` honored on 429**: Telegram returns `Retry-After` (HTTP header) and/or `parameters.retry_after` (JSON body) when rate-limiting. Use whichever is present; cap at 60 s to bound the daily run's worst case. If both are absent, fall back to the exponential schedule.
- **`TelegramSendError(RuntimeError)`**: library raises, orchestrator decides. Phase 5 will catch this, log, and exit non-zero. Keeps `telegram_client` testable in isolation and avoids the library calling `sys.exit`.
- **Token redaction**: error messages and log lines never include the bot token, even as a substring. Construct error strings from the response status + a truncated body excerpt; never interpolate the URL (which contains the token).
- **No module-level env reads**: `_load_config()` is called from inside `send`/`send_digest` when `config` is not injected. Matches the Phase 1/2 pattern.
- **Plain text only**: no `parse_mode`. Phase 3 emits plain text. Brackets, pipes, dashes, and `@`-mentions are safe; no escaping concerns. `disable_web_page_preview=True` prevents URL previews from making each message visually huge.
- **HTTP client**: `httpx.Client` with `timeout=30.0` (already pinned in `requirements.txt`). Synchronous; one connection per call is fine for a once-daily 1–3-chunk send.
- **Time / sleep injection for tests**: the retry loop uses `time.sleep`; tests monkeypatch it to be a no-op so the suite stays fast. Same for `_INTER_CHUNK_SLEEP_S` inside `send_digest`.
- **No new dependencies**.

## Environment variables
Already in [../../.env.example](../../.env.example) from Phase 0:
- `TELEGRAM_BOT_TOKEN` — from BotFather. **Secret.**
- `TELEGRAM_CHAT_ID` — the owner's chat id (string; Telegram chat ids can be negative for groups, but here it's the single private chat).

Both are required at call time; missing/empty values raise `ValueError` from `_load_config()` before any HTTP attempt.

## Dependencies
- `httpx==0.27.2` — already pinned in [../../requirements.txt](../../requirements.txt) since Phase 0.
- No new dependencies.

## API endpoint
- `POST https://api.telegram.org/bot<token>/sendMessage`
- JSON body: `{"chat_id": "<chat_id>", "text": "<chunk>", "disable_web_page_preview": true}`
- Telegram-side hard limit: 4096 chars per message. Phase 3's formatter already guarantees this; Phase 4 trusts that contract and does not re-validate.

## References
- Mission and principles (single owner, single chat, fail loud): [../mission.md](../mission.md)
- Stack and deployment target: [../tech-stack.md](../tech-stack.md)
- Phase ordering: [../roadmap.md](../roadmap.md)
- Phase 3 (chunks contract, ≤ 4096 chars): [../2026-05-28-phase-3-digest-formatting/](../2026-05-28-phase-3-digest-formatting/)
- Phase 2 (config-injection + custom-exception pattern): [../2026-05-27-phase-2-llm-classification/](../2026-05-27-phase-2-llm-classification/)
