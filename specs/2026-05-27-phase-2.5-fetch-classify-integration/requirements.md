# Phase 2.5 — Fetch + classify integration: Requirements

## Context
Intermediate milestone between Phase 2 (classifier as a library) and Phase 3 (digest formatting). Phase 2.5 wires the Phase 1 Gmail fetch to the Phase 2 classifier in a single read-only script, run manually, that prints results to stdout. The goal is to validate end-to-end that real Gmail messages flow through the local Ollama model and produce sensible categories + Portuguese summaries — **before** investing in formatting and Telegram delivery.

This is explicitly a debug/dryrun utility, not the production entry point. The full orchestration (`main.py`: fetch → classify → format → send) still lands in Phase 5.

## Scope

### In scope
- `scripts/triage_dryrun.py`: a manual-run script that:
  - Loads `.env`
  - Calls `load_accounts()` and iterates every configured account
  - For each account: calls `fetch_unread_last_24h(account)` then `classify(email)` per message
  - Prints a per-email block to stdout containing: account name, `from_`, `subject`, resulting `category`, and `summary`
  - Prints a per-account header (`=== account: <name> ===`) and a final summary line per account (`<account>: N emails classified`)
  - On per-account failure (auth / fetch / unexpected error): prints a clear error block, continues with remaining accounts, exits non-zero at the end
- Update [../roadmap.md](../roadmap.md) to record Phase 2.5 between Phase 2 and Phase 3
- README entry under "Phase 2.5 — Dryrun integration" explaining how to run it and what to expect

### Out of scope (later phases)
- Digest formatting / grouping by category in output (Phase 3)
- 4096-char Telegram chunking (Phase 3)
- Telegram delivery (Phase 4)
- `main.py` orchestration, structured logging, error-path Telegram alert (Phase 5)
- Cron / RPi deployment wrapper (Phase 6)
- Unit tests for the script itself — the underlying modules are already covered by Phase 1/2 tests; the dryrun script is intentionally thin glue code exercised manually

## Key decisions
- **Script, not `main.py`**: `main.py` stays untouched in this phase and is reserved for the Phase 5 full pipeline. Keeping the dryrun separate avoids a half-built `main.py` and makes the script disposable once Phase 5 lands (it can stay as a debug tool or be deleted — TBD then).
- **Output shape**: per-email block (account, from, subject, category, summary). Debug-friendly; not the digest format. Grouping by category is Phase 3's responsibility.
- **No new module-level abstractions**: the script calls existing public APIs (`load_accounts`, `fetch_unread_last_24h`, `classify`). No shared helper introduced — Phase 5 will design the proper orchestration layer.
- **Error isolation per account**: an auth failure or Ollama outage on one account must not abort the others. Matches the Phase 1 `gmail_smoketest.py` pattern.
- **Exit code**: 0 if every account completed without raising; non-zero if any account failed. Lets a future caller (or eyeballing) detect failure quickly.
- **Live Ollama required**: the script uses the real `classify()` function, which calls Ollama. There is no mock mode — the whole point is end-to-end validation.
- **No persistence**: results are printed and lost. Persistence of run history is a Phase 7 option.

## Environment variables
No new env vars. Reuses all variables already documented in Phase 0–2:
- Gmail: `GMAIL_ACCOUNTS`, `GMAIL_CREDENTIALS_PATH`, `GMAIL_TOKEN_DIR`
- Ollama: `OLLAMA_HOST`, `OLLAMA_MODEL`

## Dependencies
No new dependencies.

## References
- Mission and principles: [../mission.md](../mission.md)
- Stack and deployment: [../tech-stack.md](../tech-stack.md)
- Phase ordering: [../roadmap.md](../roadmap.md)
- Phase 1 deliverables: [../2026-05-18-phase-1-gmail-fetch/](../2026-05-18-phase-1-gmail-fetch/)
- Phase 2 deliverables: [../2026-05-27-phase-2-llm-classification/](../2026-05-27-phase-2-llm-classification/)
