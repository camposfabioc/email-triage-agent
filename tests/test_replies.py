"""Phase 5.5 — replies handler (parser + dispatch + cron loop)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from emailtriage import replies as replies_mod
from emailtriage import state as state_mod
from emailtriage.classifier import OllamaConfig
from emailtriage.state import DigestItemRef, DigestState


def _ref(n: int, kind: str = "gmail", account: str = "personal") -> DigestItemRef:
    return DigestItemRef(
        n=n,
        account=account,
        kind=kind,
        message_id=f"g{n}" if kind == "gmail" else None,
        uid=str(n) if kind == "imap" else None,
        sender=f"sender{n}@x.com",
        subject=f"subj {n}",
    )


def _state(items, *, age_hours: float = 0.0) -> DigestState:
    sent = datetime.now(tz=timezone.utc) - timedelta(hours=age_hours)
    return DigestState(run_id="r", sent_at=sent, items=items)


# ---------- _parse_response ----------


def test_parse_response_filters_invalid_ids_and_ops():
    raw = '{"actions": [{"ids": [1, 2, 99], "op": "trash"}, {"ids": [3], "op": "spam"}], "unrecognized": []}'
    out = replies_mod._parse_response(raw, valid_ids={1, 2, 3})
    assert len(out.actions) == 1
    assert out.actions[0].op == "trash"
    assert out.actions[0].ids == [1, 2]
    assert out.unrecognized == ["spam"]


def test_parse_response_empty_plan():
    raw = '{"actions": [], "unrecognized": []}'
    out = replies_mod._parse_response(raw, valid_ids={1})
    assert out.actions == [] and out.unrecognized == []


# ---------- parse_command with Ollama mocked ----------


def test_parse_command_retries_then_returns_none(monkeypatch):
    calls = {"n": 0}

    def fake_call(cfg, system, user):
        calls["n"] += 1
        return "not json"

    monkeypatch.setattr(replies_mod, "_call_ollama", fake_call)
    out = replies_mod.parse_command("oi", [_ref(1)], cfg=OllamaConfig(host="x", model="m"))
    assert out is None
    assert calls["n"] == 2


def test_parse_command_happy(monkeypatch):
    def fake_call(cfg, system, user):
        assert "#1" in user and "sender1" in user
        return '{"actions": [{"ids": [1], "op": "trash"}], "unrecognized": []}'

    monkeypatch.setattr(replies_mod, "_call_ollama", fake_call)
    out = replies_mod.parse_command("trash 1", [_ref(1)], cfg=OllamaConfig(host="x", model="m"))
    assert out is not None
    assert out.actions[0].op == "trash"


# ---------- _dispatch_one ----------


def test_dispatch_gmail_trash(monkeypatch):
    calls = []
    monkeypatch.setattr(replies_mod, "gmail_trash", lambda acc, mid: calls.append(("trash", acc.name, mid)))
    monkeypatch.setattr(replies_mod, "gmail_mark_read", lambda acc, mid: calls.append(("read", acc.name, mid)))

    class FakeAcct:
        name = "personal"

    cache = replies_mod._AccountCache(gmail={"personal": FakeAcct()}, imap={})
    replies_mod._dispatch_one(_ref(1, "gmail", "personal"), "trash", cache)
    replies_mod._dispatch_one(_ref(1, "gmail", "personal"), "read", cache)
    assert calls == [("trash", "personal", "g1"), ("read", "personal", "g1")]


def test_dispatch_imap_trash(monkeypatch):
    calls = []
    monkeypatch.setattr(replies_mod, "imap_trash", lambda acc, uid: calls.append(("trash", acc.name, uid)))
    monkeypatch.setattr(replies_mod, "imap_mark_read", lambda acc, uid: calls.append(("read", acc.name, uid)))

    class FakeAcct:
        name = "yahoo"

    cache = replies_mod._AccountCache(gmail={}, imap={"yahoo": FakeAcct()})
    replies_mod._dispatch_one(_ref(7, "imap", "yahoo"), "trash", cache)
    assert calls == [("trash", "yahoo", "7")]


def test_dispatch_missing_account_raises():
    cache = replies_mod._AccountCache(gmail={}, imap={})
    with pytest.raises(RuntimeError, match="not configured"):
        replies_mod._dispatch_one(_ref(1, "gmail", "ghost"), "trash", cache)


# ---------- main() loop integration ----------


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("STATE_DIR", str(tmp_path))
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "42")
    monkeypatch.setattr(replies_mod, "load_dotenv", lambda *a, **kw: False)
    return tmp_path


def _seed_state(refs, *, age_hours: float = 0.0):
    sent = datetime.now(tz=timezone.utc) - timedelta(hours=age_hours)
    import json
    payload = {
        "version": 1,
        "run_id": "r",
        "sent_at": sent.isoformat(),
        "items": [r.__dict__ for r in refs],
    }
    path = state_mod._digest_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload))


def test_main_exits_when_no_state(env, monkeypatch):
    monkeypatch.setattr(replies_mod, "get_updates", lambda offset: pytest.fail("should not poll"))
    assert replies_mod.main() == 0


def test_main_skips_when_stale(env, monkeypatch):
    _seed_state([_ref(1)], age_hours=72)
    monkeypatch.setattr(replies_mod, "get_updates", lambda offset: pytest.fail("should not poll"))
    assert replies_mod.main() == 0


def test_main_skips_wrong_chat_id(env, monkeypatch):
    _seed_state([_ref(1)])
    sent_acks = []
    monkeypatch.setattr(
        replies_mod,
        "get_updates",
        lambda offset: [
            {"update_id": 10, "message": {"chat": {"id": 999}, "text": "trash 1"}}
        ],
    )
    monkeypatch.setattr(replies_mod, "send", lambda t: sent_acks.append(t))
    monkeypatch.setattr(
        replies_mod,
        "_load_accounts_cached",
        lambda: replies_mod._AccountCache(gmail={}, imap={}),
    )

    assert replies_mod.main() == 0
    assert sent_acks == []
    # offset still advances past the ignored update
    assert state_mod.read_offset() == 11


def test_main_dispatches_and_acks(env, monkeypatch):
    _seed_state([_ref(1, "gmail", "personal"), _ref(2, "gmail", "personal")])

    class FakeAcct:
        name = "personal"

    monkeypatch.setattr(
        replies_mod,
        "_load_accounts_cached",
        lambda: replies_mod._AccountCache(gmail={"personal": FakeAcct()}, imap={}),
    )
    monkeypatch.setattr(
        replies_mod,
        "get_updates",
        lambda offset: [
            {"update_id": 5, "message": {"chat": {"id": 42}, "text": "trash 1 e 2"}}
        ],
    )
    monkeypatch.setattr(replies_mod, "parse_command", lambda text, items, cfg=None: replies_mod.ParsedCommand(
        actions=[replies_mod.Action(op="trash", ids=[1, 2])], unrecognized=[]
    ))
    trashed = []
    monkeypatch.setattr(replies_mod, "gmail_trash", lambda acc, mid: trashed.append(mid))
    acks = []
    monkeypatch.setattr(replies_mod, "send", lambda t: acks.append(t))

    rc = replies_mod.main()
    assert rc == 0
    assert sorted(trashed) == ["g1", "g2"]
    assert len(acks) == 1
    assert acks[0].startswith("✅")
    assert state_mod.read_offset() == 6


def test_main_partial_failure_reports_warning(env, monkeypatch):
    _seed_state([_ref(1, "gmail", "personal"), _ref(2, "gmail", "personal")])

    class FakeAcct:
        name = "personal"

    monkeypatch.setattr(
        replies_mod,
        "_load_accounts_cached",
        lambda: replies_mod._AccountCache(gmail={"personal": FakeAcct()}, imap={}),
    )
    monkeypatch.setattr(
        replies_mod,
        "get_updates",
        lambda offset: [{"update_id": 1, "message": {"chat": {"id": 42}, "text": "x"}}],
    )
    monkeypatch.setattr(replies_mod, "parse_command", lambda text, items, cfg=None: replies_mod.ParsedCommand(
        actions=[replies_mod.Action(op="trash", ids=[1, 2])], unrecognized=[]
    ))

    def flaky_trash(acc, mid):
        if mid == "g2":
            raise RuntimeError("API down")

    monkeypatch.setattr(replies_mod, "gmail_trash", flaky_trash)
    acks = []
    monkeypatch.setattr(replies_mod, "send", lambda t: acks.append(t))

    replies_mod.main()
    assert len(acks) == 1
    assert acks[0].startswith("⚠️")
    assert "#2" in acks[0]
