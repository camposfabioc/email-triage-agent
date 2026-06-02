# Tech Stack

> **Note — this is the original design doc; the project evolved past some of it.**
> It's kept as the initial architecture record. Where the shipped system diverged, it did so deliberately as requirements grew — the [roadmap](roadmap.md) and code are the source of truth. Key changes since this was written:
> - **IMAP added** (Phase 1.5) — originally "rejected" below, but non-Gmail inboxes (Yahoo/iCloud) needed it; the fetch layer was generalized behind a common `Email` shape.
> - **Gmail scope `readonly` → `modify`** (Phase 5.5) — to support interactive trash / mark-as-read from the Telegram digest.
> - **Boot from SD card first, NVMe later** (Phase 6) — NVMe drive wasn't available at deploy time; migration is documented rather than blocking.
> - **Packaging via `pyproject.toml`** (`pip install -e .`) instead of `requirements.txt`.
> - **Telegram via raw `httpx`** (the minimal-dependency option floated below), not `python-telegram-bot`.

## Language & runtime
- **Python 3.11+**
- Dependency management: `uv` or `pip` + `requirements.txt` (decided at scaffolding time)
- Type hints throughout; `ruff` for lint/format

## Local LLM
- **Ollama** as the model server (HTTP API on `localhost:11434`)
- Default model: **`qwen2.5:3b`** (q4_K_M, ~2 GB RAM, ~5–10s per email on RPi 5 CPU)
- Prompt: structured classification + 1-sentence summary in **Brazilian Portuguese**; JSON output enforced via Ollama's `format: "json"` plus app-level validation
- Model and host are configurable via env vars (`OLLAMA_MODEL`, `OLLAMA_HOST`) so they can be swapped without code change
- Larger alternatives evaluated post-MVP on RPi 5 / 8 GB: `qwen2.5:7b` (q4, ~4.5 GB, slower) for accuracy tuning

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
- **System cron** entry on the Raspberry Pi: `0 7 * * *` invoking the project's entrypoint via a wrapper script that loads env vars and logs to a file
- The Pi is always-on, so no wake-on-RTC or systemd timer required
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

## Deployment target
- **Hardware**: Raspberry Pi 5, 8 GB RAM, official RPi SSD Kit 512 GB (M.2 HAT+ + NVMe SSD 2230), booting from NVMe
- **OS**: Raspberry Pi OS (64-bit, Debian 12 / bookworm) with Python 3.11+
- **Always-on**: powered 24/7 so cron fires reliably; no suspend/resume handling needed
- **Ollama on-device**: model files live on the NVMe; Ollama runs as a systemd service on `localhost:11434`
- **Development**: code, tests, and lint run on a separate PC; deploys to the Pi via `git pull` + `pip install -r requirements.txt`. Ollama may also be installed on the dev PC for end-to-end local testing of the classifier, but tests must not require it (the HTTP layer is mocked).

## Out of stack (explicit non-choices)
- LangGraph / CrewAI — rejected: overkill for a linear 4-step pipeline
- IMAP — rejected: Gmail API is cleaner and supports the `newer_than:1d` query natively
- LM Studio / llama.cpp direct — rejected: Ollama gives the best dev ergonomics
- systemd timer / APScheduler — rejected for now: cron is sufficient for a once-daily job
