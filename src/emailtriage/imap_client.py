"""IMAP fetch — read-only, multi-account.

Generic IMAP provider. Works with any host that speaks IMAP4 over TLS
(Yahoo, iCloud, Fastmail, …). Yahoo is just ``host=imap.mail.yahoo.com``
plus an app password generated in the Yahoo account-security page.

Returns the same ``Email`` dataclass produced by ``gmail_client`` so the
rest of the pipeline (classifier, formatter, telegram_client) is agnostic
to where the message came from.
"""

from __future__ import annotations

import email as email_lib
import imaplib
import json
import os
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.header import decode_header, make_header
from email.message import Message
from email.utils import parsedate_to_datetime
from pathlib import Path

from emailtriage.gmail_client import Email

DEFAULT_IMAP_PORT = 993
DEFAULT_MAILBOX = "INBOX"

# Provider host substring → default Trash folder name. The first match wins.
_TRASH_DEFAULTS: tuple[tuple[str, str], ...] = (
    ("gmail", "[Gmail]/Trash"),
    ("googlemail", "[Gmail]/Trash"),
    ("yahoo", "Trash"),
    ("me.com", "Deleted Messages"),
    ("icloud", "Deleted Messages"),
    ("fastmail", "Trash"),
)


def _default_trash_for_host(host: str) -> str:
    h = host.lower()
    for needle, folder in _TRASH_DEFAULTS:
        if needle in h:
            return folder
    return "Trash"


@dataclass(frozen=True)
class ImapAccount:
    name: str
    email_address: str
    app_password: str
    host: str
    port: int = DEFAULT_IMAP_PORT
    mailbox: str = DEFAULT_MAILBOX
    trash_folder: str = "Trash"


def load_imap_accounts() -> list[ImapAccount]:
    """Load IMAP accounts from env + per-account JSON secrets.

    ``IMAP_ACCOUNTS`` is an optional comma-separated list of account names.
    Empty / unset means "no IMAP accounts" and returns ``[]`` — the Gmail
    path keeps working untouched.

    Each name maps to ``<IMAP_SECRETS_DIR>/<name>.json`` containing:
        {"email": "...", "app_password": "...", "host": "imap.mail.yahoo.com"}
    Optional: ``"port"`` (default 993), ``"mailbox"`` (default "INBOX").
    """
    raw = os.environ.get("IMAP_ACCOUNTS", "").strip()
    if not raw:
        return []

    secrets_dir = os.environ.get("IMAP_SECRETS_DIR", "").strip()
    if not secrets_dir:
        raise ValueError("IMAP_ACCOUNTS is set but IMAP_SECRETS_DIR is not")

    names = [n.strip() for n in raw.split(",") if n.strip()]
    if not names:
        raise ValueError("IMAP_ACCOUNTS is set but contains no names")

    sdir = Path(secrets_dir)
    accounts: list[ImapAccount] = []
    for name in names:
        path = sdir / f"{name}.json"
        if not path.exists():
            raise FileNotFoundError(
                f"No IMAP secrets for account '{name}' at {path}. "
                f"Create it with {{\"email\": ..., \"app_password\": ..., \"host\": ...}}"
            )
        data = json.loads(path.read_text())
        for required in ("email", "app_password", "host"):
            if not data.get(required):
                raise ValueError(f"IMAP secrets {path} missing required field '{required}'")
        host = data["host"]
        trash_folder = data.get("trash_folder") or _default_trash_for_host(host)
        accounts.append(
            ImapAccount(
                name=name,
                email_address=data["email"],
                app_password=data["app_password"],
                host=host,
                port=int(data.get("port", DEFAULT_IMAP_PORT)),
                mailbox=data.get("mailbox", DEFAULT_MAILBOX),
                trash_folder=trash_folder,
            )
        )
    return accounts


def _decode(value: str | None) -> str:
    if not value:
        return ""
    try:
        return str(make_header(decode_header(value)))
    except Exception:  # noqa: BLE001 — header decoding never blocks ingestion
        return value


def _first_plain_text(msg: Message) -> str:
    if msg.is_multipart():
        for part in msg.walk():
            if part.get_content_type() == "text/plain" and not part.get_filename():
                payload = part.get_payload(decode=True)
                if payload:
                    charset = part.get_content_charset() or "utf-8"
                    return payload.decode(charset, errors="replace")
        return ""
    if msg.get_content_type() == "text/plain":
        payload = msg.get_payload(decode=True)
        if payload:
            charset = msg.get_content_charset() or "utf-8"
            return payload.decode(charset, errors="replace")
    return ""


