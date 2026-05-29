"""Phase 2.5 — fetch unread emails for every account and classify each. Read-only, manual run."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from dotenv import load_dotenv

from emailtriage.classifier import classify
from emailtriage.gmail_client import load_accounts, fetch_unread_last_24h


def main() -> int:
    load_dotenv()

    try:
        accounts = load_accounts()
    except ValueError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 2

    total = len(accounts)
    ok = 0

    for account in accounts:
        print(f"=== account: {account.name} ===")
        try:
            emails = fetch_unread_last_24h(account)
            print(f"Fetched {len(emails)} emails")
            for email in emails:
                result = classify(email)
                subject = email.subject or "(sem assunto)"
                print(
                    f"--- {email.received_at.isoformat()} | account={email.account} | from={email.from_}"
                )
                print(f"Subject : {subject}")
                print(f"Category: {result.category}")
                print(f"Summary : {result.summary}")
            print(f"{account.name}: {len(emails)} emails classified")
            ok += 1
        except Exception as exc:  # noqa: BLE001 — surface any per-account failure, keep going
            print(f"!!! account {account.name} failed: {exc!r}", file=sys.stderr)
        print()

    print(f"Done. {ok}/{total} accounts succeeded.")
    return 0 if ok == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
