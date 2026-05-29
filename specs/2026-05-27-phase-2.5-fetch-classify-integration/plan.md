# Phase 2.5 — Fetch + classify integration: Plan

Numbered task groups, executed in order. Each group ends in a verifiable state.

## 1. Roadmap entry
- Insert a new "Phase 2.5 — Fetch + classify integration (dryrun)" section in [../roadmap.md](../roadmap.md) between Phase 2 and Phase 3, summarizing the script + its scope (already landed alongside this spec for traceability).

## 2. Dryrun script
- `scripts/triage_dryrun.py`:
  - Loads `.env` via `python-dotenv`
  - Calls `load_accounts()` from `emailtriage.gmail_client`
  - For each `Account`:
    - Prints a header `=== account: <name> ===`
    - In a `try`/`except Exception` block:
      - Calls `fetch_unread_last_24h(account)` → `emails`
      - Prints `Fetched N emails`
      - For each `email`:
        - Calls `classify(email)`
        - Prints a per-email block:
          ```
          --- <received_at iso> | account=<account> | from=<from_>
          Subject : <subject or "(sem assunto)">
          Category: <category>
          Summary : <summary>
          ```
      - Prints a per-account footer `<name>: N emails classified`
    - On exception: prints a clearly-marked error block (`!!! account <name> failed: <repr(exc)>`), records the failure, continues
  - At the end:
    - Prints a global summary line (`Done. <ok>/<total> accounts succeeded.`)
    - Exits 0 if no failures, 1 otherwise

## 3. README updates
Add a "Phase 2.5 — Dryrun integration" subsection to `README.md`:
1. Pre-reqs: Phase 1 tokens minted, Ollama running with `qwen2.5:3b` pulled
2. Command: `python scripts/triage_dryrun.py`
3. What to expect: one `=== account: <name> ===` block per account, per-email blocks with category + summary, final `Done.` line
4. How to interpret exit codes (0 = all accounts OK, 1 = at least one account failed)
5. Note that this is a manual debug utility; the full daily pipeline lands in Phase 5

## 4. Manual verification (no automated tests)
- Run `python scripts/triage_dryrun.py` against the real mailboxes with Ollama running
- Spot-check that categories look right for a handful of obvious messages
- Spot-check that summaries are in Brazilian Portuguese
- Confirm an intentional failure (e.g. stop Ollama, or rename a token file) prints the per-account error block and exits 1 — the other accounts still run

## 5. Commit
- `git add` curated paths:
  - `scripts/triage_dryrun.py`
  - `README.md`
  - `specs/roadmap.md`
  - `specs/2026-05-27-phase-2.5-fetch-classify-integration/`
- Commit message: `Phase 2.5: Fetch + classify integration dryrun script`
