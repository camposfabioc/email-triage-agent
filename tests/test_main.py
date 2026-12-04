"""Phase 5 unit tests — main.py orchestration (mocked stages, no I/O)."""

from __future__ import annotations

import io
import json
import logging
from datetime import datetime, timezone
from pathlib import Path

import pytest

from emailtriage import main as main_module
from emailtriage.classifier import Classification
from emailtriage.gmail_client import Account, Email
from emailtriage.telegram_client import TelegramSendError


def _account(name: str) -> Account:
    return Account(
        name=name,
        credentials_path=Path("/dev/null"),
        token_path=Path(f"/dev/null/{name}.json"),
    )


def _email(account: str, subject: str = "subj") -> Email:
    return Email(
        account=account,
        from_="sender@example.com",
        subject=subject,
        snippet="snip",
        body_text="body",
        received_at=datetime(2026, 5, 29, 6, 0, tzinfo=timezone.utc),
    )


@pytest.fixture
def stub(monkeypatch):
    """Stub every module-level dependency main() touches and capture log output.

    Returns a recorder dict that tests configure (``accounts``, ``fetched``,
    ``classify_results``, etc.) and inspect (``digest_calls``, ``send_calls``,
    ``events``).
    """
    recorder = {
        "accounts": [],
        "load_accounts_exc": None,
        "fetched": {},                # name -> list[Email] or Exception
        "classify_results": [],       # consumed left-to-right per classify() call
        "classify_raises_on_subject": None,  # raise RuntimeError when email.subject matches
        "classify_count": 0,
        "build_digest_exc": None,
        "build_digest_chunks": None,  # if set, override formatter output
        "send_digest_exc": None,
        "send_exc": None,
        "digest_calls": [],
        "send_calls": [],
        "log_stream": io.StringIO(),
    }

    def fake_load_dotenv(*a, **kw):
        return False

    def fake_load_accounts():
        if recorder["load_accounts_exc"] is not None:
            raise recorder["load_accounts_exc"]
        return list(recorder["accounts"])

    def fake_fetch(account):
        result = recorder["fetched"].get(account.name)
        if isinstance(result, Exception):
            raise result
        return list(result or [])

    def fake_classify(email):
        recorder["classify_count"] += 1
        if recorder["classify_raises_on_subject"] == email.subject:
            raise RuntimeError("classify boom")
        if recorder["classify_results"]:
            return recorder["classify_results"].pop(0)
        return Classification(category="NOISE", summary="default")

    def fake_build_digest(items):
        if recorder["build_digest_exc"] is not None:
            raise recorder["build_digest_exc"]
        if recorder["build_digest_chunks"] is not None:
            return list(recorder["build_digest_chunks"])
        return [f"digest:{len(items)}"]

    def fake_send_digest(chunks):
        recorder["digest_calls"].append(list(chunks))
        if recorder["send_digest_exc"] is not None:
            raise recorder["send_digest_exc"]

    def fake_send(text):
        recorder["send_calls"].append(text)
        if recorder["send_exc"] is not None:
            raise recorder["send_exc"]

    monkeypatch.setattr(main_module, "load_dotenv", fake_load_dotenv)
    monkeypatch.setattr(main_module, "load_accounts", fake_load_accounts)
    monkeypatch.setattr(main_module, "fetch_unread_last_24h", fake_fetch)
    monkeypatch.setattr(main_module, "load_imap_accounts", lambda: [])
    monkeypatch.setattr(main_module, "classify", fake_classify)
    monkeypatch.setattr(main_module, "build_digest", fake_build_digest)
    monkeypatch.setattr(main_module, "send_digest", fake_send_digest)
    monkeypatch.setattr(main_module, "send", fake_send)

    # Reset the emailtriage logger and install a list-capturing handler that
    # writes JSON-lines into the recorder's stream so we can parse events.
    root = logging.getLogger("emailtriage")
    saved_handlers = root.handlers[:]
    saved_level = root.level
    saved_propagate = root.propagate
    root.handlers.clear()

    handler = logging.StreamHandler(recorder["log_stream"])
    handler.setFormatter(main_module._JsonFormatter())
    handler._emailtriage_json = True  # prevent _configure_logging from re-adding
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    root.propagate = False

    yield recorder

    root.handlers.clear()
    for h in saved_handlers:
        root.addHandler(h)
    root.setLevel(saved_level)
    root.propagate = saved_propagate