def _snippet(body: str, limit: int = 200) -> str:
    collapsed = " ".join(body.split())
    return collapsed[:limit]


def _received_at(msg: Message) -> datetime:
    date_hdr = msg.get("Date")
    if date_hdr:
        try:
            dt = parsedate_to_datetime(date_hdr)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc)
        except (TypeError, ValueError):
            pass
    return datetime.now(tz=timezone.utc)


def _to_email(raw_bytes: bytes, account_name: str, uid: str | None = None) -> Email:
    msg = email_lib.message_from_bytes(raw_bytes)
    body = _first_plain_text(msg)
    return Email(
        account=account_name,
        from_=_decode(msg.get("From")),
        subject=_decode(msg.get("Subject")),
        snippet=_snippet(body),
        body_text=body,
        received_at=_received_at(msg),
        uid=uid,
    )


def _imap_date_since(days: int = 1) -> str:
    # IMAP SINCE is exclusive on the date and ignores time, so subtract 1 day
    # to ensure messages from the last 24h are included.
    since_date = (datetime.now(tz=timezone.utc) - timedelta(days=days)).date()
    return since_date.strftime("%d-%b-%Y")


def fetch_unread_last_24h(account: ImapAccount) -> list[Email]:
    cutoff = datetime.now(tz=timezone.utc) - timedelta(days=1)
    with imaplib.IMAP4_SSL(account.host, account.port) as conn:
        conn.login(account.email_address, account.app_password)
        conn.select(account.mailbox, readonly=True)
        # UID SEARCH so the returned identifiers are stable across sessions
        # (sequence numbers are not — they re-shuffle as messages are added/removed).
        status, data = conn.uid("SEARCH", None, "UNSEEN", "SINCE", _imap_date_since(1))
        if status != "OK":
            raise RuntimeError(f"IMAP SEARCH failed for {account.name}: status={status} data={data!r}")
        uids = data[0].split() if data and data[0] else []

        emails: list[Email] = []
        for uid_bytes in uids:
            uid = uid_bytes.decode("ascii") if isinstance(uid_bytes, (bytes, bytearray)) else str(uid_bytes)
            status, fetched = conn.uid("FETCH", uid, "(RFC822)")
            if status != "OK" or not fetched or not fetched[0]:
                continue
            raw = fetched[0][1] if isinstance(fetched[0], tuple) else None
            if not isinstance(raw, (bytes, bytearray)):
                continue
            mail = _to_email(bytes(raw), account.name, uid=uid)
            # Tighten 24h window — SINCE is date-granular, so filter precisely here.
            if mail.received_at >= cutoff:
                emails.append(mail)
        try:
            conn.close()
        except imaplib.IMAP4.error:
            pass
        return emails


def _open_writable(account: ImapAccount) -> imaplib.IMAP4_SSL:
    conn = imaplib.IMAP4_SSL(account.host, account.port)
    conn.login(account.email_address, account.app_password)
    status, _ = conn.select(account.mailbox, readonly=False)
    if status != "OK":
        raise RuntimeError(f"IMAP SELECT {account.mailbox!r} failed for {account.name}")
    return conn


def mark_read(account: ImapAccount, uid: str) -> None:
    """Set the \\Seen flag on a message by UID."""
    conn = _open_writable(account)
    try:
        status, data = conn.uid("STORE", uid, "+FLAGS", "(\\Seen)")
        if status != "OK":
            raise RuntimeError(
                f"IMAP STORE \\Seen failed for {account.name} uid={uid}: status={status} data={data!r}"
            )
    finally:
        try:
            conn.close()
        except imaplib.IMAP4.error:
            pass
        conn.logout()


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


def trash(account: ImapAccount, uid: str) -> None:
    """Move a message to the account's Trash folder by UID."""
    conn = _open_writable(account)
    try:
        # Try MOVE first (RFC 6851 — atomic, supported by Gmail, Yahoo, Fastmail).
        status, data = conn.uid("MOVE", uid, account.trash_folder)
        if status == "OK":
            return
        # Fallback: COPY + STORE \Deleted + EXPUNGE.
        status, data = conn.uid("COPY", uid, account.trash_folder)
        if status != "OK":
            raise RuntimeError(
                f"IMAP COPY to {account.trash_folder!r} failed for {account.name} uid={uid}: "
                f"status={status} data={data!r}"
            )
        conn.uid("STORE", uid, "+FLAGS", "(\\Deleted)")
        conn.expunge()
    finally:
        try:
            conn.close()
        except imaplib.IMAP4.error:
            pass
        conn.logout()
