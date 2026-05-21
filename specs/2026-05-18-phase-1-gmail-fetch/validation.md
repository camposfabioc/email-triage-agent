# Phase 1 — Gmail fetch: Validation

Phase 1 is mergeable when **every** check below passes.

## Secrets hygiene
- [ ] `git ls-files | grep -E '(credentials\.json$|tokens/.*\.json$)'` returns nothing
- [ ] `.gitignore` excludes `credentials.json` and the token directory used by `GMAIL_TOKEN_DIR` (e.g. `secrets/`)

## Code surface
- [ ] `src/emailtriage/gmail_client.py` exports `Account`, `Email`, `load_accounts`, `fetch_unread_last_24h`
- [ ] `Account` has exactly the fields `name`, `credentials_path`, `token_path`
- [ ] `Email` has exactly the fields `account`, `from_`, `subject`, `snippet`, `body_text`, `received_at` with the documented types
- [ ] `load_accounts()` is annotated `-> list[Account]` and returns one `Account` per entry in `GMAIL_ACCOUNTS`
- [ ] `fetch_unread_last_24h` is annotated `(account: Account) -> list[Email]`
- [ ] Returned `Email` objects carry `account == account.name`
- [ ] The Gmail query string used is exactly `is:unread newer_than:1d in:inbox category:primary`
- [ ] The OAuth scope used is exactly `https://www.googleapis.com/auth/gmail.readonly`
- [ ] `gmail_client.py` does **not** call `InstalledAppFlow` — the daily code path is non-interactive
- [ ] `gmail_client.py` reads no env vars at module scope; all config flows through `Account`

## OAuth bootstrap (user-run)
- [ ] Google Cloud OAuth consent screen status is **In production** (documented in README + visible in the Google Cloud console)
- [ ] `credentials.json` exists at `GMAIL_CREDENTIALS_PATH`
- [ ] `GMAIL_ACCOUNTS`, `GMAIL_TOKEN_DIR`, `GMAIL_CREDENTIALS_PATH` are all set in `.env`
- [ ] `python scripts/gmail_auth.py` with no flag completes for every account in `GMAIL_ACCOUNTS` and writes `<GMAIL_TOKEN_DIR>/<name>.json` for each
- [ ] `python scripts/gmail_auth.py --account <name>` rewrites only that account's token file
- [ ] Re-running `gmail_auth.py` overwrites the relevant token files without error

## Manual fetch
- [ ] `python scripts/gmail_smoketest.py` exits 0 when all accounts authenticate
- [ ] Output contains one `=== account: <name> ===` section per account in `GMAIL_ACCOUNTS`
- [ ] Each section starts with `Fetched N emails` for some integer N ≥ 0
- [ ] If N > 0, each block shows `received_at`, `from_`, `subject`, and `snippet`
- [ ] Spot-check: at least one printed email per account matches an unread message in that mailbox from the last 24h
- [ ] When an account's token file is absent, the script reports the failure for that account, continues with the rest, and exits non-zero at the end with a message pointing at `scripts/gmail_auth.py --account <name>`

## Unit tests
- [ ] `.venv/bin/pytest -q` exits 0
- [ ] `tests/test_gmail_client.py` covers:
  - `load_accounts()` parsing (multi-name with whitespace, error on missing/empty `GMAIL_ACCOUNTS`)
  - empty result, plain-text email, HTML-only email (→ `body_text == ""`), multipart (plain preferred), pagination, missing Subject header
  - `Email.account` equals the requesting `Account.name`
- [ ] No test performs a live Gmail API call (verify via `grep -R "build(" tests/` returning only mocked references)

## Documentation
- [ ] `README.md` has a "Phase 1 — Gmail" section covering: Google Cloud project, enable Gmail API, OAuth consent (External) + **Publish to Production** (with the 7-day-Testing rationale), Desktop OAuth client (shared across accounts), `GMAIL_ACCOUNTS` / `GMAIL_TOKEN_DIR` configuration, `gmail_auth.py`, `gmail_smoketest.py`, and "adding a new account later"
- [ ] A reader who completed Phase 0 from the README alone can complete Phase 1 from the README alone, for one or more accounts

## Sign-off
When all boxes are checked, Phase 1 is done. Move to Phase 2 (Local LLM classification).
