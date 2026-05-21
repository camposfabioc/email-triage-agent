# Phase 1 — Gmail fetch: Requirements

## Context
Second slice of work toward the EmailTriage agent described in [../mission.md](../mission.md). Phase 1 of [../roadmap.md](../roadmap.md) adds read-only Gmail access on top of the Phase 0 scaffold. The deliverable is a callable `gmail_client.fetch_unread_last_24h(account)` that returns normalized `Email` records for one Gmail account, plus a one-time OAuth flow that mints a token per account. Although [../mission.md](../mission.md) describes a single-owner inbox, v1 is built with full multi-account support so adding a second mailbox later requires only `.env` edits and one more `gmail_auth.py` run — no `gmail_client.py` refactor.

## Scope

### In scope
- Google Cloud project setup documented in `README.md` (enable Gmail API, create OAuth client of type "Desktop app", **Publish app to Production**, download `credentials.json`)
- `Account` config dataclass with fields: `name`, `credentials_path`, `token_path`
- `load_accounts() -> list[Account]` helper reading `GMAIL_ACCOUNTS`, `GMAIL_CREDENTIALS_PATH`, `GMAIL_TOKEN_DIR`
- `Email` dataclass with fields: `account`, `from_`, `subject`, `snippet`, `body_text`, `received_at`
- `gmail_client.fetch_unread_last_24h(account: Account) -> list[Email]` using the Gmail API with query `is:unread newer_than:1d in:inbox category:primary`
- One-time interactive OAuth flow via `scripts/gmail_auth.py` (mints one token file per account; supports `--account NAME` and bulk mode)
- Manual smoke-test via `scripts/gmail_smoketest.py` that iterates accounts and prints each fetched `Email` to stdout
- Unit tests against mocked Gmail API responses (no live network in CI/`pytest`)
- Patch to Phase 0's `.env.example`: add `GMAIL_ACCOUNTS`, replace `GMAIL_TOKEN_PATH` with `GMAIL_TOKEN_DIR`

### Out of scope (later phases)
- Classification / Ollama integration (Phase 2)
- Digest formatting / per-account sections in the digest (Phase 3)
- Telegram delivery wiring (Phase 4)
- Orchestration in `main.py` (Phase 5)
- Cron scheduling (Phase 6)
- Token-refresh edge cases — revoked refresh token, scope upgrade (Phase 7)
- HTML-to-text fallback when no `text/plain` part exists (deferred; see Key decisions)

## Key decisions
- **Time window**: use Gmail's `newer_than:1d` (server-side, no clock math). Practically equivalent to 24h for a 07:00 cron run; matches `tech-stack.md` verbatim.
- **Query**: `is:unread newer_than:1d in:inbox category:primary` — restrict to the Primary tab so the Promotions, Social, Updates, and Forums tabs are excluded.
- **OAuth scope**: `https://www.googleapis.com/auth/gmail.readonly` only.
- **OAuth consent screen Published to Production**: required so refresh tokens are long-lived. In "Testing" mode Google expires refresh tokens after 7 days, which breaks a daily cron. As the sole developer and sole user on the developer's own Google account(s), no Google verification is required for the `gmail.readonly` restricted scope.
- **OAuth client**: a single Desktop OAuth client (`credentials.json`) is shared across all accounts. Per-account authorization is captured in per-account `token.json` files.
- **OAuth trigger**: dedicated `scripts/gmail_auth.py` the user runs once per account. `gmail_client.py` only loads an existing `token.json` and raises a clear error if missing — the daily run must never open a browser.
- **Accounts registry**: `GMAIL_ACCOUNTS` env (comma-separated, e.g. `personal,work`). Token files live at `<GMAIL_TOKEN_DIR>/<account>.json`.
- **Body parsing**: walk MIME parts, return the first `text/plain` payload (UTF-8 decoded). If absent, `body_text=""` — the classifier still has subject + snippet. No HTML parsing dependency in this phase.
- **`Email.account`**: equals `Account.name` for the fetch call — lets downstream phases attribute messages to a mailbox.
- **`Email.from_`**: raw `From` header verbatim (e.g. `"Alice <alice@example.com>"`); no parsing into name/address split.
- **`Email.received_at`**: timezone-aware `datetime` parsed from the message's `internalDate` (milliseconds since epoch, UTC).
- **Pagination**: handle `nextPageToken` until exhausted. No artificial cap; a typical 24h volume is well under any practical limit.
- **Manual test**: dedicated `scripts/gmail_smoketest.py` mirroring the Phase 0 pattern (`telegram_smoketest.py`, `ollama_smoketest.sh`).
- **Tests**: mock the `googleapiclient` `users().messages()` chain; no live Gmail calls during `pytest`.

## Environment variables
Updates to the Phase 0 `.env.example` (called out as an intentional cross-phase edit):
- **Replace** `GMAIL_TOKEN_PATH` with `GMAIL_TOKEN_DIR` — directory holding one token file per account (`<dir>/<account>.json`)
- **Add** `GMAIL_ACCOUNTS` — comma-separated account names (e.g. `personal,work`); each name becomes a token filename

Unchanged from Phase 0:
- `GMAIL_CREDENTIALS_PATH` — path to the shared OAuth client JSON (`credentials.json`)

## Dependencies
Already pinned in `requirements.txt` from Phase 0:
- `google-api-python-client==2.137.0`
- `google-auth-oauthlib==1.2.1`
- `google-auth-httplib2==0.2.0`

No new dependencies are added.

## References
- Mission and principles: [../mission.md](../mission.md)
- Stack and target layout: [../tech-stack.md](../tech-stack.md)
- Phase ordering: [../roadmap.md](../roadmap.md)
- Phase 0 deliverables: [../2026-05-18-phase-0-bootstrap/](../2026-05-18-phase-0-bootstrap/)
