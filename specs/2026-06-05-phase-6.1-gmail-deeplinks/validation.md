# Phase 6.1 — Gmail deep-links in Telegram digest: Validation

## Automated

```bash
python -m pytest -q
```

All tests green, including the new Phase 6.1 cases and the full pre-existing suite. No regressions.

### New test cases (all in `tests/test_formatter.py`)

| Test | Asserts |
|---|---|
| `test_render_email_block_gmail_link` | `#N` rendered as `<a href="https://mail.google.com/mail/u/0/#all/<gmail_id>">#N</a>` |
| `test_render_email_block_imap_no_link` | IMAP item `#N` is plain text; no `mail.google.com` in output |
| `test_build_digest_gmail_link_present` | `mail.google.com` appears in the built chunk; link wraps `#1` |
| `test_build_digest_imap_no_link` | `mail.google.com` absent from all chunks |
| `test_truncate_email_block_preserves_link` | Truncated block still starts with the anchor; `len(result) <= budget` |

## Manual — mobile device

These steps are performed on a phone with the Gmail app installed and the triage Gmail account signed in.

### Gmail-linked email

1. Trigger a digest (run `python -m emailtriage.main` on the Pi or wait for the 07:00 cron).
2. Open the Telegram chat on the mobile device.
3. Locate a `#N` entry from a Gmail account (not IMAP). The number should appear as a hyperlink (underlined / tappable in Telegram).
4. Tap the `#N` link.
5. **Expected:** Gmail app opens directly at that specific message. The message thread is visible without any search step.

### IMAP email (no link)

1. Same digest message, locate a `#N` entry from an IMAP-sourced account.
2. The `#N` is plain text — not underlined, not tappable.
3. **Expected:** no link behaviour; tapping the number does nothing.

### Multi-account edge case (informational — not a release gate)

If the triage Gmail account is **not** in the `u/0` slot of the Gmail app on the device:
- Tapping the link opens Gmail at the wrong account's view. Gmail may show "Conversation not found."
- This is the documented `u/0` limitation. No fix is required for Phase 6.1.

## Done when

- `python -m pytest -q` exits 0 with all new and existing tests passing.
- On a real mobile device: tapping a `#N` link from a Gmail-sourced email opens the Gmail app at that message.
- On the same device: IMAP-sourced `#N` numbers have no tap behaviour.
- Commit landed with the message `Phase 6.1: Gmail deep-links in Telegram digest (#N anchor per email)`.
- `specs/roadmap.md` has the Phase 6.1 entry between Phase 6 and Phase 7.
