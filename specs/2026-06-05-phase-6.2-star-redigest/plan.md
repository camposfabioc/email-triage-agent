# Phase 6.2 — Star action + post-action fresh digest: Plan

Numbered task groups, executed in order. Each group ends in a verifiable state.

## 1. Roadmap update [repo]

Add a **Phase 6.2** entry in `specs/roadmap.md` between Phase 6.1 and Phase 7:

> ## Phase 6.2 — Star action + post-action fresh digest
> - Add `star` as a third reply-handler action: Gmail `STARRED` label / IMAP `\Flagged`
> - After any reply with ≥1 successful action, spawn `emailtriage.main` as a subprocess for a fresh fetch + classify + digest
> - Extends `DigestItemRef` with `category` / `summary` (backwards-compatible defaults)
> - `_process_message` returns `tuple[str, bool]`; `_trigger_main_run()` is the subprocess helper

## 2. State schema — add `category` and `summary` to `DigestItemRef` [repo]

File: `src/emailtriage/state.py`

### 2.1 `DigestItemRef` dataclass

Add two fields with defaults after `subject`:
```python
# Added in Phase 6.2. Default "" keeps old state files loadable.
category: str = ""
summary: str = ""
```

### 2.2 `_item_ref()`

Populate from the item's classification:
```python
category=item.classification.category,
summary=item.classification.summary,
```

`load_digest_state()` uses `DigestItemRef(**it)` — old files missing these keys load cleanly because the dataclass provides defaults.

## 3. Star — Gmail [repo]

File: `src/emailtriage/gmail_client.py`

Add after `mark_read`:
```python
def star(account: Account, message_id: str) -> None:
    """Add the STARRED label to a Gmail message. Requires gmail.modify."""
    service = _build_service(account)
    service.users().messages().modify(
        userId="me",
        id=message_id,
        body={"addLabelIds": ["STARRED"]},
    ).execute()
```

## 4. Star — IMAP [repo]

File: `src/emailtriage/imap_client.py`

Add after `mark_read`, matching the exact `_open_writable` / `conn.uid` / finally pattern:
```python
def star(account: ImapAccount, uid: str) -> None:
    """Set the \\Flagged flag on a message by UID (IMAP equivalent of starred)."""
    conn = _open_writable(account)
    try:
        status, data = conn.uid("STORE", uid, "+FLAGS", "(\\Flagged)")
        if status != "OK":
            raise RuntimeError(
                f"IMAP STORE \\Flagged failed for {account.name} uid={uid}: status={status} data={data!r}"
            )
    finally:
        try:
            conn.close()
        except imaplib.IMAP4.error:
            pass
        conn.logout()
```

## 5. Reply handler — star + fresh digest [repo]

File: `src/emailtriage/replies.py`

### 5.1 Imports

Add to the `gmail_client` import block: `star as gmail_star`  
Add to the `imap_client` import block: `star as imap_star`  
No new external dependencies.

### 5.2 `_ALLOWED_OPS`

```python
_ALLOWED_OPS: frozenset[str] = frozenset({"trash", "read", "star"})
```

### 5.3 `_SYSTEM_PROMPT`

Add under "Operações permitidas":
```
- "star": favoritar / estrelar / marcar como favorito / star / mark as favorite.
```
Update the example JSON:
```json
{"actions": [{"ids": [1, 2], "op": "trash"}, {"ids": [3], "op": "star"}], "unrecognized": []}
```

### 5.4 `_dispatch_one`

Add star branches inside the gmail and imap blocks:
```python
elif op == "star":
    gmail_star(account, ref.message_id)   # gmail block
    imap_star(account, ref.uid)           # imap block
```

### 5.5 `_summarize`

Add `star` row:
```python
for op, label in (
    ("trash", "movidos para lixo"),
    ("read", "marcados como lidos"),
    ("star", "favoritados"),
):
```

### 5.6 `_trigger_main_run` helper

```python
def _trigger_main_run() -> None:
    """Spawn a fresh emailtriage.main run as a subprocess after successful actions."""
    import subprocess
    subprocess.run([sys.executable, "-m", "emailtriage.main"], check=False)
```

### 5.7 `_process_message` return type

Change from `str` to `tuple[str, bool]`. Early-exit paths return `(msg, False)`. Final return:
```python
had_successes = bool(successes)
return _summarize(successes, failures, parsed.unrecognized), had_successes
```

### 5.8 Main loop

```python
ack, had_successes = _process_message(text, state, cache, run_id=run_id)
try:
    send(ack)
    _log("ack_sent", run_id=run_id, ack_len=len(ack))
except TelegramSendError as exc:
    _log("ack_send_failed", run_id=run_id, error=repr(exc))

if had_successes:
    _log("triggering_main_run", run_id=run_id)
    _trigger_main_run()
```

## 6. Tests [repo]

### `tests/test_state.py`

- `test_category_and_summary_persist`: write state; reload; assert `category` and `summary` round-trip.
- `test_load_old_state_missing_category_summary`: load JSON without those keys; assert defaults `""`.

### `tests/test_replies.py`

- `test_parse_response_accepts_star`: `op="star"` in JSON → accepted, not in `unrecognized`.
- `test_dispatch_star_gmail`: mock `gmail_star`; assert called with correct account + `message_id`.
- `test_dispatch_star_imap`: mock `imap_star`; assert called with correct account + `uid`.
- `test_summarize_includes_star`: `successes={"star": [3, 4]}` → ack contains `"favoritado"`.
- `test_process_message_no_success_on_zero_actions`: no-op message → `had_successes is False`.
- `test_process_message_had_successes_true_on_action`: successful `read` → `had_successes is True`.
- `test_process_message_no_success_when_all_fail`: all `#N` unknown → `had_successes is False`.
- `test_main_triggers_run_after_success`: mock `_trigger_main_run`; confirm called once.
- `test_main_no_trigger_when_no_success`: no-op message → `_trigger_main_run` never called.
- Updates to existing `test_main_dispatches_and_acks` and `test_main_partial_failure_reports_warning`: replace `send_digest` mock with `_trigger_main_run` mock.

## 7. Run test suite [repo/dev]

```bash
python -m pytest -q
```

All 122 tests green.

## 8. Verify on device [mobile + mailbox]

- Send `"favoritar #1"` to the bot.
- Within ≤ 5 min, ack arrives: `"✅ 1 favoritado (#1)"`.
- Shortly after (~30–60 s): a fresh digest arrives with up-to-date emails and new `#N` numbers.
- Open Gmail on the phone: email `#1` has a gold star.
- Repeat with an IMAP-sourced email: Yahoo shows the `\Flagged` star.

## 9. Commit [repo]

Staged paths:
- `src/emailtriage/state.py`
- `src/emailtriage/gmail_client.py`
- `src/emailtriage/imap_client.py`
- `src/emailtriage/replies.py`
- `tests/test_state.py`
- `tests/test_replies.py`
- `specs/roadmap.md`
- `specs/2026-06-05-phase-6.2-star-redigest/`

Commit message: `Phase 6.2: star action and post-action fresh digest`