def _events(stub) -> list[dict]:
    lines = [ln for ln in stub["log_stream"].getvalue().splitlines() if ln.strip()]
    return [json.loads(ln) for ln in lines]


def _names(events) -> list[str]:
    return [e["event"] for e in events]


# ---------- happy path ----------


def test_happy_path_two_accounts(stub):
    stub["accounts"] = [_account("personal"), _account("work")]
    stub["fetched"] = {
        "personal": [_email("personal", "a"), _email("personal", "b")],
        "work": [_email("work", "c")],
    }
    stub["classify_results"] = [
        Classification(category="ACTION", summary="s1"),
        Classification(category="FYI", summary="s2"),
        Classification(category="NOISE", summary="s3"),
    ]

    rc = main_module.main()

    assert rc == 0
    assert len(stub["digest_calls"]) == 1
    assert stub["digest_calls"][0] == ["digest:3"]
    assert stub["send_calls"] == []  # no alert
    events = _events(stub)
    names = _names(events)
    # Required events appear in order
    assert names[0] == "run_started"
    assert "accounts_loaded" in names
    assert names.count("account_fetch_ok") == 2
    assert names.count("account_classify_ok") == 2
    assert "digest_built" in names
    assert "digest_sent" in names
    finished = events[-1]
    assert finished["event"] == "run_finished"
    assert finished["exit_code"] == 0
    assert finished["classified_total"] == 3
    assert finished["failed_account_count"] == 0


# ---------- empty-day heartbeat ----------


def test_empty_day_heartbeat(stub):
    stub["accounts"] = [_account("personal")]
    stub["fetched"] = {"personal": []}

    rc = main_module.main()

    assert rc == 0
    assert stub["digest_calls"] == [["digest:0"]]
    assert stub["send_calls"] == []
    finished = _events(stub)[-1]
    assert finished["classified_total"] == 0


# ---------- partial failures ----------


def test_one_account_fetch_fails(stub):
    stub["accounts"] = [_account("a"), _account("b")]
    stub["fetched"] = {
        "a": RuntimeError("auth expired"),
        "b": [_email("b", "x")],
    }
    stub["classify_results"] = [Classification(category="ACTION", summary="s")]

    rc = main_module.main()

    assert rc == 1
    assert stub["digest_calls"] == [["digest:1"]]
    assert stub["send_calls"] == ["EmailTriage — failed accounts: a — see logs"]
    names = _names(_events(stub))
    assert "account_fetch_failed" in names
    assert "partial_failure_alert_sent" in names
    finished = _events(stub)[-1]
    assert finished["exit_code"] == 1
    assert finished["failed_account_count"] == 1
    assert finished["classified_total"] == 1


def test_one_account_classify_fails_mid_loop(stub):
    stub["accounts"] = [_account("a"), _account("b")]
    stub["fetched"] = {
        "a": [_email("a", "ok"), _email("a", "boom")],
        "b": [_email("b", "fine")],
    }
    stub["classify_raises_on_subject"] = "boom"
    stub["classify_results"] = [
        Classification(category="ACTION", summary="s1"),
        Classification(category="FYI", summary="s2"),  # for B's "fine"
    ]

    rc = main_module.main()

    assert rc == 1
    # Only account B's items make it into the digest; A is recorded as failed
    # (no partial-account inclusion).
    assert stub["digest_calls"] == [["digest:1"]]
    assert stub["send_calls"] == ["EmailTriage — failed accounts: a — see logs"]
    names = _names(_events(stub))
    assert "account_classify_failed" in names


