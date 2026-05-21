# EmailTriage

Personal email triage agent. Runs once a day at 07:00, classifies unread Gmail from the last 24h as ACTION / FYI / NOISE using a local LLM, and pushes a single grouped digest to Telegram.

See [specs/mission.md](specs/mission.md), [specs/tech-stack.md](specs/tech-stack.md), and [specs/roadmap.md](specs/roadmap.md).

## Phase 0 setup

### 1. Clone & enter
```bash
cd ~/EmailTriage
```

### 2. Create venv & install dependencies
```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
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
ollama pull qwen3.5:9b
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

## Project layout
```
emailtriage/
├── specs/
├── src/emailtriage/
├── scripts/
├── tests/
├── .env.example
├── requirements.txt
└── README.md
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

## Status
Phase 1 (Gmail read-only fetch). See [specs/roadmap.md](specs/roadmap.md) for upcoming phases.
