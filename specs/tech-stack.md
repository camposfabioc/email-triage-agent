# Tech Stack

## Language & runtime
- **Python 3.11+**
- Dependency management: `uv` or `pip` + `requirements.txt` (decided at scaffolding time)
- Type hints throughout; `ruff` for lint/format

## Local LLM
- **Ollama** as the model server (HTTP API on `localhost:11434`)
- Default model: **`qwen3.5:9b`** (user choice; pulled via `ollama pull` during setup)
- Prompt: structured classification + 1-sentence summary; JSON output enforced via prompt + validation
- Model is configurable via env var so it can be swapped without code change

## Email access
- **Gmail API** via `google-api-python-client` + `google-auth-oauthlib`
- OAuth2 scope: **`gmail.readonly`** only
- Query: `is:unread newer_than:1d` (limited to inbox)
- Credentials: `credentials.json` (OAuth client) + `token.json` (refresh token), both gitignored

## Orchestrator
- **Plain Python** pipeline: `fetch → classify → format → notify`
- No agent framework (LangGraph/CrewAI). A single `main.py` entrypoint coordinates modules
- Each stage is a pure function where practical, to keep testing simple

## Scheduling
- **System cron** entry: `0 7 * * *` invoking the project's entrypoint via a wrapper script that loads env vars and logs to a file
- Logs to `~/.local/state/emailtriage/run.log` with daily rotation (optional)

## Notification
- **Telegram Bot API** via `python-telegram-bot` (or raw `httpx` calls — TBD; prefer minimal dep)
- Single bot, single chat_id, configured via env vars (`TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`)
- Output: one digest message with sections `ACTION`, `FYI`, `NOISE`, each listing `[CATEGORY] - [SUMMARY]` lines. Long digests are split at Telegram's 4096-char limit.

## Configuration
- `.env` file loaded via `python-dotenv`
- Keys: Ollama model name, Gmail token paths, Telegram bot token + chat id, optional timezone

## Repository layout (target)
```
emailtriage/
├── specs/                    # this constitution
├── src/emailtriage/
│   ├── __init__.py
│   ├── main.py               # entrypoint
│   ├── gmail_client.py       # fetch unread (last 24h)
│   ├── classifier.py         # Ollama call + JSON parsing
│   ├── formatter.py          # build digest
│   └── telegram_client.py    # send digest
├── scripts/
│   └── run_cron.sh           # cron wrapper
├── tests/
├── .env.example
├── requirements.txt
└── README.md
```

## Out of stack (explicit non-choices)
- LangGraph / CrewAI — rejected: overkill for a linear 4-step pipeline
- IMAP — rejected: Gmail API is cleaner and supports the `newer_than:1d` query natively
- LM Studio / llama.cpp direct — rejected: Ollama gives the best dev ergonomics
- systemd timer / APScheduler — rejected for now: cron is sufficient for a once-daily job
