# Setup guide

Step-by-step installation and configuration for local development. For the
architecture see the [README](../README.md); for running on a Raspberry Pi see
[runbook.md](runbook.md).

> Headings still carry the original build-phase numbers (Phase 0, 1, 1.5 …). They
> map to [`specs/`](../specs/README.md), which records how each phase was specified
> and validated.

## Phase 0 — Local setup

### 1. Clone & enter
```bash
git clone https://github.com/camposfabioc/email-triage-agent.git EmailTriage
cd EmailTriage
```

### 2. Create venv & install dependencies
```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt   # pinned runtime + dev tools
pip install -e . --no-deps
```

### 3. Configure environment
```bash
cp .env.example .env
# edit .env (Ollama defaults are fine for local; fill Telegram + Gmail paths as you complete the steps below)
```

### 4. Ollama (local LLM)
Install (Linux):
```bash
curl -fsSL https://ollama.com/install.sh | sh
```
Pull the model and smoke-test:
```bash
ollama pull qwen2.5:3b
bash scripts/ollama_smoketest.sh
```
Expect a JSON response containing `"done":true`.

### 5. Google Cloud OAuth (Gmail)
See **Phase 1 — Gmail** below. For Phase 0, no Gmail setup is required.

### 6. Telegram bot
1. In Telegram, open chat with `@BotFather` → `/newbot` → follow prompts → copy the bot token
2. From your Telegram account, send the new bot any message (e.g. `/start`)
3. Get your chat id:
   ```bash
   curl -s "https://api.telegram.org/bot<YOUR_TOKEN>/getUpdates" | python -m json.tool
   ```
   Find `"chat":{"id": ...}` — that integer is your `TELEGRAM_CHAT_ID`.
4. Fill `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` in `.env`
5. Smoke-test:
   ```bash
   python scripts/telegram_smoketest.py
   ```
   You should receive `EmailTriage bootstrap OK` in the configured chat.

### 7. Run tests
```bash
pytest -q
```

## Phase 1 — Gmail (read-only, multi-account)

### 1. Google Cloud project
1. Create a Google Cloud project (or reuse one)
2. Enable the **Gmail API**
3. Configure the OAuth consent screen as **External**, add your own Gmail as a test user during setup
4. Create OAuth credentials of type **Desktop app**, download as `credentials.json` into the project root
5. **Publish app to Production** (consent screen → "Publish app")

> Publishing is required because Google expires refresh tokens after **7 days** while the app is in Testing — a daily cron would break weekly. As the sole developer and sole user on your own Google account(s), no Google verification is required for the `gmail.readonly` scope.

The same `credentials.json` is shared across all accounts.

### 2. Configure accounts in `.env`
```bash
GMAIL_CREDENTIALS_PATH=./credentials.json
GMAIL_ACCOUNTS=personal             # comma-separated, e.g. "personal,work"
GMAIL_TOKEN_DIR=./secrets/tokens    # per-account tokens go here
```

### 3. Authorize each account (one-time)
```bash
python scripts/gmail_auth.py
```
A browser opens **once per account** listed in `GMAIL_ACCOUNTS`. Sign in with the Google account matching the name printed in the banner. Tokens are written to `<GMAIL_TOKEN_DIR>/<name>.json`.

To re-authorize a single account:
```bash
python scripts/gmail_auth.py --account personal
```

### 4. Verify the fetch
```bash
python scripts/gmail_smoketest.py
```
You should see one `=== account: <name> ===` section per account, each beginning with `Fetched N emails` followed by per-email blocks.

### Adding a new account later
1. Append the new name to `GMAIL_ACCOUNTS` in `.env`
2. `python scripts/gmail_auth.py --account <new-name>`

## Phase 1.5 — IMAP accounts (Yahoo, iCloud, Fastmail, …)

Yahoo doesn't offer the same free OAuth flow as Gmail for personal inbox reads, so non-Gmail accounts are pulled over IMAP with an **app password**. Same `Email` shape, same classifier, same digest — only the fetch path differs.

