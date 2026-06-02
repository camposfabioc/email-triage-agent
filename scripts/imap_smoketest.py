"""IMAP smoke-test — login + fetch unread last 24h for every IMAP account."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from dotenv import load_dotenv

from emailtriage.imap_client import fetch_unread_last_24h, load_imap_accounts


def main() -> int:
    load_dotenv()
    try:
        accounts = load_imap_accounts()
    except (ValueError, FileNotFoundError) as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 2

    if not accounts:
        print("No IMAP accounts configured (IMAP_ACCOUNTS empty).")
        return 0

    failed = 0
    for account in accounts:
        print(f"=== {account.name} ({account.email_address} @ {account.host}) ===")
        try:
            emails = fetch_unread_last_24h(account)
        except Exception as exc:  # noqa: BLE001
            print(f"!!! {account.name} failed: {exc!r}", file=sys.stderr)
            failed += 1
            continue
        print(f"Fetched {len(emails)} unread in last 24h")
        for e in emails[:5]:
            subject = e.subject or "(sem assunto)"
            print(f"  - {e.received_at.isoformat()} | {e.from_} | {subject}")
        if len(emails) > 5:
            print(f"  ... +{len(emails) - 5} more")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
