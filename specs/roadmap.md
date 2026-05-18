# Roadmap

Phases are ordered so each one produces something runnable end-to-end before the next adds polish.

## Phase 0 — Bootstrap
- Initialize git repo, `.gitignore`, `requirements.txt`, `.env.example`
- Scaffold package layout per `tech-stack.md`
- Install Ollama, pull `qwen3.5:9b`, verify with a curl call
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

## Phase 3 — Digest formatting
- Implement `formatter.build_digest(classified_emails) -> str`
- Group by category in fixed order (ACTION → FYI → NOISE)
- Each line: `[CATEGORY] - [SUMMARY]`
- Header: date + total count; footer: per-category counts
- Handle the 4096-char Telegram message limit by splitting at category boundaries

## Phase 4 — Telegram delivery
- Implement `telegram_client.send(text)` using bot token + chat id from env
- On HTTP failure: retry with backoff (max 3); on final failure: write to log and exit non-zero

## Phase 5 — End-to-end orchestration
- Wire `main.py`: fetch → classify (loop) → format → send
- Structured logging (stage, count, duration)
- Error path: any uncaught exception sends a short "EmailTriage failed: <reason>" Telegram message, then exits non-zero

## Phase 6 — Scheduling
- `scripts/run_cron.sh` wrapper: loads `.env`, activates venv, runs `python -m emailtriage.main`, redirects to log
- Cron entry: `0 7 * * * /path/to/scripts/run_cron.sh`
- Verify with a one-off `* * * * *` test entry, then revert to 07:00

## Phase 7 — Hardening (post-MVP)
- Token refresh edge cases (re-auth flow when refresh token revoked)
- Model swap: try alternative Ollama models, compare classification accuracy on a hand-labeled set of 50 emails
- Optional: persist run history (SQLite) for later review and accuracy tuning
- Optional: include sender domain heuristics as a pre-filter to reduce LLM calls on obvious NOISE

## Explicitly deferred
- Per-email Telegram messages
- Gmail labels / archive automation
- Multi-account support
- Web UI / dashboard
