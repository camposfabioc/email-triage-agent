# Phase 0 — Bootstrap: Requirements

## Context
First slice of work toward the EmailTriage agent described in [../mission.md](../mission.md). Phase 0 of [../roadmap.md](../roadmap.md) produces a runnable project skeleton — no business logic — that every later phase plugs into. The goal is a fresh clone of this repo, plus a populated `.env`, can complete every Phase 0 verification step.

## Scope

### In scope
- Local git repository (`git init` + initial commit)
- Python 3.11+ project scaffold matching [../tech-stack.md](../tech-stack.md) layout
- Pinned `requirements.txt` covering the full target stack
- `.env.example` with every documented key
- `README.md` covering setup end-to-end (venv, deps, Google Cloud, Ollama, Telegram BotFather, smoke-tests)
- Ollama installed locally and `qwen3.5:9b` pulled, with a curl smoke-test script
- Telegram smoke-test script (`scripts/telegram_smoketest.py`)
- A trivial `pytest` smoke test confirming the package imports

### Out of scope (later phases)
- Gmail OAuth flow and message fetching (Phase 1)
- Classifier prompt and Ollama integration code (Phase 2)
- Digest formatter (Phase 3)
- Real Telegram delivery wiring inside `main.py` (Phase 4)
- Orchestration in `main.py` (Phase 5)
- Cron entry (Phase 6)
- Error-path Telegram notifications (Phase 5)

## Key decisions
- **Dependency manager**: `pip` + stdlib `venv` + pinned `requirements.txt`
- **Ollama provisioning**: agent runs installer + `ollama pull qwen3.5:9b`
- **Model tag**: keep `qwen3.5:9b` (per user choice); revisit if pull fails
- **Telegram setup**: BotFather steps documented in README; smoke-test by script
- **Git**: initialize repo and create one initial commit covering specs + scaffold
- **Dependencies**: full target stack pinned upfront for a reproducible first install

## Pinned dependencies
- `google-api-python-client==2.137.0`
- `google-auth-oauthlib==1.2.1`
- `google-auth-httplib2==0.2.0`
- `httpx==0.27.2`
- `python-dotenv==1.0.1`
- `ruff==0.6.9`
- `pytest==8.3.3`

## Environment variables (documented in `.env.example`)
- `OLLAMA_HOST` — default `http://localhost:11434`
- `OLLAMA_MODEL` — default `qwen3.5:9b`
- `GMAIL_CREDENTIALS_PATH` — path to OAuth client JSON
- `GMAIL_TOKEN_PATH` — path to cached refresh token
- `TELEGRAM_BOT_TOKEN`
- `TELEGRAM_CHAT_ID`
- `TZ` — IANA timezone (e.g., `America/Sao_Paulo`)

## References
- Mission and principles: [../mission.md](../mission.md)
- Stack and target layout: [../tech-stack.md](../tech-stack.md)
- Phase ordering: [../roadmap.md](../roadmap.md)
