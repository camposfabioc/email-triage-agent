# Phase 6.1 — Gmail deep-links in Telegram digest: Plan

Numbered task groups, executed in order. Each group ends in a verifiable state.

## 1. Roadmap update [repo]

Add a **Phase 6.1** entry in `specs/roadmap.md` between Phase 6 and Phase 7:

> ## Phase 6.1 — Gmail deep-links in Telegram digest
> - Wrap the `#N` number prefix in each Gmail-sourced email block with an HTML anchor pointing to `https://mail.google.com/mail/u/0/#all/<gmail_id>`
> - IMAP-sourced emails (`uid` set, `gmail_id` None) keep the plain-text `#N` prefix — no public deep-link scheme for generic IMAP providers
> - `gmail_id` is already fetched since Phase 5.5; no new API calls, no new scopes, no schema changes
> - Telegram already uses `parse_mode=HTML`; the anchor is just another inline HTML element
> - Limitation: `u/0` is hard-coded — taps always target the first Google account slot in the Gmail app

## 2. Formatter change [repo]

File: `src/emailtriage/formatter.py`

### 2.1 `_render_email_block`

Current `prefix` logic:
```python
prefix = f"#{n}\n" if n is not None else ""
```

Replace with a helper inline:
```python
if n is not None:
    if item.email.gmail_id:
        prefix = f'<a href="https://mail.google.com/mail/u/0/#all/{item.email.gmail_id}">#{n}</a>\n'
    else:
        prefix = f"#{n}\n"
else:
    prefix = ""
```

No other lines in `_render_email_block` change.

### 2.2 `_truncate_email_block`

Same prefix logic as above, replacing:
```python
prefix = f"#{n}\n" if n is not None else ""
```

The `render()` closure already uses `prefix` as defined in the outer scope, so the budget loop works unchanged — `len(render())` now correctly accounts for the longer anchor string when a `gmail_id` is present.

## 3. Test additions [repo]

File: `tests/test_formatter.py`

Add a `gmail_id` parameter to the `_ce()` fixture helper (default `None`, matches current behavior — existing tests unaffected).

New test cases:

### `test_render_email_block_gmail_link`
- Build a `ClassifiedEmail` with `gmail_id="abc123"`.
- Call `_render_email_block(item, n=1)`.
- Assert the result starts with `<a href="https://mail.google.com/mail/u/0/#all/abc123">#1</a>\n`.

### `test_render_email_block_imap_no_link`
- Build a `ClassifiedEmail` with `gmail_id=None`, `uid="42"`.
- Call `_render_email_block(item, n=2)`.
- Assert the result starts with `#2\n` (plain text, no anchor).

### `test_build_digest_gmail_link_present`
- `build_digest([ce_with_gmail_id], today=...)`.
- Assert `"mail.google.com"` appears in the first chunk.
- Assert the link wraps `#1`.

### `test_build_digest_imap_no_link`
- `build_digest([ce_imap], today=...)`.
- Assert `"mail.google.com"` does **not** appear in any chunk.

### `test_truncate_email_block_preserves_link`
- Build an oversized `ClassifiedEmail` (very long subject + summary) with a `gmail_id`.
- Call `_truncate_email_block(item, budget=200, n=1)`.
- Assert the result starts with the anchor `<a href="...">`.
- Assert `len(result) <= 200`.

## 4. Run test suite [repo/dev]

```bash
python -m pytest -q
```

All tests green. No regressions in existing formatter, state, or reply tests.

## 5. Verify on device [mobile]

- Run `python -m emailtriage.main` manually (or wait for the 07:00 cron on the Pi).
- Open the Telegram message on a mobile device with the Gmail app installed.
- Tap a `#N` link on a Gmail-sourced email → Gmail app opens directly at that message.
- Confirm an IMAP-sourced `#N` is plain text (not a tap target / no underline).

## 6. Commit [repo]

Staged paths:
- `src/emailtriage/formatter.py`
- `tests/test_formatter.py`
- `specs/roadmap.md`
- `specs/2026-06-05-phase-6.1-gmail-deeplinks/`

Commit message: `Phase 6.1: Gmail deep-links in Telegram digest (#N anchor per email)`
