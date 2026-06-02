"""Phase 1 unit tests — Gmail client (mocked, no network)."""

from __future__ import annotations

import base64
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from emailtriage import gmail_client
from emailtriage.gmail_client import Account, Email, fetch_unread_last_24h, load_accounts


def _b64(text: str) -> str:
    return base64.urlsafe_b64encode(text.encode("utf-8")).decode("ascii")


def _make_payload(
    msg_id: str,
    headers: list[dict],
    parts: list[dict] | None = None,
    body_data: str | None = None,
    mime: str = "text/plain",
    snippet: str = "",
    internal_date_ms: int = 1716000000000,
) -> dict:
    payload: dict = {"headers": headers, "mimeType": mime}
    if parts is not None:
        payload["parts"] = parts
        payload["mimeType"] = "multipart/alternative"
    elif body_data is not None:
        payload["body"] = {"data": body_data}
    return {
        "id": msg_id,
        "snippet": snippet,
        "internalDate": str(internal_date_ms),
        "payload": payload,
    }


def _fake_service(list_responses: list[dict], get_responses: dict[str, dict]) -> MagicMock:
    """Build a MagicMock that mimics service.users().messages().list/get().execute()."""
    messages = MagicMock()

    list_iter = iter(list_responses)

    def list_call(**kwargs):
        exec_mock = MagicMock()
        exec_mock.execute.return_value = next(list_iter)
        return exec_mock

    def get_call(userId, id, format):
        exec_mock = MagicMock()
        exec_mock.execute.return_value = get_responses[id]
        return exec_mock

    messages.list.side_effect = list_call
    messages.get.side_effect = get_call

    users = MagicMock()
    users.messages.return_value = messages
    service = MagicMock()
    service.users.return_value = users
    return service


@pytest.fixture
def account(tmp_path: Path) -> Account:
    return Account(
        name="personal",
        credentials_path=tmp_path / "credentials.json",
        token_path=tmp_path / "personal.json",
    )


# --- load_accounts ---


def test_load_accounts_parses_multiple_with_whitespace(monkeypatch, tmp_path):
    monkeypatch.setenv("GMAIL_ACCOUNTS", " personal , work ")
    monkeypatch.setenv("GMAIL_CREDENTIALS_PATH", str(tmp_path / "credentials.json"))
    monkeypatch.setenv("GMAIL_TOKEN_DIR", str(tmp_path / "tokens"))

    accounts = load_accounts()
    assert [a.name for a in accounts] == ["personal", "work"]
    assert accounts[0].token_path == tmp_path / "tokens" / "personal.json"
    assert accounts[1].token_path == tmp_path / "tokens" / "work.json"
    assert all(a.credentials_path == tmp_path / "credentials.json" for a in accounts)


def test_load_accounts_missing_env_raises(monkeypatch, tmp_path):
    monkeypatch.delenv("GMAIL_ACCOUNTS", raising=False)
    monkeypatch.setenv("GMAIL_CREDENTIALS_PATH", str(tmp_path / "credentials.json"))
    monkeypatch.setenv("GMAIL_TOKEN_DIR", str(tmp_path / "tokens"))
    with pytest.raises(ValueError, match="GMAIL_ACCOUNTS"):
        load_accounts()


def test_load_accounts_empty_string_raises(monkeypatch, tmp_path):
    monkeypatch.setenv("GMAIL_ACCOUNTS", "  ,  ")
    monkeypatch.setenv("GMAIL_CREDENTIALS_PATH", str(tmp_path / "credentials.json"))
    monkeypatch.setenv("GMAIL_TOKEN_DIR", str(tmp_path / "tokens"))
    with pytest.raises(ValueError):
        load_accounts()


# --- fetch_unread_last_24h ---


def test_fetch_empty_result(monkeypatch, account):
    service = _fake_service(list_responses=[{}], get_responses={})
    monkeypatch.setattr(gmail_client, "_build_service", lambda a: service)

    result = fetch_unread_last_24h(account)
    assert result == []


def test_fetch_single_plain_text_email(monkeypatch, account):
    payload = _make_payload(
        "m1",
        headers=[{"name": "From", "value": "Alice <a@x.com>"}, {"name": "Subject", "value": "Hi"}],
        body_data=_b64("hello world"),
        mime="text/plain",
        snippet="hello",
        internal_date_ms=1_716_000_000_000,
    )
    service = _fake_service(
        list_responses=[{"messages": [{"id": "m1"}]}],
        get_responses={"m1": payload},
    )
    monkeypatch.setattr(gmail_client, "_build_service", lambda a: service)

    [email] = fetch_unread_last_24h(account)
    assert isinstance(email, Email)
    assert email.account == "personal"
    assert email.from_ == "Alice <a@x.com>"
    assert email.subject == "Hi"
    assert email.snippet == "hello"
    assert email.body_text == "hello world"
    assert email.received_at.tzinfo is not None
    assert int(email.received_at.timestamp() * 1000) == 1_716_000_000_000


