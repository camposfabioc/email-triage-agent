# Phase 1 — Gmail fetch: Plan

Numbered task groups, executed in order. Each group ends in a verifiable state.

## 1. Google Cloud project (user-run, documented in README)
- Create a Google Cloud project (or reuse an existing one)
- Enable the **Gmail API**
- Configure the OAuth consent screen as **External**, add the owner's Gmail as a test user during setup
- Create OAuth client credentials of type **Desktop app**, download as `credentials.json`
- **Publish app to Production** (consent screen → "Publish app"). Required so refresh tokens are long-lived; no Google verification needed for the solo developer/user on their own account(s).
- Place `credentials.json` at the path referenced by `GMAIL_CREDENTIALS_PATH` (default `./credentials.json`). The same `credentials.json` is shared by all accounts.

## 2. Account configuration
In `src/emailtriage/gmail_client.py`:
- `@dataclass(frozen=True) class Account:` with fields
  - `name: str` — short identifier (e.g. `personal`)
  - `credentials_path: Path` — shared OAuth client JSON
  - `token_path: Path` — per-account token file `<GMAIL_TOKEN_DIR>/<name>.json`
- `def load_accounts() -> list[Account]:`
  - Parses `GMAIL_ACCOUNTS` (comma-separated, whitespace-trimmed)
  - Reads `GMAIL_CREDENTIALS_PATH` and `GMAIL_TOKEN_DIR`
  - Raises `ValueError` with a clear message if any of the three env vars is missing or `GMAIL_ACCOUNTS` is empty

## 3. `Email` dataclass
- `@dataclass(frozen=True) class Email:` with fields
  - `account: str` — equals `Account.name` of the source mailbox
  - `from_: str` — raw `From` header
  - `subject: str` — raw `Subject` header (empty string if missing)
  - `snippet: str` — Gmail-provided snippet
  - `body_text: str` — first `text/plain` part decoded as UTF-8, or `""` if none
  - `received_at: datetime` — UTC, tz-aware, parsed from `internalDate`

## 4. OAuth helpers (internal)
In `gmail_client.py`:
- `_load_credentials(account: Account) -> Credentials` — reads `account.token_path`, refreshes if expired with a refresh token, raises `FileNotFoundError` with a clear "run `scripts/gmail_auth.py --account <name>` first" message if the token file is missing
- `_build_service(account: Account)` — returns a `googleapiclient.discovery.build("gmail", "v1", credentials=...)` instance
- No module-level env reads; all configuration flows through `Account` arguments

## 5. `fetch_unread_last_24h(account)`
- `def fetch_unread_last_24h(account: Account) -> list[Email]:`
- Query string: `is:unread newer_than:1d in:inbox category:primary`
- Use `users().messages().list(userId="me", q=QUERY)`; loop on `nextPageToken` until exhausted
- For each message id, call `users().messages().get(userId="me", id=..., format="full")`
- Helper `_to_email(payload: dict, account_name: str) -> Email`:
  - Extract `From`, `Subject` from `payload["payload"]["headers"]`
  - Walk `payload["payload"]` (recursive) and return the first part with `mimeType == "text/plain"`; base64url-decode its `body.data`
  - `received_at = datetime.fromtimestamp(int(payload["internalDate"]) / 1000, tz=timezone.utc)`
  - Tag with `account=account_name`

## 6. OAuth auth script
- `scripts/gmail_auth.py`:
  - `argparse` flag `--account NAME` (optional)
  - Loads `.env` via `python-dotenv`, then `load_accounts()`
  - With `--account`: authorize only that account (error if name not in `GMAIL_ACCOUNTS`)
  - Without `--account`: iterate every account and authorize each in turn — prints a clear banner before each browser launch so the user knows which Google account to sign in with
  - For each account: `InstalledAppFlow.from_client_secrets_file(account.credentials_path, scopes=[GMAIL_READONLY]).run_local_server(port=0)`
  - Ensures `GMAIL_TOKEN_DIR` exists; writes credentials JSON to `account.token_path`
  - Prints `Wrote token for <name> to <path>`

## 7. Manual smoke-test script
- `scripts/gmail_smoketest.py`:
  - Loads `.env`, calls `load_accounts()`
  - For each account: prints `=== account: <name> ===`, calls `fetch_unread_last_24h(account)`, prints `Fetched N emails`, then per email:
    `--- <received_at iso> | <from_>`, `Subject: <subject>`, `Snippet: <snippet>`, blank line
  - On per-account auth failure: print a clear error block but continue to the remaining accounts; exit non-zero at the end if any account failed

## 8. Unit tests (mocked)
In `tests/test_gmail_client.py`:
- `load_accounts()` tests:
  - Parses `GMAIL_ACCOUNTS=personal, work` (with whitespace) into two `Account` entries, token paths `<dir>/personal.json` and `<dir>/work.json`
  - Raises `ValueError` when `GMAIL_ACCOUNTS` is missing or empty
- Fetch tests — monkeypatch `_build_service` to return a fake service whose `users().messages().list().execute()` and `.get().execute()` return canned dicts; assert each returned `Email` has `account == account.name`. Cases:
  - Empty result set → returns `[]`
  - Single plain-text email → fields populated correctly, `body_text` decoded
  - HTML-only email → `body_text == ""`, other fields still populated
  - Multipart with both plain and HTML → returns the plain part
  - Pagination (two pages via `nextPageToken`) → both pages' messages returned in order
  - Missing `Subject` header → `subject == ""`

## 9. README updates
Add a "Phase 1 — Gmail" section to `README.md` covering:
1. Google Cloud project + Gmail API enable
2. OAuth consent screen (External) + **Publish to Production** (call out the 7-day Testing-mode refresh-token expiry as the reason)
3. Create Desktop OAuth client; download `credentials.json` (shared across accounts)
4. Fill `GMAIL_ACCOUNTS`, `GMAIL_CREDENTIALS_PATH`, `GMAIL_TOKEN_DIR` in `.env`
5. `python scripts/gmail_auth.py` (one-time per account; browser opens once per name)
6. `python scripts/gmail_smoketest.py` to verify
7. **Adding a new account later**: append name to `GMAIL_ACCOUNTS`, run `python scripts/gmail_auth.py --account NAME`

## 10. Phase 0 `.env.example` patch
Cross-phase edit (intentional):
- Remove `GMAIL_TOKEN_PATH`
- Add `GMAIL_TOKEN_DIR=./secrets/tokens`
- Add `GMAIL_ACCOUNTS=personal` (single-account default; users append to enable more)
- Each new key carries a short inline comment

## 11. Commit
- `git add` only curated paths (no `credentials.json`, no `secrets/tokens/*.json`)
- `.gitignore`: ensure `secrets/` (or the configured `GMAIL_TOKEN_DIR`) and `credentials.json` are excluded
- Commit message: `Phase 1: Gmail read-only fetch + multi-account OAuth`