### 1. Generate a Yahoo app password
1. Sign in at <https://login.yahoo.com> → **Account Security**
2. Enable two-step verification if not already on
3. Click **Generate app password** → name it `EmailTriage` → copy the 16-char password (you won't see it again)

(Other providers: iCloud → appleid.apple.com → Sign-in and Security → App-Specific Passwords. Fastmail → Settings → Privacy & Security → New app password.)

### 2. Configure accounts in `.env`
```bash
IMAP_ACCOUNTS=yahoo                 # comma-separated, e.g. "yahoo,icloud"
IMAP_SECRETS_DIR=./secrets/imap
```

### 3. Drop a per-account secrets file
`secrets/imap/yahoo.json`:
```json
{
  "email": "you@yahoo.com",
  "app_password": "xxxxxxxxxxxxxxxx",
  "host": "imap.mail.yahoo.com"
}
```

Optional fields: `"port"` (default `993`), `"mailbox"` (default `"INBOX"`).

Common hosts: Yahoo → `imap.mail.yahoo.com`; iCloud → `imap.mail.me.com`; Fastmail → `imap.fastmail.com`.

The whole `secrets/` directory is gitignored.

### 4. Verify the fetch
```bash
python scripts/imap_smoketest.py
```

One `=== <name> (<email> @ <host>) ===` block per account, followed by `Fetched N unread in last 24h` and up to 5 sample rows.

### Notes
- Read-only: the IMAP mailbox is opened with `readonly=True`, so the unread flag is never cleared and nothing is moved/deleted.
- Yahoo IMAP can take a few seconds to respond on the first call after idle — that's normal.
- Per-account isolation in Phase 5 applies equally: a Yahoo auth failure won't stop the Gmail accounts from producing a digest.

## Phase 2 — Classification (local LLM)

Classifies each fetched email as `ACTION` / `FYI` / `NOISE` with a one-sentence Brazilian-Portuguese summary, via a local Ollama server.

### 1. Prerequisite — Ollama running
Make sure Ollama is installed (see Phase 0 step 4) and the model is pulled:
```bash
ollama pull qwen2.5:3b
```

The model is configurable via `OLLAMA_MODEL` in `.env` (default `qwen2.5:3b`, sized for the production Raspberry Pi 5 / 8 GB target). On a more capable dev box you can try `qwen2.5:7b` without code changes.

### 2. Smoke-test the classifier
```bash
python scripts/classifier_smoketest.py
```
Three synthetic emails (one flight change, one purchase confirmation, one newsletter) are classified and printed. Exit 0 means every call returned a `Classification`; category accuracy is spot-checked but not asserted at this stage.

### 3. Library usage
```python
from emailtriage.classifier import classify
from emailtriage.gmail_client import fetch_unread_last_24h, load_accounts

for account in load_accounts():
    for email in fetch_unread_last_24h(account):
        result = classify(email)
        print(result.category, "-", result.summary)
```

Phase 2 stops at the library level. The orchestrator that wires `fetch → classify → format → send` lands in Phase 5.

## Phase 2.5 — Dryrun integration

End-to-end manual check that combines Phase 1 (Gmail fetch) and Phase 2 (classify) without formatting or Telegram delivery.

### Pre-reqs
- Phase 1 tokens minted for every account in `GMAIL_ACCOUNTS`
- Ollama running and the configured `OLLAMA_MODEL` pulled (default `qwen2.5:3b`)

### Run
```bash
python scripts/triage_dryrun.py
```

For each configured account you'll see:
```
=== account: <name> ===
Fetched N emails
--- <iso timestamp> | account=<name> | from=<...>
Subject : ...
Category: ACTION | FYI | NOISE
Summary : <1 sentence in pt-BR>
...
<name>: N emails classified
```

The script ends with `Done. <ok>/<total> accounts succeeded.`

### Exit codes
- `0` — every account fetched and classified without raising
- `1` — at least one account failed (auth, fetch, or unexpected error). Other accounts still ran.
- `2` — configuration error (missing required env vars)

> Note: a stopped/unreachable Ollama is **not** a hard failure here — Phase 2's `classify()` falls back to `NOISE / [não classificado] <subject>` per email, so the script still exits 0 but every summary will carry the `[não classificado]` flag. That's an easy visual signal that the model wasn't reachable.

This is a debug utility. The production daily pipeline lands in Phase 5.

## Phase 3 — Digest formatting

Pure function that turns classified emails into the plain-text digest Phase 4 will deliver over Telegram. No I/O, no env, no network.

### Signature

```python
from emailtriage.formatter import build_digest, ClassifiedEmail

chunks: list[str] = build_digest(items, today=None)  # today defaults to date.today()
```

`items` is a `list[ClassifiedEmail]`, where each `ClassifiedEmail` bundles the originating `account`, the Phase 1 `Email`, and the Phase 2 `Classification`.

### Output shape

- First chunk starts with `EmailTriage — DD/MM/YYYY — N e-mails`, a blank line, then the per-category counts `ACTION: x | FYI: y | NOISE: z`.
- Grouping is primary by **account** (input order preserved), secondary by **category** in fixed order `ACTION → FYI → NOISE`. Empty categories and empty accounts are omitted.
- Each account section opens with a bold `=== account: <name> ===` header (HTML `<b>` tags — Telegram parses them via `parse_mode=HTML`), followed by a blank line, then the email blocks.
- Each email renders as three lines: `Sender: <from>` / `Subject: <subject or (sem assunto)>` / `[CATEGORY] summary`. Sender, subject and summary are HTML-escaped.
- Return value is always a non-empty `list[str]`; each element ≤ 4096 chars (Telegram's per-message hard limit). Splits happen only at account or email boundaries. Pathologically long single emails get truncated with `[truncado]` markers; the sender line is preserved when possible.

Example (single chunk, trimmed):

```
EmailTriage — 28/05/2026 — 4 e-mails

ACTION: 2 | FYI: 1 | NOISE: 1

<b>=== account: personal ===</b>

Sender: joao@exemplo.com
Subject: Jantar sexta
[ACTION] Confirme presença no jantar de sexta.

Sender: loja@x.com
Subject: Pedido #1234 enviado
[FYI] Seu pedido foi despachado e chega em 3 dias.

<b>=== account: work ===</b>

Sender: chefe@empresa.com
Subject: Revisar proposta
[ACTION] Revisar proposta enviada e responder até amanhã.

Sender: newsletter@empresa.com
Subject: Boletim semanal
[NOISE] Boletim semanal da empresa; sem ação necessária.
```

### Tests

```bash
python -m pytest tests/test_formatter.py -v
```

## Phase 4 — Telegram delivery

HTML-mode delivery to the single configured chat via Telegram's Bot API. Sent with `parse_mode=HTML` (so the formatter's `<b>=== account ===</b>` headers render bold); link previews disabled. The formatter HTML-escapes all user content (sender, subject, summary), so no `<`/`>`/`&` from email content can break parsing.

### Pre-reqs

`TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` set in `.env` (see Phase 0 §6).

### Library usage

```python
from emailtriage.telegram_client import send, send_digest, TelegramSendError

# One message — used by Phase 5 for the failure-alert path
send("EmailTriage failed: <reason>")

# Full digest (chunks come from formatter.build_digest)
send_digest(chunks)
```

Both raise `TelegramSendError` on final failure. `send_digest` stops at the first failing chunk; later chunks are not attempted.

### Failure model

- Retried (max 3 attempts, exponential 1s/2s/4s): network errors, HTTP 5xx, HTTP 429 (honors `Retry-After` / `parameters.retry_after`, capped at 60 s).
- Fails fast (no retry): HTTP 4xx other than 429 — typically a bad bot token, wrong chat_id, or oversized message.
- The bot token never appears in raised errors or log records.

### Smoke-test

```bash
python scripts/telegram_smoketest.py
```

Sends one timestamped message to the configured chat. Exit codes:

- `0` — message delivered (`OK` printed).
- `1` — send failed after retries (or fast-failed on 4xx).
- `2` — config error (missing `TELEGRAM_BOT_TOKEN` or `TELEGRAM_CHAT_ID`).

### Tests

```bash
python -m pytest tests/test_telegram_client.py -v
```

## Phase 5 — End-to-end orchestration

Single command that runs the daily pipeline end-to-end: load accounts → fetch unread → classify → format → send.

### Run

```bash
python -m emailtriage.main
```

This is the entrypoint cron will invoke (Phase 6). Running it manually doubles as the smoke test — a real digest lands in the configured Telegram chat.

### Pre-reqs

Every prior phase's env vars must be present in `.env`:
- `GMAIL_CREDENTIALS_PATH`, `GMAIL_ACCOUNTS`, `GMAIL_TOKEN_DIR` (Phase 1) — tokens minted for each account
- `OLLAMA_BASE_URL`, `OLLAMA_MODEL` (Phase 2) — Ollama running and the model pulled
- `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` (Phase 0 / Phase 4)

### Exit codes

- `0` — digest sent, every account succeeded.
- `1` — partial or send failure. Either one or more accounts failed (a digest covering the survivors was still delivered, followed by a second message listing the failed accounts), **or** the digest send itself failed after retries (a short alert message was sent in its place).
- `2` — config error (`load_accounts` raised `ValueError`). No Telegram message is sent in this case, since the missing config may include the Telegram credentials themselves.

### Failure model

- **Per-account isolation**: a fetch or classify error on one account never blocks the others. Failed accounts are recorded and surfaced via a separate `EmailTriage — failed accounts: …` Telegram message after the digest.
- **Top-level alert**: any uncaught exception (or `TelegramSendError` from the digest send) triggers a short `EmailTriage failed: <stage> — <ExceptionType>: <msg>` message.
- **Never crash twice**: if sending the alert itself fails, that failure is logged but does not raise — `main` still returns the appropriate exit code.
- **Empty-day heartbeat**: on quiet days (zero classified emails across all accounts) the digest still goes out as a one-chunk `EmailTriage — DD/MM/YYYY — 0 e-mails` message. Silence in the chat at 07:00 means something is wrong with the run itself.

### Logging

JSON-lines on stdout, one event per stage boundary, all sharing one `run_id` per invocation:

```bash
python -m emailtriage.main | jq -r '"\(.event)\t\(.run_id // "-")"'
```

Stage events include `run_started`, `accounts_loaded`, `account_fetch_ok` / `account_fetch_failed`, `account_classify_ok` / `account_classify_failed`, `digest_built`, `digest_sent` / `digest_send_failed`, `partial_failure_alert_sent` / `alert_sent` / `alert_failed`, and a terminal `run_finished` with `exit_code`, `total_duration_ms`, `classified_total`, `failed_account_count`. Bot tokens are never logged (Phase 4 redaction is inherited).

### Tests

```bash
python -m pytest tests/test_main.py -v
```

## Phase 5.5 — Interactive Telegram replies

After receiving the morning digest, reply to the bot with a natural-language command and the system acts on the underlying mailboxes.

### Examples (Portuguese or English)

```
mover 1, 2 e 5 para o lixo, marcar 3 e 4 como lido
move emails 7 and 8 to trash
mark 9 as read
```

Each email in the digest carries a stable `#N` prefix (global across accounts, 1..N) so the user can reference it back.

### How it runs

A second cron entry runs every few minutes during waking hours:

```
0 7 * * *       /path/to/scripts/run_cron.sh         # daily digest
*/5 7-22 * * *  /path/to/scripts/run_replies.sh      # reply handler
```

Each reply tick calls `python -m emailtriage.replies`, which:

1. Loads `state/last_digest.json` (written by the digest run). Refuses to act if older than 48h.
2. Polls Telegram `getUpdates` once with the persisted offset.
3. Keeps only messages from the configured `TELEGRAM_CHAT_ID`; everything else is logged and ignored.
4. Calls Ollama with a strict JSON schema to translate the reply into `{actions: [{ids, op}]}` where `op ∈ {trash, read}`.
5. Dispatches per id: Gmail via the API (`trash` / `modify removeLabelIds=UNREAD`); IMAP via `UID MOVE` (or `COPY + STORE \Deleted + EXPUNGE` fallback) and `STORE +FLAGS \Seen`.
6. Acknowledges in chat: `✅ 3 movidos para lixo (#1, #2, #5) | 2 marcados como lidos (#3, #4)`.

### Required scope upgrade (one-time)

The digest used `gmail.readonly`; reply actions need `gmail.modify`. After pulling Phase 5.5:

```bash
rm -f secrets/tokens/*.json
python scripts/gmail_auth.py
```

Re-authorize each account; the consent screen now lists "modify Gmail" instead of read-only.

### IMAP Trash folder

Set automatically per provider (Gmail `[Gmail]/Trash`, iCloud `Deleted Messages`, Yahoo/Fastmail `Trash`). Override per account by adding `"trash_folder": "..."` to `secrets/imap/<name>.json`.

### Tests

```bash
python -m pytest tests/test_replies.py tests/test_state.py -v
```

## Deploying to a Raspberry Pi

See [runbook.md](runbook.md).