def test_all_accounts_fail(stub):
    stub["accounts"] = [_account("a"), _account("b")]
    stub["fetched"] = {
        "a": RuntimeError("fail-a"),
        "b": RuntimeError("fail-b"),
    }

    rc = main_module.main()

    assert rc == 1
    # Empty digest still built and sent.
    assert stub["digest_calls"] == [["digest:0"]]
    assert stub["send_calls"] == ["EmailTriage — failed accounts: a, b — see logs"]
    finished = _events(stub)[-1]
    assert finished["failed_account_count"] == 2
    assert finished["classified_total"] == 0


# ---------- config error path ----------


def test_load_accounts_raises_value_error(stub, capsys):
    stub["load_accounts_exc"] = ValueError("GMAIL_ACCOUNTS is not set")

    rc = main_module.main()

    assert rc == 2
    assert stub["digest_calls"] == []
    assert stub["send_calls"] == []
    err = capsys.readouterr().err
    assert "Configuration error" in err
    assert "GMAIL_ACCOUNTS" in err
    names = _names(_events(stub))
    assert "config_error" in names
    assert "digest_built" not in names


# ---------- digest send failure ----------


def test_send_digest_failure_triggers_alert(stub):
    stub["accounts"] = [_account("a")]
    stub["fetched"] = {"a": [_email("a")]}
    stub["classify_results"] = [Classification(category="FYI", summary="s")]
    stub["send_digest_exc"] = TelegramSendError("HTTP 503 after 3 attempts")

    rc = main_module.main()

    assert rc == 1
    assert len(stub["digest_calls"]) == 1  # no orchestrator retry
    assert len(stub["send_calls"]) == 1
    alert = stub["send_calls"][0]
    assert alert.startswith("EmailTriage failed: send_digest — TelegramSendError:")
    assert "HTTP 503" in alert
    names = _names(_events(stub))
    assert "digest_send_failed" in names
    assert "alert_sent" in names


def test_send_digest_failure_and_alert_failure_both_swallowed(stub):
    stub["accounts"] = [_account("a")]
    stub["fetched"] = {"a": []}
    stub["send_digest_exc"] = TelegramSendError("digest dead")
    stub["send_exc"] = TelegramSendError("alert dead too")

    # Should not raise.
    rc = main_module.main()

    assert rc == 1
    names = _names(_events(stub))
    assert "alert_failed" in names
    assert "alert_sent" not in names


# ---------- unexpected exception path ----------


def test_unexpected_exception_in_build_digest(stub):
    stub["accounts"] = [_account("a")]
    stub["fetched"] = {"a": []}
    stub["build_digest_exc"] = RuntimeError("formatter blew up")

    rc = main_module.main()

    assert rc == 1
    assert stub["digest_calls"] == []
    assert len(stub["send_calls"]) == 1
    assert stub["send_calls"][0].startswith(
        "EmailTriage failed: unexpected — RuntimeError:"
    )
    names = _names(_events(stub))
    assert "run_failed" in names
    assert "alert_sent" in names


# ---------- logging shape ----------


def test_log_lines_are_json_with_required_keys(stub):
    stub["accounts"] = [_account("a")]
    stub["fetched"] = {"a": []}

    main_module.main()

    events = _events(stub)
    assert events  # non-empty
    for ev in events:
        assert "event" in ev
        assert "ts" in ev
        assert "level" in ev
    started = next(e for e in events if e["event"] == "run_started")
    assert "run_id" in started


def test_run_id_stable_across_events(stub):
    stub["accounts"] = [_account("a")]
    stub["fetched"] = {"a": [_email("a")]}
    stub["classify_results"] = [Classification(category="FYI", summary="s")]

    main_module.main()

    events = _events(stub)
    run_ids = {e.get("run_id") for e in events if "run_id" in e}
    assert len(run_ids) == 1
    assert next(iter(run_ids))  # non-empty


def test_no_orchestrator_level_retry_on_send_digest_failure(stub):
    stub["accounts"] = [_account("a")]
    stub["fetched"] = {"a": []}
    stub["send_digest_exc"] = TelegramSendError("nope")

    main_module.main()

    # Exactly one send_digest attempt — orchestrator does not retry.
    assert len(stub["digest_calls"]) == 1
