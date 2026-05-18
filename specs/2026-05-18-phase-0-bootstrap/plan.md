# Phase 0 — Bootstrap: Plan

Numbered task groups, executed in order. Each group ends in a verifiable state.

## 1. Repo init
- `git init` in the project root
- Write `.gitignore` (Python build artifacts, `.venv/`, `.env`, `token.json`, `credentials.json`, logs, IDE files)

## 2. Dependency baseline
- Write pinned [requirements.txt](../../requirements.txt) (see [requirements.md](requirements.md))
- Create `.venv` with `python3.11 -m venv .venv`
- `pip install -r requirements.txt` inside the venv

## 3. Package scaffold
Create the layout described in [../tech-stack.md](../tech-stack.md):
- `src/emailtriage/__init__.py`
- `src/emailtriage/main.py` — placeholder entrypoint that prints "EmailTriage placeholder"
- `src/emailtriage/gmail_client.py` — placeholder module (Phase 1)
- `src/emailtriage/classifier.py` — placeholder module (Phase 2)
- `src/emailtriage/formatter.py` — placeholder module (Phase 3)
- `src/emailtriage/telegram_client.py` — placeholder module (Phase 4)
- `tests/__init__.py`
- `tests/test_smoke.py` — asserts `import emailtriage` works

## 4. Scripts
- `scripts/run_cron.sh` — placeholder cron wrapper (will be fleshed out in Phase 6)
- `scripts/ollama_smoketest.sh` — POSTs a tiny prompt to `$OLLAMA_HOST/api/generate` using `$OLLAMA_MODEL`
- `scripts/telegram_smoketest.py` — loads `.env` and sends a fixed "EmailTriage bootstrap OK" message via Telegram Bot API

## 5. Config templates
- `.env.example` — every key listed in [requirements.md](requirements.md), each with a short comment
- `README.md` — setup walkthrough: clone → venv → deps → Google Cloud OAuth client → Ollama install + pull → Telegram BotFather → smoke-tests

## 6. Ollama provisioning
- If `ollama` is not on PATH: install via official script (`curl -fsSL https://ollama.com/install.sh | sh`)
- `ollama pull qwen3.5:9b`
- Run `bash scripts/ollama_smoketest.sh` and confirm a `done: true` response

## 7. Telegram setup
- Document BotFather steps in `README.md`:
  1. Talk to `@BotFather`, `/newbot`, capture token
  2. Send the bot a `/start` from your account
  3. Hit `https://api.telegram.org/bot<TOKEN>/getUpdates`, copy `chat.id`
  4. Fill `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` in `.env`
- User runs `python scripts/telegram_smoketest.py` and verifies the message arrives

## 8. Smoke tests
- `pytest -q` exits 0
- `python -c "import emailtriage"` succeeds (with `PYTHONPATH=src` or editable install)

## 9. Initial commit
- `git add` curated paths only (no `.env`, no `.venv/`, no `token.json`/`credentials.json`)
- Commit message: `Phase 0 bootstrap: scaffold, specs, smoke-tests`
