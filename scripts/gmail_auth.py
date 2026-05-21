"""One-time OAuth bootstrap. Run once per account; writes <GMAIL_TOKEN_DIR>/<name>.json."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from dotenv import load_dotenv
from google_auth_oauthlib.flow import InstalledAppFlow

from emailtriage.gmail_client import GMAIL_READONLY_SCOPE, Account, load_accounts


def authorize(account: Account) -> None:
    print(f"\n=== Authorizing account: {account.name} ===")
    print(f"Sign in with the Google account you want to register as '{account.name}'.")
    flow = InstalledAppFlow.from_client_secrets_file(
        str(account.credentials_path), scopes=[GMAIL_READONLY_SCOPE]
    )
    creds = flow.run_local_server(port=0)
    account.token_path.parent.mkdir(parents=True, exist_ok=True)
    account.token_path.write_text(creds.to_json())
    print(f"Wrote token for {account.name} to {account.token_path}")


def main() -> int:
    load_dotenv()
    parser = argparse.ArgumentParser(description="Authorize one or all Gmail accounts.")
    parser.add_argument("--account", help="Authorize only this account name (default: all).")
    args = parser.parse_args()

    accounts = load_accounts()
    if args.account:
        match = [a for a in accounts if a.name == args.account]
        if not match:
            names = ", ".join(a.name for a in accounts)
            print(f"Unknown account '{args.account}'. Known: {names}", file=sys.stderr)
            return 2
        accounts = match

    for account in accounts:
        authorize(account)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
