# Roadmap

Phases are ordered so each one produces something runnable end-to-end before the next adds polish.

## Phase 0 — Bootstrap
- Initialize git repo, `.gitignore`, `requirements.txt`, `.env.example`
- Scaffold package layout per `tech-stack.md`
- Install Ollama (on the RPi for production, optionally on the dev PC), pull `qwen2.5:3b`, verify with a curl call
- Register a Telegram bot, capture `chat_id`, smoke-test sending a message

## Phase 1 — Gmail fetch (read-only)
- Create Google Cloud project, enable Gmail API, download OAuth `credentials.json`
- Implement `gmail_client.fetch_unread_last_24h()` returning a normalized `Email` dataclass (from, subject, snippet, body_text, received_at)
- One-time interactive OAuth flow to mint `token.json`
- Manual test: print fetched emails to stdout

## Phase 2 — Local LLM classification
- Implement `classifier.classify(email) -> {category, summary}` calling Ollama
- Prompt design with the three categories and concrete examples from REQ.md
- Enforce JSON output; retry once on parse failure; fall back to `NOISE` with a flagged summary if both fail
- Unit tests with fixed email fixtures (no live Ollama call — mock the HTTP layer)

## Phase 2.5 — Fetch + classify integration (dryrun)
- `scripts/triage_dryrun.py`: load accounts, fetch unread for each, classify each email, print a per-email block (account, from, subject, category, summary)
- Read-only end-to-end test of Phase 1 + Phase 2 against the real Gmail mailboxes and live Ollama — no formatting, no Telegram
- Surfaces per-account auth or Ollama errors loudly; exits non-zero if any account fails

## Phase 3 — Digest formatting
- Implement `formatter.build_digest(items: list[ClassifiedEmail]) -> list[str]` (pure function, no I/O)
- Group primarily by **account** (input order), then by category in fixed order (ACTION → FYI → NOISE); omit empty categories and empty accounts
- Three-line block per email: sender / subject (or `(sem assunto)`) / `[CATEGORY] summary`
- Header on the first chunk (`EmailTriage — DD/MM/YYYY — N e-mails`); footer on the last chunk (`ACTION: x | FYI: y | NOISE: z`)
- Honor Telegram's 4096-char limit by returning a list of chunks; split at account → category → email boundaries (never mid-email); pathologically long single emails get truncated with `[truncado]` markers

## Phase 4 — Telegram delivery
- Implement `telegram_client.send(text)` and `telegram_client.send_digest(chunks)` using bot token + chat id from env (plain text, no link previews)
- Surgical retry policy (max 3 attempts, exponential 1s/2s/4s): retry on network errors, HTTP 5xx, and HTTP 429 (honor `Retry-After`, capped at 60s). Non-429 4xx fails fast (bad token / wrong chat_id).
- On final failure: raise `TelegramSendError(RuntimeError)`. Phase 5's orchestrator logs and exits non-zero. Bot token never appears in errors/logs.

## Phase 5 — End-to-end orchestration
- Wire `main.py`: fetch → classify (loop) → format → send, callable via `python -m emailtriage.main`
- Per-account failure is non-fatal: surviving accounts still produce a digest; failed accounts surface in a separate "EmailTriage — failed accounts: …" Telegram message after the digest
- Empty-day heartbeat: even with zero classified emails, send `build_digest([])` so the chat gets a daily "0 e-mails" liveness signal
- Structured logging: JSON-lines to stdout, one event per stage boundary (`run_started`, `account_fetch_ok`, `digest_sent`, …), all correlated by a per-run `run_id` (UUID4)
- Top-level failure alert: any uncaught exception (or `TelegramSendError` from the digest send) triggers a short `EmailTriage failed: <stage> — <ExceptionType>: <msg>` message. If the alert itself fails, the failure is logged and `main` still exits non-zero — never crash twice
- Exit codes: `0` success, `1` partial or send failure, `2` config error (no Telegram contact)

## Phase 5.5 — Interactive Telegram replies
- Add stable `#N` numbering to each digest email block (global, 1..N across accounts)
- After a non-empty digest send, persist `state/last_digest.json` mapping each `#N` to `(kind, account, message_id|uid, sender, subject)`
- Escalate Gmail scope from `gmail.readonly` to `gmail.modify`; add `trash()` and `mark_read()` helpers
- Add IMAP `trash()` (UID MOVE, fallback COPY + STORE \Deleted + EXPUNGE) and `mark_read()` (UID STORE +FLAGS \Seen); resolve Trash folder per provider with sensible defaults overridable via `trash_folder` in the per-account secret JSON
- Preserve IMAP UID through the fetch path (UID SEARCH/FETCH); extend `Email` with `gmail_id` and `uid` (exactly one set per email)
- Add `telegram_client.get_updates(offset)` (short poll, message-only allowed_updates)
- New module `python -m emailtriage.replies`: loads state, polls getUpdates, filters to configured `TELEGRAM_CHAT_ID`, calls Ollama with a strict JSON schema (`actions: [{ids, op: trash|read}]`), dispatches per-id, acknowledges with `✅`/`⚠️` summary; persists Telegram offset
- Stale-state guard: refuse to act if `last_digest.json` is older than 48h
- Second cron entry (Phase 6 will wire it): `*/5 7-22 * * * scripts/run_replies.sh`

## Phase 6 — Scheduling & RPi deployment
- Deploy the repo to the Raspberry Pi 5 (8 GB), **Raspberry Pi OS Lite 64-bit**, **SD card boot today** (NVMe migration documented for when the drive arrives); install Python 3.11+, Ollama (systemd service), pull `qwen2.5:3b`
- System timezone `Europe/Amsterdam` (cron's `0 7 * * *` interpreted in local CET/CEST; DST handled by the OS)
- `scripts/run_cron.sh` wrapper: loads `.env`, activates venv, runs `python -m emailtriage.main`, redirects to `~/.local/state/emailtriage/run.log` (overridable via `EMAILTRIAGE_LOG`)
- `scripts/run_replies.sh` wrapper (same shape, runs `python -m emailtriage.replies`) — wires the Phase 5.5 reply-handler cron entry deferred from that phase
- Two cron entries on the Pi: `0 7 * * * run_cron.sh` (digest) and `*/5 7-22 * * * run_replies.sh` (replies)
- `deploy/logrotate.emailtriage` config (daily, keep 14, compress, `copytruncate`); installed once into `/etc/logrotate.d/` with paths substituted
- Verify with a one-off `* * * * *` test entry, then revert to 07:00
- README "Deployment" section documenting the Pi setup end-to-end, including: first-boot SSH enablement (no GUI on Lite), secrets transfer via `scp`, SD→NVMe migration via `rpi-clone`, and reboot/power-loss behavior (no catch-up — silence at 07:00 is the alert; daily heartbeat from Phase 5 is the liveness signal)

## Phase 7 — Hardening (post-MVP)
- Token refresh edge cases (re-auth flow when refresh token revoked)
- Model swap: try alternative Ollama models that fit the RPi 5 / 8 GB budget (e.g. `qwen2.5:7b` q4, `llama3.2:3b`, `phi3.5:mini`), compare classification accuracy on a hand-labeled set of 50 emails
- Optional: persist run history (SQLite) for later review and accuracy tuning
- Optional: include sender domain heuristics as a pre-filter to reduce LLM calls on obvious NOISE

## Explicitly deferred
- Per-email Telegram messages
- Gmail labels / archive automation
- Multi-account support
- Web UI / dashboard
