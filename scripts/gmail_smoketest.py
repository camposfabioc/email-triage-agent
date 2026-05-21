"""Phase 1 manual smoke-test: fetch and print unread emails per account."""

from __future__ import annotations

import sys
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from dotenv import load_dotenv

from emailtriage.gmail_client import fetch_unread_last_24h, load_accounts


def main() -> int:
    load_dotenv()
    accounts = load_accounts()
    failures: list[str] = []

    for account in accounts:
        print(f"=== account: {account.name} ===")
        try:
            emails = fetch_unread_last_24h(account)
        except Exception as exc:
            failures.append(account.name)
            print(f"ERROR fetching {account.name}: {exc}", file=sys.stderr)
            traceback.print_exc()
            print()
            continue

        print(f"Fetched {len(emails)} emails")
        for e in emails:
            print(f"--- {e.received_at.isoformat()} | {e.from_}")
            print(f"Subject: {e.subject}")
            print(f"Snippet: {e.snippet}")
            print()

    if failures:
        names = ", ".join(failures)
        print(
            f"\nOne or more accounts failed: {names}. "
            f"If a token is missing, run: python scripts/gmail_auth.py --account <name>",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
