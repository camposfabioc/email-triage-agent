# Phase 6.1 — Gmail deep-links in Telegram digest: Requirements

## Context

All upstream phases are running in production on the Raspberry Pi (Phase 6). The daily digest lands in Telegram as a numbered list of email blocks (`#1`, `#2`, …). Interacting with an email today requires opening the Gmail app manually and searching for the message.

Phase 6.1 adds a clickable `#N` link to each email block whose source is Gmail. Tapping the link on mobile opens the Gmail app directly at that specific message — no manual search required. IMAP-sourced emails (Yahoo, iCloud, Fastmail) are left as plain-text `#N` numbers; no public deep-link scheme exists for generic IMAP providers.

## Scope

### In scope

**Gmail deep-link format**
- URL: `https://mail.google.com/mail/u/0/#all/<gmail_id>`
- `gmail_id` is the Gmail API message ID already fetched and stored in `Email.gmail_id` since Phase 5.5.
- On Android and iOS, tapping this HTTPS URL in Telegram triggers the Gmail app to open directly at the referenced message via Android App Links / iOS Universal Links.
- The `#N` number in each email block becomes an HTML anchor:
  `<a href="https://mail.google.com/mail/u/0/#all/<gmail_id>">#N</a>`
- The rest of the email block (Sender / Subject / category + summary) is unchanged.
- Telegram already renders `parse_mode=HTML`; the `<b>` account header already uses it. No delivery changes needed.

**IMAP emails — no link**
- When `Email.gmail_id` is `None` (i.e. an IMAP-sourced email), the `#N` prefix stays as plain text. No change in rendered output for IMAP items.

**Truncation path**
- `_truncate_email_block` produces a shortened version of an oversized block. The link is included in the truncated prefix the same way as in the normal path: if `gmail_id` is present, the `#N` anchor is emitted; the rest is truncated as before. Budget calculations already account for the full rendered length of the prefix.

### Out of scope

- **Per-account `u/N` slot configuration.** `u/0` is used for all Gmail accounts. If the user has multiple Gmail accounts signed into the Gmail app and the triage account is not in slot 0, the link opens the wrong account's inbox. This edge case is accepted for the MVP; a future phase could add `GMAIL_SLOT` per-account config if it becomes a problem.
- **IMAP deep-links.** No reliable public URL scheme exists for Yahoo Mail or other IMAP providers.
- **Link preview suppression.** Telegram's `disable_web_page_preview=True` is already set in `telegram_client.send()`; anchor links inside message text do not trigger link previews in Telegram regardless.
- **iOS-specific schemes.** `googlegmail://` is an iOS-only URI scheme that bypasses the browser entirely. Not used here: the `https://mail.google.com` URL already triggers the Gmail app on both platforms via universal/app links, and avoids platform-specific branching.

## Key decisions

- **HTML anchor over plain URL.** A bare URL in the text would clutter the line and consume 60+ characters of the 4096-char Telegram budget per email; an anchor keeps the displayed text as `#1` while the URL is hidden. Telegram's HTML mode supports `<a href="...">text</a>` reliably.

- **`u/0` hard-coded, not configurable.** Introducing a per-account env var for the slot index adds config complexity for an edge case. The user's primary Gmail account is overwhelmingly likely to be slot 0. Documented as a known limitation; easy to add later.

- **No change to Telegram delivery layer.** The formatter produces HTML-safe output; the Telegram client already sends with `parse_mode=HTML`. The anchor tag is just another piece of inline HTML — no new parameters, no new API calls.

- **`gmail_id` is already present.** No new fetch logic, no new API scopes, no schema changes to `Email` or `ClassifiedEmail`. This is a pure formatter change.

## Environment / config

No new env vars. No new dependencies.

## Files added / changed

- `src/emailtriage/formatter.py` — `_render_email_block` and `_truncate_email_block`: emit `<a href="...">` anchor when `gmail_id` is present.
- `tests/test_formatter.py` — new test cases covering: Gmail link rendered in `#N`, IMAP item has no link, truncation path preserves link anchor.
- `specs/roadmap.md` — Phase 6.1 bullet added between Phase 6 and Phase 7.

## References

- Phase 3 (formatter, `build_digest`, chunk packing): [../2026-05-28-phase-3-digest-formatting/](../2026-05-28-phase-3-digest-formatting/)
- Phase 4 (Telegram delivery, `parse_mode=HTML`): [../2026-05-28-phase-4-telegram-delivery/](../2026-05-28-phase-4-telegram-delivery/)
- Phase 5.5 (`gmail_id` + `uid` on `Email`, state file): roadmap §"Phase 5.5"
- `Email.gmail_id` definition: `src/emailtriage/gmail_client.py`
