# Phase 6.2 — Star action + post-action fresh digest: Requirements

## Context

Phase 6.1 added clickable Gmail deep-links to the digest. The reply handler (Phase 5.5) supports `trash` and `read`. Phase 6.2 adds two independent improvements:

1. **Star action** — the user can ask the reply handler to mark any digest email as starred (Gmail `STARRED` label / IMAP `\Flagged`), using the same natural-language flow already in place.
2. **Post-action fresh digest** — after any reply that produces at least one successful action, the bot triggers a full `emailtriage.main` run as a subprocess. This fetches and classifies fresh emails and sends a new digest, so the user sees exactly what is still unread.

## Feature 1 — Star action

### Behaviour
- The user sends a Telegram message such as `"favoritar #2"`, `"estrelar 3 e 5"`, or `"star #1"`.
- Ollama translates this to `{"actions": [{"ids": [2], "op": "star"}], "unrecognized": []}`.
- The reply handler marks the email as starred in the underlying mailbox:
  - **Gmail**: `messages.modify` adding label `STARRED`.
  - **IMAP**: `UID STORE +FLAGS \Flagged`.
- The ack message includes a summary line: `1 favoritado (#2)`.

### Scope
- **Only add star** — unstar (`remover favorito`) is explicitly out of scope for this phase.
- Works for both Gmail and IMAP accounts (IMAP `\Flagged` is the universal star equivalent).
- The LLM system prompt is updated to document `"star"` as an allowed operation.

## Feature 2 — Post-action fresh digest

### Behaviour
- Trigger: at least one action in the current reply was dispatched successfully (`trash`, `read`, or `star`).
- The ack message (e.g. `"✅ 4 movidos para lixo (#1, #2, #3, #4)"`) is sent **first**.
- Immediately after the ack, a full `emailtriage.main` run is spawned as a subprocess (`subprocess.run([sys.executable, "-m", "emailtriage.main"])`).
- `emailtriage.main` fetches current unread emails, classifies them with Ollama, and sends a fresh digest to Telegram. The new digest replaces the old state file with up-to-date `#N` numbers.
- If `emailtriage.main` exits non-zero, the failure is silent from the reply handler's perspective — it is already logged inside the main run itself.

### Why subprocess, not state-based
An earlier design used a state-based re-digest (filtering the acted-upon items from `last_digest.json` and re-formatting). That was replaced for the following reasons:

- **Fresh data**: emails may have arrived since the 7 AM digest. A real fetch reflects the current inbox.
- **New `#N` mapping**: the fresh main run writes a new `state/last_digest.json` with clean sequential numbers. No gaps, no stale references.
- **No duplication of formatter logic**: the subprocess reuses the full pipeline without any extra code in `replies.py`.
- **Isolation**: logging, env loading, and exception handling are all handled inside the subprocess — no risk of double-initialised handlers or leaked state.

### State schema change (backwards-compatible)
`DigestItemRef` currently lacks `category` and `summary`. Phase 6.2 adds these fields with empty-string defaults so that future extensions (if any) have access to full classification context from the state file, and old state files load without error.

- `state.py` / `_item_ref()`: populates `category` and `summary` from `item.classification`.
- `load_digest_state()`: reads them from JSON. Old files (without these keys) deserialise cleanly because the dataclass provides defaults.

## Key decisions

- **Full re-run over state-based re-digest.** Fresh fetch + classify takes 30–60 s on the Pi but delivers accurate data. The subprocess approach also means `replies.py` has no dependency on formatter internals.

- **Subprocess over direct function call.** Calling `emailtriage.main.main()` directly would re-run `_configure_logging()`, accumulating duplicate log handlers in the same process. A subprocess starts clean.

- **Ack first, subprocess second.** The user sees confirmation of their action before waiting for the fresh digest. If the subprocess fails, the action is still confirmed.

- **`had_successes` bool from `_process_message`.** Keeps the function pure and testable: the caller decides whether to trigger the subprocess, not the function itself.

- **IMAP `\Flagged` for star.** The IMAP equivalent of Gmail's starred label is the `\Flagged` system flag. All major providers (Yahoo, iCloud, Fastmail) support it.

## Environment / config

No new env vars. No new Python dependencies (`subprocess` is stdlib).

## Files added / changed

- `src/emailtriage/state.py` — add `category`/`summary` to `DigestItemRef`; populate in `_item_ref()`
- `src/emailtriage/gmail_client.py` — add `star(account, message_id)`
- `src/emailtriage/imap_client.py` — add `star(account, uid)`
- `src/emailtriage/replies.py` — add `"star"` to `_ALLOWED_OPS` and `_SYSTEM_PROMPT`; add `gmail_star`/`imap_star` to `_dispatch_one`; add `_trigger_main_run()` helper; `_process_message` returns `tuple[str, bool]`; main loop calls `_trigger_main_run()` when `had_successes`
- `tests/test_state.py` — cover `category`/`summary` round-trip; old-state backwards-compat
- `tests/test_replies.py` — cover star dispatch; cover `_trigger_main_run` called on success; cover no trigger on zero successes
- `specs/roadmap.md` — Phase 6.2 entry added between Phase 6.1 and Phase 7

## References

- Phase 5.5 (reply handler, `DigestItemRef`, state schema): [../2026-05-29-phase-5-orchestration/](../2026-05-29-phase-5-orchestration/)
- Phase 6.1 (deep-links, formatter): [../2026-06-05-phase-6.1-gmail-deeplinks/](../2026-06-05-phase-6.1-gmail-deeplinks/)
- `DigestItemRef` and `write_digest_state`: `src/emailtriage/state.py`
- Gmail `messages.modify` (labels): `src/emailtriage/gmail_client.py`
- IMAP flag operations: `src/emailtriage/imap_client.py`
