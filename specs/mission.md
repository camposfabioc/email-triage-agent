# Mission

> **Evolution note:** this is the original mission. Later phases relaxed two statements:
> the agent is no longer strictly read-only (Phase 5.5 added trash / mark-read / star via
> Telegram replies, using the `gmail.modify` scope) and it now supports multiple Gmail and
> IMAP accounts. See [roadmap.md](roadmap.md).

## What
EmailTriage is a personal, locally-run agent that classifies the previous day's unread Gmail messages and delivers a single grouped digest to the owner via Telegram every morning at 07:00.

The production deployment target is a Raspberry Pi 5 (8 GB) running 24/7, with the local LLM (Ollama) co-resident on the device. Development happens on a separate PC; only the daily run lives on the Pi.

Each email is labeled in one of three buckets:
- **ACTION** — needs a response, decision, or task (invitations addressed to me, flight updates, medical appointments, bills, etc.)
- **FYI** — informational but relevant (purchase confirmations, shared documents, etc.)
- **NOISE** — irrelevant (newsletters, marketing, automated notifications)

Output format per email: `[CATEGORY] - [SUMMARY]` where SUMMARY is a one-sentence description.

## Why
Inbox volume buries the few messages that actually need attention. Manually scanning every morning is slow and error-prone. EmailTriage compresses that work into one Telegram digest so the owner can decide what to act on in seconds — without giving any third party access to email content (classification runs on a local LLM).

## Principles
- **Local-first**: email content never leaves the deployment device (Raspberry Pi) except as already-summarized text in the Telegram digest. Classification runs on an on-device LLM.
- **Read-only on Gmail**: no labels, no archive, no mark-as-read — the mailbox is the user's source of truth.
- **One owner, one channel**: single user, single Telegram chat. No multi-tenant complexity.
- **Boring tech**: plain Python and cron over agent frameworks until complexity demands otherwise.
- **Fail loud**: if classification or delivery fails, the owner is notified rather than the run silently skipped.

## Non-goals
- Replying to emails or drafting responses.
- Real-time / push notifications — once-per-day digest only.
- Multi-account or shared-inbox support.
- Cloud-hosted LLM inference.
