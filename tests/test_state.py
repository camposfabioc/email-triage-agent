"""Phase 5.5 — state persistence (digest map + Telegram offset)."""

from __future__ import annotations

from datetime import datetime, timezone

from emailtriage.classifier import Classification
from emailtriage.formatter import ClassifiedEmail
from emailtriage.gmail_client import Email
from emailtriage import state as state_mod


def _ce(account: str, gmail_id: str | None = None, uid: str | None = None, *, subject: str = "s", category: str = "ACTION") -> ClassifiedEmail:
    email = Email(
        account=account,
        from_="a@x.com",
        subject=subject,
        snippet="",
        body_text="",
        received_at=datetime(2026, 6, 1, tzinfo=timezone.utc),
        gmail_id=gmail_id,
        uid=uid,
    )
    return ClassifiedEmail(
        account=account,
        email=email,
        classification=Classification(category=category, summary="sum"),
    )


def test_write_then_load_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setenv("STATE_DIR", str(tmp_path))
    items = [
        _ce("personal", gmail_id="g1"),
        _ce("yahoo", uid="42", category="FYI"),
    ]
    path = state_mod.write_digest_state(items, run_id="r1")
    assert path is not None and path.exists()

    loaded = state_mod.load_digest_state()
    assert loaded is not None
    assert loaded.run_id == "r1"
    assert len(loaded.items) == 2
    assert loaded.items[0].n == 1
    assert loaded.items[0].kind == "gmail"
    assert loaded.items[0].message_id == "g1"
    assert loaded.items[1].kind == "imap"
    assert loaded.items[1].uid == "42"


def test_empty_items_returns_none_and_writes_nothing(tmp_path, monkeypatch):
    monkeypatch.setenv("STATE_DIR", str(tmp_path))
    assert state_mod.write_digest_state([], run_id="r") is None
    assert state_mod.load_digest_state() is None


def test_numbering_follows_render_order(tmp_path, monkeypatch):
    monkeypatch.setenv("STATE_DIR", str(tmp_path))
    # NOISE before ACTION in input — but render order puts ACTION first.
    items = [
        _ce("a", gmail_id="g_noise", category="NOISE", subject="noise"),
        _ce("a", gmail_id="g_action", category="ACTION", subject="action"),
    ]
    state_mod.write_digest_state(items, run_id="r")
    loaded = state_mod.load_digest_state()
    assert [it.message_id for it in loaded.items] == ["g_action", "g_noise"]
    assert [it.n for it in loaded.items] == [1, 2]


def test_offset_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setenv("STATE_DIR", str(tmp_path))
    assert state_mod.read_offset() == 0
    state_mod.write_offset(123)
    assert state_mod.read_offset() == 123
