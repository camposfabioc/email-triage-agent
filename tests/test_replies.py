"""Phase 7 — deterministic regex reply parser + dispatch + cron loop."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from emailtriage import replies as replies_mod
from emailtriage import state as state_mod
from emailtriage.state import DigestItemRef, DigestState


def _ref(
    n: int,
    kind: str = "gmail",
    account: str = "personal",
    category: str = "ACTION",
    summary: str = "resumo",
) -> DigestItemRef:
    return DigestItemRef(
        n=n,
        account=account,
        kind=kind,
        message_id=f"g{n}" if kind == "gmail" else None,
        uid=str(n) if kind == "imap" else None,
        sender=f"sender{n}@x.com",
        subject=f"subj {n}",
        category=category,
        summary=summary,
    )


def _state(items, *, age_hours: float = 0.0) -> DigestState:
    sent = datetime.now(tz=timezone.utc) - timedelta(hours=age_hours)
    return DigestState(run_id="r", sent_at=sent, items=items)


# ---------- _parse_regex ----------

_IDS = set(range(1, 15))


def test_parse_regex_long_list():
    out = replies_mod._parse_regex("apagar 2,3,4,5,6,8 e 13", _IDS)
    assert len(out.actions) == 1
    assert out.actions[0].op == "trash"
    assert set(out.actions[0].ids) == {2, 3, 4, 5, 6, 8, 13}


def test_parse_regex_multi_op_single_line():
    out = replies_mod._parse_regex("favoritar 1 e 3, apagar 4", _IDS)
    ops = {a.op: set(a.ids) for a in out.actions}
    assert ops["star"] == {1, 3}
    assert ops["trash"] == {4}


def test_parse_regex_multiline():
    out = replies_mod._parse_regex("apagar 2,3\nfavoritar 5", _IDS)
    ops = {a.op: set(a.ids) for a in out.actions}
    assert ops["trash"] == {2, 3}
    assert ops["star"] == {5}


def test_parse_regex_multiline_three_ops():
    out = replies_mod._parse_regex("apagar 1\nfavoritar 2\nler 3", _IDS)
    ops = {a.op: set(a.ids) for a in out.actions}
    assert ops["trash"] == {1}
    assert ops["star"] == {2}
    assert ops["read"] == {3}


def test_parse_regex_tudo():
    ids = {1, 2, 3}
    out = replies_mod._parse_regex("apagar tudo", ids)
    assert out.actions[0].op == "trash"
    assert set(out.actions[0].ids) == {1, 2, 3}


def test_parse_regex_read_marcar_como_lido():
    out = replies_mod._parse_regex("marcar como lido 1 e 2", _IDS)
    assert out.actions[0].op == "read"
    assert set(out.actions[0].ids) == {1, 2}


def test_parse_regex_read_marcar_number_in_middle():
    out = replies_mod._parse_regex("marcar 1 como lido", _IDS)
    assert out.actions[0].op == "read"
    assert out.actions[0].ids == [1]


def test_parse_regex_read_ler():
    out = replies_mod._parse_regex("ler 3", _IDS)
    assert out.actions[0].op == "read"
    assert out.actions[0].ids == [3]


def test_parse_regex_invalid_ids_filtered():
    out = replies_mod._parse_regex("apagar 1,99", {1, 2, 3})
    assert out.actions[0].ids == [1]


def test_parse_regex_unrecognized_returns_empty():
    out = replies_mod._parse_regex("esse email é spam", _IDS)
    assert out.actions == []
    assert out.unrecognized == []


def test_parse_regex_duplicate_ids():
    out = replies_mod._parse_regex("apagar 2 e 2 e 3", _IDS)
    assert out.actions[0].ids == [2, 3]


def test_parse_regex_star_aliases():
    for kw in ("favoritar", "estrelar", "star"):
        out = replies_mod._parse_regex(f"{kw} 1", _IDS)
        assert out.actions[0].op == "star", kw


def test_parse_regex_trash_aliases():
    for kw in ("apagar", "deletar", "delete", "trash"):
        out = replies_mod._parse_regex(f"{kw} 1", _IDS)
        assert out.actions[0].op == "trash", kw


# ---------- parse_command ----------


def test_parse_command_returns_parsed_command():
    items = [_ref(1), _ref(2)]
    out = replies_mod.parse_command("apagar 1", items)
    assert isinstance(out, replies_mod.ParsedCommand)
    assert out.actions[0].op == "trash"
    assert out.actions[0].ids == [1]


def test_parse_command_never_returns_none():
    items = [_ref(1)]
    out = replies_mod.parse_command("não faz nada", items)
    assert out is not None
    assert out.actions == []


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


def test_dispatch_star_gmail(monkeypatch):
    calls = []
    monkeypatch.setattr(replies_mod, "gmail_star", lambda acc, mid: calls.append(("star", acc.name, mid)))

    class FakeAcct:
        name = "personal"

    cache = replies_mod._AccountCache(gmail={"personal": FakeAcct()}, imap={})
    replies_mod._dispatch_one(_ref(3, "gmail", "personal"), "star", cache)
    assert calls == [("star", "personal", "g3")]


def test_dispatch_star_imap(monkeypatch):
    calls = []
    monkeypatch.setattr(replies_mod, "imap_star", lambda acc, uid: calls.append(("star", acc.name, uid)))

    class FakeAcct:
        name = "yahoo"

    cache = replies_mod._AccountCache(gmail={}, imap={"yahoo": FakeAcct()})
    replies_mod._dispatch_one(_ref(5, "imap", "yahoo"), "star", cache)
    assert calls == [("star", "yahoo", "5")]


# ---------- _summarize ----------


def test_summarize_includes_star():
    ack = replies_mod._summarize({"star": [3, 4]}, [], [])
    assert "favoritado" in ack
    assert "#3" in ack and "#4" in ack
    assert ack.startswith("✅")


# ---------- _process_message ----------


def test_process_message_no_success_on_zero_actions():
    state = _state([_ref(1)])
    cache = replies_mod._AccountCache(gmail={}, imap={})
    _ack, had_successes = replies_mod._process_message("olá", state, cache, run_id="r")
    assert had_successes is False


def test_process_message_had_successes_true_on_action(monkeypatch):
    monkeypatch.setattr(replies_mod, "gmail_mark_read", lambda acc, mid: None)

    class FakeAcct:
        name = "personal"

    state = _state([_ref(1)])
    cache = replies_mod._AccountCache(gmail={"personal": FakeAcct()}, imap={})
    _ack, had_successes = replies_mod._process_message("ler 1", state, cache, run_id="r")
    assert had_successes is True


def test_process_message_no_success_when_id_out_of_range():
    state = _state([_ref(1)])  # valid_ids = {1}
    cache = replies_mod._AccountCache(gmail={}, imap={})
    _ack, had_successes = replies_mod._process_message("apagar 99", state, cache, run_id="r")
    assert had_successes is False


def test_process_message_help_text_on_unrecognized():
    state = _state([_ref(1)])
    cache = replies_mod._AccountCache(gmail={}, imap={})
    ack, _ = replies_mod._process_message("nada aqui", state, cache, run_id="r")
    assert "apagar" in ack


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
    monkeypatch.setattr(replies_mod, "parse_command", lambda text, items: replies_mod.ParsedCommand(
        actions=[replies_mod.Action(op="trash", ids=[1, 2])], unrecognized=[]
    ))
    trashed = []
    monkeypatch.setattr(replies_mod, "gmail_trash", lambda acc, mid: trashed.append(mid))
    acks = []
    monkeypatch.setattr(replies_mod, "send", lambda t: acks.append(t))
    triggered = []
    monkeypatch.setattr(replies_mod, "_trigger_main_run", lambda: triggered.append(1))

    rc = replies_mod.main()
    assert rc == 0
    assert sorted(trashed) == ["g1", "g2"]
    assert len(acks) == 1
    assert acks[0].startswith("✅")
    assert len(triggered) == 1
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
    monkeypatch.setattr(replies_mod, "parse_command", lambda text, items: replies_mod.ParsedCommand(
        actions=[replies_mod.Action(op="trash", ids=[1, 2])], unrecognized=[]
    ))

    def flaky_trash(acc, mid):
        if mid == "g2":
            raise RuntimeError("API down")

    monkeypatch.setattr(replies_mod, "gmail_trash", flaky_trash)
    acks = []
    triggered = []
    monkeypatch.setattr(replies_mod, "send", lambda t: acks.append(t))
    monkeypatch.setattr(replies_mod, "_trigger_main_run", lambda: triggered.append(1))

    replies_mod.main()
    assert len(acks) == 1
    assert acks[0].startswith("⚠️")
    assert "#2" in acks[0]
    assert len(triggered) == 1


def test_main_triggers_run_after_success(env, monkeypatch):
    _seed_state([_ref(1)])

    class FakeAcct:
        name = "personal"

    monkeypatch.setattr(replies_mod, "_load_accounts_cached",
        lambda: replies_mod._AccountCache(gmail={"personal": FakeAcct()}, imap={}))
    monkeypatch.setattr(replies_mod, "get_updates",
        lambda offset: [{"update_id": 1, "message": {"chat": {"id": 42}, "text": "trash 1"}}])
    monkeypatch.setattr(replies_mod, "parse_command", lambda text, items:
        replies_mod.ParsedCommand(actions=[replies_mod.Action(op="trash", ids=[1])], unrecognized=[]))
    monkeypatch.setattr(replies_mod, "gmail_trash", lambda acc, mid: None)
    monkeypatch.setattr(replies_mod, "send", lambda t: None)
    triggered = []
    monkeypatch.setattr(replies_mod, "_trigger_main_run", lambda: triggered.append(1))

    replies_mod.main()
    assert len(triggered) == 1


def test_main_no_trigger_when_no_success(env, monkeypatch):
    _seed_state([_ref(1)])
    monkeypatch.setattr(replies_mod, "_load_accounts_cached",
        lambda: replies_mod._AccountCache(gmail={}, imap={}))
    monkeypatch.setattr(replies_mod, "get_updates",
        lambda offset: [{"update_id": 1, "message": {"chat": {"id": 42}, "text": "olá"}}])
    monkeypatch.setattr(replies_mod, "parse_command", lambda text, items:
        replies_mod.ParsedCommand(actions=[], unrecognized=[]))
    monkeypatch.setattr(replies_mod, "send", lambda t: None)
    triggered = []
    monkeypatch.setattr(replies_mod, "_trigger_main_run", lambda: triggered.append(1))

    replies_mod.main()
    assert len(triggered) == 0
