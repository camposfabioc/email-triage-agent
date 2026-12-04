# EmailTriage

[![CI](https://github.com/camposfabioc/email-triage-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/camposfabioc/email-triage-agent/actions/workflows/ci.yml)

A personal agent that reads yesterday's unread mail, labels each message
**ACTION / FYI / NOISE** with a **local LLM**, and sends one digest to Telegram at 07:00.
It replaces the morning inbox scan: you see what needs you in seconds, and no third-party
AI service ever receives your email bodies. It runs unattended on a Raspberry Pi 5.

## Architecture

```mermaid
flowchart LR
    cron["cron<br/>07:00 daily"] --> main["main.py<br/>orchestrator"]
    subgraph Fetch
        gmail["Gmail API<br/>(OAuth, read)"]
        imap["IMAP<br/>(Yahoo, iCloud, ...)"]
    end
    main --> gmail & imap
    gmail & imap -->|"Email objects"| cls["classifier.py"]
    cls <-->|"HTTP, JSON mode<br/>temperature 0"| ollama[("Ollama<br/>qwen2.5:3b<br/>on the Pi")]
    cls --> fmt["formatter.py<br/>group + chunk ≤ 4096"]
    fmt --> tg["telegram_client.py<br/>retry + backoff"]
    tg --> phone(["Telegram chat"])
    main --> state[("state/<br/>last_digest.json")]

    phone -. "reply: trash #3, read #1 #2, star #4" .-> replies["replies.py<br/>cron, polled"]
    replies -->|"regex parser, chat-id check"| actions["Gmail / IMAP actions<br/>trash · mark read · star"]
    replies --> state
    watchdog["net-watchdog<br/>(root cron)"] -. "keeps the link up" .-> main
```

Data flow, one run: fetch unread primary-inbox mail from the last 24 h per account →
classify each message → render a digest grouped by account, then ACTION, FYI, NOISE →
send it in Telegram-sized chunks → store a `#N → message` map so replies can refer to
items. Items carry a Gmail deep-link.

## Why local, and what leaves the device

Email is the most sensitive text most people have. Classification therefore runs on
Ollama on the same machine that fetches the mail. Message bodies are never sent to an
LLM provider. What does leave the Pi is the digest (sender, subject, one-line summary)
sent to your own Telegram chat via the Bot API, plus the Gmail/IMAP traffic itself.
Credentials and tokens live in gitignored files with `0600` permissions, and the bot
token is redacted from error messages and logs.

## Key technical decisions

| Decision | Why |
|---|---|
| **Small local model (`qwen2.5:3b` via Ollama)** | Privacy, no per-call cost, and it fits a Pi 5 with 8 GB RAM. A 20B model does not fit; see the trade-off in [Results](#results). |
| **Constrained output and a visible fallback** | The model is called with JSON mode at temperature 0, and the reply is validated. One retry; then the message is labelled NOISE with a `[não classificado]` prefix, so a model failure shows up in the digest instead of silently dropping mail. |
| **cron plus plain Python, no agent framework or queue** | The workload is one batch per day. The orchestrator is ~270 lines, with per-account failure isolation and JSON-lines logs with a `run_id`. |
| **Replies parsed with regex, not the LLM** | The reply path can trash mail. A deterministic parser (Portuguese and English keywords, multi-id) is testable, instant and cannot hallucinate an id. Only the configured chat id is honored, and state older than 48 h is refused. |
| **Trash, not delete; least privilege** | "Trash" moves mail to the provider's Trash (Gmail trash API; IMAP `MOVE`, or `COPY` to Trash and then expunge from the inbox as a fallback), so a copy always remains. Gmail scope is `gmail.modify`, never full access. |
| **Surgical Telegram retry** | Network errors, 5xx and 429 (honoring `Retry-After`) are retried with exponential backoff; 4xx fail fast. |
| **Digest as heartbeat, no catch-up** | The digest is sent even with zero emails, so silence at 07:00 means the system is down. A missed day is not replayed. |
| **Spec-first development** | Each phase has requirements, plan and validation notes in [`specs/`](specs/README.md), including rejected alternatives. |

## Operating it on a Raspberry Pi

Scheduling is user cron: `scripts/run_cron.sh` at 07:00 and `scripts/run_replies.sh`
every 5-15 minutes during the day (the cron line is configurable). Both load `.env`,
activate the venv and append JSON-lines
to `~/.local/state/emailtriage/run.log`, which `logrotate` rotates daily (14 kept,
compressed, `copytruncate`). Ollama runs as a systemd service.

After a Wi-Fi link died silently and the Pi stayed unreachable until a power cycle, the
box was hardened: a **network watchdog** (`deploy/net-watchdog.sh`, root cron) cycles
`eth0`/`wlan0` when the gateway stops answering and reboots after about 15 minutes of
failure, at most once an hour; the **systemd journal is persistent** so a hang can be
diagnosed afterwards; and Wi-Fi power-saving is off. A second incident, a black-holed
IPv6 upstream that made Google's client hang for 180 s per account, is fixed by
preferring IPv4 in `gai.conf`.

Install steps, rollback and a symptom → cause table are in [docs/runbook.md](docs/runbook.md).

## Failure handling

| Failure | Behaviour |
|---|---|
| One account fails to fetch or classify | Isolated; other accounts still go out. A follow-up message names the failed accounts; exit code 1. |
| LLM call fails or returns invalid JSON | One retry, then NOISE with a `[não classificado]` marker. |
| Telegram 5xx / 429 / network error | Retried with backoff (1 s, 2 s, 4 s, honoring `Retry-After`). |
| Telegram 4xx (bad token or chat id) | Fails fast, with the token redacted. |
| Digest cannot be sent | Exit code 1 and a best-effort plain-text alert. |
| Missing or invalid config | Exit code 2 before any network call. |
| Unexpected exception | Logged with a traceback and a `run_id`, alert sent, exit code 1. |
| Pi offline at 07:00 | No catch-up; silence is the signal. |
| Network lost on the Pi | The watchdog reconnects, then reboots. |

## Results

Evaluated on [`evaluation/dataset.jsonl`](evaluation/dataset.jsonl): **50 synthetic
emails** (17 ACTION, 16 FYI, 17 NOISE; Portuguese, some English), LLM-assisted and
labelled according to the definitions in the classifier prompt (labelling policy in
[`evaluation/README.md`](evaluation/README.md)). It includes deliberately
hard cases: security alerts, automatic payments, marketing that says "confirm now",
phishing-style spam, and calendar updates. The harness calls the production
`classify()` function, temperature 0, one run.

| Backend | Accuracy | Macro-F1 | ACTION P / R | FYI P / R | NOISE P / R |
|---|---|---|---|---|---|
| Keyword baseline (offline) | 66% | 0.66 | 0.58 / 0.82 | 0.53 / 0.50 | 1.00 / 0.65 |
| **`qwen2.5:3b`** (what runs on the Pi) | 74% | 0.72 | 0.59 / 1.00 | 1.00 / 0.38 | 0.93 / 0.82 |
| `gpt-oss:20b` (comparison only, too large for the Pi) | 84% | 0.83 | 0.74 / 1.00 | 0.89 / 1.00 | 1.00 / 0.53 |

Reading the numbers:

- The deployed 3B model is only modestly better than keyword rules overall. Its
  failure mode is **over-flagging ACTION**: 100% ACTION recall but 59% precision.
  Receipts, bank statements and bookings (FYI) are pushed to ACTION, as is promotional
  mail that uses urgent wording. The cost is a noisier ACTION section, not missed mail.
- The 20B model removes the FYI confusion, but all its remaining errors are NOISE items
  pushed up to FYI or ACTION (8 of 17; e.g. webinar and job-alert mail).
- The set is small enough to be sensitive to the prompt: replacing only the sender domains
  in the prompt's few-shot examples moved the 3B model from 70% to 74%. Treat differences of a
  few points as noise.
- Mean latency is about 1 s per email on a development desktop; it says nothing about Pi speed, which was not measured.

Reproduce: `python -m evaluation.run_eval --backend ollama --model qwen2.5:3b`.
Raw results and per-email misclassifications are in
[`evaluation/results/`](evaluation/results/). The offline baseline runs in CI.

## Quick start

Requirements: Python 3.11+, a running [Ollama](https://ollama.com) with the model
pulled, a Telegram bot, and Gmail OAuth credentials.

```bash
git clone https://github.com/camposfabioc/email-triage-agent.git && cd email-triage-agent
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt && pip install -e . --no-deps
cp .env.example .env              # fill in Telegram + Gmail paths
ollama pull qwen2.5:3b
python -m emailtriage.main        # one run: fetch, classify, send digest
```

Full walk-through (Google Cloud OAuth, Telegram bot, IMAP accounts): [docs/setup.md](docs/setup.md).

## Testing

```bash
pip install -r requirements.txt
ruff check .
pytest -q                          # 141 tests
python -m evaluation.run_eval --backend baseline
```

Tests need **no network, no API keys and no credentials**: Gmail, IMAP, Ollama and
Telegram are replaced by fakes and HTTP stubs, and state is written under `tmp_path`.
CI ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) runs the same commands on
Python 3.11 and 3.12 with no secrets configured. All eval data is synthetic and uses
reserved `.example` domains (enforced by a test).

## Limitations

- **Classification accuracy is modest** with the 3B model (see Results) and was only
  measured on a small synthetic set: 50 items, labels from a single (LLM-assisted) source, one run, so one email is worth 2 points. The set follows the same
  category definitions as the prompt, which likely flatters the result. It says nothing about accuracy on real mail.
- The prompt and the digest summaries are in Brazilian Portuguese; other languages
  are not evaluated.
- One owner and one Telegram chat; not multi-tenant.
- Only the first 2000 characters of a body are classified. Attachments, HTML layout and
  threads are ignored.
- Only unread mail in the Gmail primary tab from the last 24 h is considered.
- Replies are polled (cron, not webhooks), so an action can take up to one polling interval (5-15 minutes).
- Daily-batch design: no real-time notifications.

## Repository layout

```
src/emailtriage/   gmail_client, imap_client, classifier, formatter,
                   telegram_client, replies, state, main (orchestrator)
tests/             141 offline tests (pytest)
evaluation/        labelled synthetic dataset, metrics harness, results
scripts/           cron wrappers, OAuth helper, manual smoke tests
deploy/            logrotate config, network watchdog
docs/              setup.md (installation), runbook.md (Pi operations)
specs/             design record: mission, tech stack, per-phase specs
```

## License

MIT, see [LICENSE](LICENSE).
