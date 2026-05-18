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
This is set up in Phase 1; for Phase 0 you only need to know it's coming.
1. Create a Google Cloud project
2. Enable the Gmail API
3. Configure the OAuth consent screen (External, testing mode, add your own Gmail as a test user)
4. Create an OAuth 2.0 Client ID of type **Desktop app**
5. Download the JSON as `credentials.json` into the project root
6. `token.json` will be created automatically on first auth (Phase 1)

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

## Status
Phase 0 (bootstrap). See [specs/roadmap.md](specs/roadmap.md) for upcoming phases.