def test_fetch_html_only_email_has_empty_body(monkeypatch, account):
    payload = _make_payload(
        "m1",
        headers=[{"name": "From", "value": "Bob <b@x.com>"}, {"name": "Subject", "value": "HTML"}],
        body_data=_b64("<p>hi</p>"),
        mime="text/html",
    )
    service = _fake_service(
        list_responses=[{"messages": [{"id": "m1"}]}],
        get_responses={"m1": payload},
    )
    monkeypatch.setattr(gmail_client, "_build_service", lambda a: service)

    [email] = fetch_unread_last_24h(account)
    assert email.body_text == ""
    assert email.from_ == "Bob <b@x.com>"
    assert email.subject == "HTML"


def test_fetch_multipart_prefers_plain(monkeypatch, account):
    payload = _make_payload(
        "m1",
        headers=[{"name": "From", "value": "C"}, {"name": "Subject", "value": "Mixed"}],
        parts=[
            {"mimeType": "text/html", "body": {"data": _b64("<p>html</p>")}},
            {"mimeType": "text/plain", "body": {"data": _b64("plain wins")}},
        ],
    )
    service = _fake_service(
        list_responses=[{"messages": [{"id": "m1"}]}],
        get_responses={"m1": payload},
    )
    monkeypatch.setattr(gmail_client, "_build_service", lambda a: service)

    [email] = fetch_unread_last_24h(account)
    assert email.body_text == "plain wins"


def test_fetch_pagination(monkeypatch, account):
    payloads = {
        "m1": _make_payload("m1", [{"name": "From", "value": "1"}], body_data=_b64("one")),
        "m2": _make_payload("m2", [{"name": "From", "value": "2"}], body_data=_b64("two")),
        "m3": _make_payload("m3", [{"name": "From", "value": "3"}], body_data=_b64("three")),
    }
    service = _fake_service(
        list_responses=[
            {"messages": [{"id": "m1"}, {"id": "m2"}], "nextPageToken": "tok"},
            {"messages": [{"id": "m3"}]},
        ],
        get_responses=payloads,
    )
    monkeypatch.setattr(gmail_client, "_build_service", lambda a: service)

    result = fetch_unread_last_24h(account)
    assert [e.from_ for e in result] == ["1", "2", "3"]


def test_fetch_captures_gmail_id(monkeypatch, account):
    payload = _make_payload(
        "abc123",
        headers=[{"name": "From", "value": "X"}, {"name": "Subject", "value": "y"}],
        body_data=_b64("body"),
    )
    service = _fake_service(
        list_responses=[{"messages": [{"id": "abc123"}]}],
        get_responses={"abc123": payload},
    )
    monkeypatch.setattr(gmail_client, "_build_service", lambda a: service)
    [email] = fetch_unread_last_24h(account)
    assert email.gmail_id == "abc123"
    assert email.uid is None


def test_trash_calls_messages_trash(monkeypatch, account):
    messages = MagicMock()
    trash_exec = MagicMock()
    messages.trash.return_value = trash_exec
    users = MagicMock()
    users.messages.return_value = messages
    service = MagicMock()
    service.users.return_value = users
    monkeypatch.setattr(gmail_client, "_build_service", lambda a: service)

    gmail_client.trash(account, "mid-1")
    messages.trash.assert_called_once_with(userId="me", id="mid-1")
    trash_exec.execute.assert_called_once()


def test_mark_read_removes_unread_label(monkeypatch, account):
    messages = MagicMock()
    mod_exec = MagicMock()
    messages.modify.return_value = mod_exec
    users = MagicMock()
    users.messages.return_value = messages
    service = MagicMock()
    service.users.return_value = users
    monkeypatch.setattr(gmail_client, "_build_service", lambda a: service)

    gmail_client.mark_read(account, "mid-9")
    messages.modify.assert_called_once_with(
        userId="me", id="mid-9", body={"removeLabelIds": ["UNREAD"]}
    )
    mod_exec.execute.assert_called_once()


def test_fetch_missing_subject_header(monkeypatch, account):
    payload = _make_payload(
        "m1",
        headers=[{"name": "From", "value": "D"}],
        body_data=_b64("body"),
    )
    service = _fake_service(
        list_responses=[{"messages": [{"id": "m1"}]}],
        get_responses={"m1": payload},
    )
    monkeypatch.setattr(gmail_client, "_build_service", lambda a: service)

    [email] = fetch_unread_last_24h(account)
    assert email.subject == ""
    assert email.from_ == "D"
