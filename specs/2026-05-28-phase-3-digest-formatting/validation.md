# Phase 3 — Digest formatting: Validation

## Automated
- `python -m pytest tests/test_formatter.py -v` — all cases pass:
  - empty input
  - single email
  - multi-account, multi-category ordering
  - subject fallback (`(sem assunto)`)
  - header/footer counts
  - `today` injection
  - chunk splitting at account boundary
  - chunk splitting at category boundary
  - chunk splitting at email boundary
  - pathologically long single email truncation
  - invariant: no chunk in any test case exceeds 4096 chars
- `python -m pytest` — full suite still green (Phase 1 + Phase 2 tests unaffected).

## Manual
- Open a Python REPL after running Phase 2.5's `triage_dryrun.py` once to confirm Ollama is up, then feed a constructed list of `ClassifiedEmail` into `build_digest` and visually inspect:
  - Header reads `EmailTriage — DD/MM/YYYY — N e-mails` with today's date.
  - Each account appears once (in input order) with `=== account: <name> ===`.
  - Inside each account, categories appear in `ACTION → FYI → NOISE` order; empty categories are absent.
  - Each email renders as three lines: sender / subject (or `(sem assunto)`) / `[CATEGORY] summary`.
  - Footer reads `ACTION: x | FYI: y | NOISE: z` matching what you fed in.
- Force the chunking path: construct ~30 synthetic items with long summaries until total > 4096. Confirm `len(result) >= 2`, every chunk ≤ 4096, no email block is broken in half, continuation chunks repeat the appropriate `=== account: …===` / `[CATEGORY]` headers.

## Done when
- All automated checks above pass.
- Manual REPL spot-check matches the output sketch in [requirements.md](requirements.md).
- README has a "Phase 3 — Digest formatting" section describing the function and showing a trimmed example.
- [../roadmap.md](../roadmap.md) Phase 3 bullets reflect the actual deliverables (account → category nesting, `list[str]` return, split-at-boundary rules).
- Commit landed with the message specified in [plan.md](plan.md) §8.
