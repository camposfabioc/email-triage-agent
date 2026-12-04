# Specs

This folder is the project's design record — the thinking behind the code. It's written
spec-first: each phase was specified, built, and validated before the next began.

## Where to start

1. **[mission.md](mission.md)** — what the system does and *why*, its guiding principles, and explicit non-goals.
2. **[tech-stack.md](tech-stack.md)** — technology choices and, just as importantly, the **rejected alternatives** and the reasoning. (Opens with an evolution note: this was the original design; see the roadmap for where the build diverged.)
3. **[roadmap.md](roadmap.md)** — the phased delivery plan and how the scope grew over time.

## Phase build log

Each phase folder holds three short docs — `requirements.md` (what & why), `plan.md` (how),
and `validation.md` (how we knew it worked):

| Phase | Folder | Delivered |
|-------|--------|-----------|
| 0 | [phase-0-bootstrap](2026-05-18-phase-0-bootstrap/) | Repo scaffold, specs, smoke-tests |
| 1 | [phase-1-gmail-fetch](2026-05-18-phase-1-gmail-fetch/) | Read-only Gmail fetch, multi-account OAuth |
| 1.5 | *(see roadmap / `imap_client.py`)* | IMAP fetch for non-Gmail inboxes |
| 2 | [phase-2-llm-classification](2026-05-27-phase-2-llm-classification/) | Local LLM (Ollama) classification |
| 2.5 | [phase-2.5-fetch-classify-integration](2026-05-27-phase-2.5-fetch-classify-integration/) | Fetch → classify dryrun |
| 3 | [phase-3-digest-formatting](2026-05-28-phase-3-digest-formatting/) | Digest formatting |
| 4 | [phase-4-telegram-delivery](2026-05-28-phase-4-telegram-delivery/) | Telegram delivery with retry/chunking |
| 5 | [phase-5-orchestration](2026-05-29-phase-5-orchestration/) | End-to-end orchestration, structured logging |
| 5.5 | *(see roadmap / `replies.py`)* | Interactive Telegram replies (trash / mark-read) |
| 6 | [phase-6-rpi-deployment](2026-06-02-phase-6-rpi-deployment/) | Raspberry Pi deployment, scheduling, log rotation |

Phases 1.5 and 5.5 were added as requirements grew and live in the roadmap rather than dated
folders. The roadmap remains the source of truth for current scope.

> **Note:** these are historical build records. References to `README.md` inside them
> refer to what is now [`docs/setup.md`](../docs/setup.md) (setup) and
> [`docs/runbook.md`](../docs/runbook.md) (Raspberry Pi operations); the top-level
> README is the architecture overview. The original brief is
> [`original-requirements.md`](original-requirements.md).
