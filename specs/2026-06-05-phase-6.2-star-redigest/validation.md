# Phase 6.2 — Star action + post-action fresh digest: Validation

## Automated

```bash
python -m pytest -q
```

All 122 tests green, including the new Phase 6.2 cases and the full pre-existing suite.

### New test cases

#### `tests/test_state.py`

| Test | Asserts |
|---|---|
| `test_category_and_summary_persist` | `category` and `summary` survive a write→read round-trip |
| `test_load_old_state_missing_category_summary` | Old JSON (no `category`/`summary`) loads cleanly; fields default to `""` |

#### `tests/test_replies.py`

| Test | Asserts |
|---|---|
| `test_parse_response_accepts_star` | `op="star"` is accepted; not placed in `unrecognized` |
| `test_dispatch_star_gmail` | `gmail_star` called with correct account + `message_id` |
| `test_dispatch_star_imap` | `imap_star` called with correct account + `uid` |
| `test_summarize_includes_star` | `successes={"star": [3, 4]}` → ack contains `"favoritado"` |
| `test_process_message_no_success_on_zero_actions` | No-op message → `had_successes is False` |
| `test_process_message_had_successes_true_on_action` | Successful `read` → `had_successes is True` |
| `test_process_message_no_success_when_all_fail` | All `#N` unknown → `had_successes is False` |
| `test_main_triggers_run_after_success` | Mock `_trigger_main_run`: called exactly once after success |
| `test_main_no_trigger_when_no_success` | Mock `_trigger_main_run`: never called when no actions succeed |

## Manual — mobile device + mailbox

### Star (Gmail account)

1. Trigger a digest manually (`python -m emailtriage.main`) or wait for the 7 AM cron.
2. Reply: `"favoritar #1"`.
3. Within ≤ 5 min: bot responds `"✅ 1 favoritado (#1)"`.
4. Shortly after (~30–60 s): a fresh digest arrives with current unread emails and new `#N` numbers.
5. Open Gmail: email `#1` shows a gold star. No other emails were affected.

### Star (IMAP account)

1. Same flow with an email sourced from Yahoo / IMAP.
2. Bot acks `"✅ 1 favoritado (#N)"`.
3. Fresh digest arrives.
4. Open Yahoo Mail: the email is flagged / starred.

### Post-action fresh digest

1. Digest has ≥ 2 emails. Reply: `"mover #1 para o lixo"`.
2. Ack arrives: `"✅ 1 movido para lixo (#1)"`.
3. Shortly after: a fresh digest arrives. It reflects the current inbox state — `#1` is gone, any new emails that arrived since 7 AM are included.
4. `#N` numbering in the new digest starts from 1 (clean, no gaps).
5. `state/last_digest.json` now maps to the new digest numbers.

### No fresh digest on failed parse

1. Reply with an unrecognisable message (e.g. `"obrigado"`).
2. Bot responds with the "não entendi" message.
3. **No subprocess is triggered** — no action was executed.

### No fresh digest on all-failed dispatch

1. Reply `"mover #99 para o lixo"` (non-existent `#N`).
2. Bot acks with `"⚠️ falhas: #99 (trash): número desconhecido"`.
3. **No subprocess is triggered** — zero successful actions.

### Partial failure still triggers fresh digest

1. Digest has 2 emails. Reply `"apagar #1 e #2"` but `#2` dispatch fails.
2. Ack: `"⚠️ 1 movido para lixo (#1) | falhas: #2 (trash): ..."`.
3. Fresh digest arrives (because `#1` succeeded).

## Done when

- `python -m pytest -q` exits 0 with all new and existing tests passing.
- On a real device: `"favoritar #N"` stars the email and a fresh digest arrives after the ack.
- On a real device: trash/read actions also trigger a fresh digest.
- No subprocess triggered when zero actions succeed.
- Commit landed with the message `Phase 6.2: star action and post-action fresh digest`.
- `specs/roadmap.md` has the Phase 6.2 entry between Phase 6.1 and Phase 7.
