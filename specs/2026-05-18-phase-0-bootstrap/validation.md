# Phase 0 — Bootstrap: Validation

Phase 0 is mergeable when **every** check below passes.

## Repo & layout
- [ ] `git log --oneline` shows one commit titled `Phase 0 bootstrap: scaffold, specs, smoke-tests`
- [ ] `tree -L 3 -I '.venv|__pycache__'` matches the target layout in [../tech-stack.md](../tech-stack.md)
- [ ] `git ls-files | grep -E '^\.env$'` returns nothing (the populated `.env` is NOT committed)
- [ ] `.env.example` IS committed and contains every key listed in [requirements.md](requirements.md)

## Python environment
- [ ] `.venv/` exists at the repo root
- [ ] `.venv/bin/python --version` reports Python 3.11 or newer
- [ ] `.venv/bin/pip list --format=freeze` includes every pinned version from `requirements.txt`
- [ ] `PYTHONPATH=src .venv/bin/python -c "import emailtriage"` exits 0
- [ ] `.venv/bin/pytest -q` exits 0

## Ollama
- [ ] `ollama --version` succeeds
- [ ] `ollama list` shows `qwen3.5:9b`
- [ ] `bash scripts/ollama_smoketest.sh` prints a JSON response containing `"done":true`

## Telegram (user-run)
- [ ] User has filled `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` in `.env`
- [ ] `python scripts/telegram_smoketest.py` exits 0
- [ ] The configured Telegram chat shows the message `EmailTriage bootstrap OK`

## Documentation
- [ ] `README.md` documents: clone → venv → deps → Google Cloud OAuth client → Ollama install + pull → BotFather → smoke-tests, in order
- [ ] A reader who hasn't seen this conversation could complete Phase 0 from `README.md` alone

## Sign-off
When all boxes are checked, Phase 0 is done. Move to Phase 1 (Gmail fetch).
