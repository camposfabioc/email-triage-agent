# Phase 2.5 — Fetch + classify integration: Validation

Phase 2.5 is mergeable when **every** check below passes.

## Script surface
- [ ] `scripts/triage_dryrun.py` exists, is executable as `python scripts/triage_dryrun.py`, and loads `.env` via `python-dotenv`
- [ ] It calls only public APIs: `load_accounts`, `fetch_unread_last_24h`, `classify`
- [ ] It does **not** import from `formatter`, `telegram_client`, or `main` (Phase 2.5 is intentionally upstream of those)

## Output shape
- [ ] One `=== account: <name> ===` header per account in `GMAIL_ACCOUNTS`
- [ ] Each successful account prints `Fetched N emails`
- [ ] Each email prints a block containing `received_at`, `account`, `from_`, `subject` (or `(sem assunto)`), `category`, and `summary`
- [ ] Each account prints a footer `<name>: N emails classified`
- [ ] The script ends with a single global line `Done. <ok>/<total> accounts succeeded.`

## Behavior
- [ ] With all accounts authorized and Ollama running, the script exits 0
- [ ] Stopping Ollama and re-running: every classify call hits the fallback `NOISE / [não classificado] <subject>` path, the script still completes for every account, exit code is 0 (Phase 2 already defines this as a "soft" failure that does not raise)
- [ ] Removing one account's token file: that account's block prints an error message, the remaining accounts complete normally, exit code is 1
- [ ] Spot-check: at least one obvious ACTION email (e.g. a bill or appointment) is classified as `ACTION`
- [ ] Spot-check: at least one obvious NOISE email (newsletter / marketing) is classified as `NOISE`
- [ ] Spot-check: every printed summary is in Brazilian Portuguese

## Roadmap & documentation
- [ ] [../roadmap.md](../roadmap.md) contains a "Phase 2.5" section between Phase 2 and Phase 3
- [ ] [../../README.md](../../README.md) has a "Phase 2.5 — Dryrun integration" subsection covering pre-reqs, command, expected output, and exit-code interpretation

## Sign-off
When all boxes are checked, Phase 2.5 is done. Move to Phase 3 (Digest formatting).
