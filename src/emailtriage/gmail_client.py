"""Gmail fetch (Phase 1) — read-only, multi-account."""

from __future__ import annotations

import base64
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

GMAIL_READONLY_SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
GMAIL_MODIFY_SCOPE = "https://www.googleapis.com/auth/gmail.modify"
GMAIL_SCOPE = GMAIL_MODIFY_SCOPE
GMAIL_QUERY = "is:unread newer_than:1d in:inbox category:primary"
UNREAD_LABEL = "UNREAD"


@dataclass(frozen=True)
class Account:
    name: str
    credentials_path: Path
    token_path: Path


@dataclass(frozen=True)
class Email:
    account: str
    from_: str
    subject: str
    snippet: str
    body_text: str
    received_at: datetime
    # Provider-specific identifiers — exactly one is set per Email.
    # gmail_id: Gmail API message id (opaque string). uid: IMAP UID (string).
    gmail_id: str | None = None
    uid: str | None = None


def load_accounts() -> list[Account]:
    raw = os.environ.get("GMAIL_ACCOUNTS", "").strip()
    creds_path = os.environ.get("GMAIL_CREDENTIALS_PATH", "").strip()
    token_dir = os.environ.get("GMAIL_TOKEN_DIR", "").strip()
    if not raw:
        raise ValueError("GMAIL_ACCOUNTS is not set (expected comma-separated names, e.g. 'personal,work')")
    if not creds_path:
        raise ValueError("GMAIL_CREDENTIALS_PATH is not set")
    if not token_dir:
        raise ValueError("GMAIL_TOKEN_DIR is not set")

    names = [n.strip() for n in raw.split(",") if n.strip()]
    if not names:
        raise ValueError("GMAIL_ACCOUNTS is set but contains no names")

    creds = Path(creds_path)
    tdir = Path(token_dir)
    return [Account(name=n, credentials_path=creds, token_path=tdir / f"{n}.json") for n in names]


def _load_credentials(account: Account) -> Credentials:
    if not account.token_path.exists():
        raise FileNotFoundError(
            f"No token for account '{account.name}' at {account.token_path}. "
            f"Run: python scripts/gmail_auth.py --account {account.name}"
        )
    creds = Credentials.from_authorized_user_file(str(account.token_path), [GMAIL_SCOPE])
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
        account.token_path.write_text(creds.to_json())
    return creds


def _build_service(account: Account):
    return build("gmail", "v1", credentials=_load_credentials(account), cache_discovery=False)


def _header(headers: list[dict], name: str) -> str:
    for h in headers:
        if h.get("name", "").lower() == name.lower():
            return h.get("value", "")
    return ""


def _first_plain_text(part: dict) -> str:
    if part.get("mimeType") == "text/plain":
        data = part.get("body", {}).get("data")
        if data:
            return base64.urlsafe_b64decode(data.encode("ascii")).decode("utf-8", errors="replace")
    for sub in part.get("parts", []) or []:
        text = _first_plain_text(sub)
        if text:
            return text
    return ""


def _to_email(payload: dict, account_name: str) -> Email:
    msg_payload = payload.get("payload", {})
    headers = msg_payload.get("headers", [])
    received_ms = int(payload.get("internalDate", "0"))
    return Email(
        account=account_name,
        from_=_header(headers, "From"),
        subject=_header(headers, "Subject"),
        snippet=payload.get("snippet", ""),
        body_text=_first_plain_text(msg_payload),
        received_at=datetime.fromtimestamp(received_ms / 1000, tz=timezone.utc),
        gmail_id=payload.get("id"),
    )


def fetch_unread_last_24h(account: Account) -> list[Email]:
    service = _build_service(account)
    messages_api = service.users().messages()

    ids: list[str] = []
    page_token: str | None = None
    while True:
        kwargs = {"userId": "me", "q": GMAIL_QUERY}
        if page_token:
            kwargs["pageToken"] = page_token
        resp = messages_api.list(**kwargs).execute()
        for m in resp.get("messages", []) or []:
            ids.append(m["id"])
        page_token = resp.get("nextPageToken")
        if not page_token:
            break

    emails: list[Email] = []
    for mid in ids:
        payload = messages_api.get(userId="me", id=mid, format="full").execute()
        emails.append(_to_email(payload, account.name))
    return emails


def trash(account: Account, message_id: str) -> None:
    """Move a Gmail message to Trash. Requires the gmail.modify scope."""
    service = _build_service(account)
    service.users().messages().trash(userId="me", id=message_id).execute()


def mark_read(account: Account, message_id: str) -> None:
    """Remove the UNREAD label from a Gmail message. Requires gmail.modify."""
    service = _build_service(account)
    service.users().messages().modify(
        userId="me",
        id=message_id,
        body={"removeLabelIds": [UNREAD_LABEL]},
    ).execute()


def star(account: Account, message_id: str) -> None:
    """Add the STARRED label to a Gmail message. Requires gmail.modify."""
    service = _build_service(account)
    service.users().messages().modify(
        userId="me",
        id=message_id,
        body={"addLabelIds": ["STARRED"]},
    ).execute()
