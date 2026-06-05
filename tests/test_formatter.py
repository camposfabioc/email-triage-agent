"""Phase 3 unit tests — digest formatter (pure, no I/O)."""

from __future__ import annotations

from datetime import date, datetime, timezone

import pytest

from emailtriage.classifier import Classification
from emailtriage.formatter import (
    CATEGORY_ORDER,
    TELEGRAM_MAX_CHARS,
    ClassifiedEmail,
    _render_email_block,
    _truncate_email_block,
    build_digest,
)
from emailtriage.gmail_client import Email


def _ce(
    account: str = "personal",
    from_: str = "alice@example.com",
    subject: str = "Hi",
    category: str = "ACTION",
    summary: str = "Faça algo importante hoje.",
    body_text: str = "olá",
    gmail_id: str | None = None,
    uid: str | None = None,
) -> ClassifiedEmail:
    email = Email(
        account=account,
        from_=from_,
        subject=subject,
        snippet="snippet",
        body_text=body_text,
        received_at=datetime(2026, 5, 28, tzinfo=timezone.utc),
        gmail_id=gmail_id,
        uid=uid,
    )
    return ClassifiedEmail(
        account=account,
        email=email,
        classification=Classification(category=category, summary=summary),
    )


def _assert_chunk_budgets(chunks: list[str]) -> None:
    for i, c in enumerate(chunks):
        assert len(c) <= TELEGRAM_MAX_CHARS, f"chunk {i} exceeds limit: {len(c)}"


# --- Header / footer / empty input ---


def test_empty_input_returns_header_only_chunk():
    chunks = build_digest([], today=date(2026, 5, 28))
    assert len(chunks) == 1
    assert chunks[0] == (
        "EmailTriage — 28/05/2026 — 0 e-mails\n\n"
        "ACTION: 0 | FYI: 0 | NOISE: 0"
    )


def test_today_defaults_to_today_when_none(monkeypatch):
    chunks = build_digest([])
    # We only check the header shape; today's date string is volatile.
    first = chunks[0].splitlines()[0]
    assert first.startswith("EmailTriage — ")
    assert first.endswith(" — 0 e-mails")


def test_header_total_matches_item_count():
    items = [_ce(subject=f"s{i}") for i in range(7)]
    chunks = build_digest(items, today=date(2026, 5, 28))
    assert chunks[0].splitlines()[0] == "EmailTriage — 28/05/2026 — 7 e-mails"


def test_header_counts_per_category_including_zeros():
    items = [
        _ce(category="ACTION"),
        _ce(category="ACTION"),
        _ce(category="NOISE"),
    ]
    chunks = build_digest(items, today=date(2026, 5, 28))
    # Counts now live in chunk 0 on the line after the title.
    assert "ACTION: 2 | FYI: 0 | NOISE: 1" in chunks[0]
    second_line = chunks[0].splitlines()[2]  # title, blank, counts
    assert second_line == "ACTION: 2 | FYI: 0 | NOISE: 1"


# --- Grouping / ordering ---


def test_subject_fallback_when_empty():
    items = [_ce(subject="")]
    chunks = build_digest(items, today=date(2026, 5, 28))
    assert "(sem assunto)" in chunks[0]


def test_accounts_preserve_input_order():
    items = [
        _ce(account="work"),
        _ce(account="personal"),
        _ce(account="work"),
    ]
    chunks = build_digest(items, today=date(2026, 5, 28))
    text = chunks[0]
    assert text.index("account: work") < text.index("account: personal")


def test_categories_render_in_fixed_order_within_account():
    items = [
        _ce(category="NOISE", subject="n1"),
        _ce(category="ACTION", subject="a1"),
        _ce(category="FYI", subject="f1"),
        _ce(category="ACTION", subject="a2"),
    ]
    chunks = build_digest(items, today=date(2026, 5, 28))
    text = chunks[0]
    i_action = text.index("[ACTION]")
    i_fyi = text.index("[FYI]")
    i_noise = text.index("[NOISE]")
    assert i_action < i_fyi < i_noise


def test_items_within_category_preserve_input_order():
    items = [
        _ce(category="ACTION", subject="first"),
        _ce(category="ACTION", subject="second"),
        _ce(category="ACTION", subject="third"),
    ]
    chunks = build_digest(items, today=date(2026, 5, 28))
    text = chunks[0]
    assert text.index("first") < text.index("second") < text.index("third")


def test_empty_categories_are_omitted():
    items = [_ce(category="ACTION"), _ce(category="NOISE")]
    chunks = build_digest(items, today=date(2026, 5, 28))
    text = chunks[0]
    assert "[ACTION]" in text
    assert "[NOISE]" in text
    assert "[FYI]" not in text


def test_accounts_with_zero_items_are_omitted():
    # No way to inject an empty account; this is a property of _group:
    # accounts only appear if at least one item references them.
    items = [_ce(account="personal")]
    text = build_digest(items, today=date(2026, 5, 28))[0]
    assert "account: personal" in text
    assert "account: work" not in text


# --- Per-email block shape ---


def test_email_block_is_three_lines():
    item = _ce(
        from_="bob@example.com",
        subject="Reunião amanhã",
        category="ACTION",
        summary="Confirme presença na reunião de amanhã.",
    )
    block = _render_email_block(item)
    lines = block.split("\n")
    assert lines == [
        "Sender: bob@example.com",
        "Subject: Reunião amanhã",
        "[ACTION] Confirme presença na reunião de amanhã.",
    ]


# --- Chunking: account boundary ---


def test_splits_at_account_boundary_when_total_exceeds_limit():
    long_summary = "x" * 1800  # ~1.8 KB per email
    items = [
        _ce(account="a", subject=f"a{i}", summary=long_summary) for i in range(2)
    ] + [
        _ce(account="b", subject=f"b{i}", summary=long_summary) for i in range(2)
    ]
    chunks = build_digest(items, today=date(2026, 5, 28))
    assert len(chunks) >= 2
    _assert_chunk_budgets(chunks)
    # Each account's content not split across chunks (each fits in one chunk).
    a_chunks = [c for c in chunks if "account: a" in c]
    b_chunks = [c for c in chunks if "account: b" in c]
    assert len(a_chunks) == 1
    assert len(b_chunks) == 1


# --- Chunking: category boundary within one account ---


def test_splits_at_category_boundary_within_one_account():
    long_summary = "x" * 1800
    items = [
        _ce(account="a", category="ACTION", subject=f"act{i}", summary=long_summary)
        for i in range(2)
    ] + [
        _ce(account="a", category="FYI", subject=f"fyi{i}", summary=long_summary)
        for i in range(2)
    ]
    chunks = build_digest(items, today=date(2026, 5, 28))
    assert len(chunks) >= 2
    _assert_chunk_budgets(chunks)
    # Continuation chunk repeats the account sub-header.
    for c in chunks:
        if "[ACTION]" in c or "[FYI]" in c:
            assert "account: a" in c


# --- Chunking: email boundary within one category ---


def test_splits_at_email_boundary_within_one_category():
    long_summary = "x" * 1500
    items = [
        _ce(account="a", category="ACTION", subject=f"s{i}", summary=long_summary)
        for i in range(5)
    ]
    chunks = build_digest(items, today=date(2026, 5, 28))
    assert len(chunks) >= 2
    _assert_chunk_budgets(chunks)
    # Every chunk carrying emails should carry both sub-headers.
    body_chunks = [c for c in chunks if "@example.com" in c]
    for c in body_chunks:
        assert "account: a" in c
        assert "[ACTION]" in c


# --- Chunking: pathologically long single email ---


def test_pathologically_long_single_email_is_truncated():
    huge = "y" * 10000
    items = [_ce(subject="ok", summary=huge)]
    chunks = build_digest(items, today=date(2026, 5, 28))
    _assert_chunk_budgets(chunks)
    assert any("[truncado]" in c for c in chunks)
    # Sender survives.
    assert any("alice@example.com" in c for c in chunks)


def test_truncate_email_block_respects_budget():
    item = _ce(summary="z" * 5000, subject="s" * 500)
    out = _truncate_email_block(item, budget=200)
    assert len(out) <= 200
    assert "[truncado]" in out


# --- General invariant ---


def test_no_chunk_ever_exceeds_limit_on_mixed_workload():
    items = []
    for acc in ("personal", "work", "side"):
        for cat in CATEGORY_ORDER:
            for i in range(4):
                items.append(
                    _ce(
                        account=acc,
                        category=cat,
                        subject=f"{acc}-{cat}-{i}",
                        summary=("descrição " * 30).strip(),
                    )
                )
    chunks = build_digest(items, today=date(2026, 5, 28))
    _assert_chunk_budgets(chunks)
    # Header (title + counts) lives on chunk 0 only.
    assert chunks[0].startswith("EmailTriage — 28/05/2026 — ")
    assert "ACTION: 12 | FYI: 12 | NOISE: 12" in chunks[0]
    for c in chunks[1:]:
        assert not c.startswith("EmailTriage — ")
        # The counts line only appears on chunk 0.
        assert "ACTION: 12 | FYI: 12 | NOISE: 12" not in c


# --- Phase 5.5: global #N numbering ---


def test_global_numbering_starts_at_one_and_is_sequential():
    items = [_ce(account="a", subject=f"a{i}") for i in range(3)] + [
        _ce(account="b", subject=f"b{i}") for i in range(2)
    ]
    text = build_digest(items, today=date(2026, 5, 28))[0]
    # Numbers appear in render order, 1..5
    for n in (1, 2, 3, 4, 5):
        assert f"#{n}\n" in text
    # And in increasing order (no shuffling)
    positions = [text.index(f"#{n}\n") for n in (1, 2, 3, 4, 5)]
    assert positions == sorted(positions)


def test_numbering_follows_category_order_not_input_order():
    # Input puts NOISE before ACTION — render order should still emit #1 = ACTION.
    items = [
        _ce(category="NOISE", subject="noise"),
        _ce(category="ACTION", subject="action"),
    ]
    text = build_digest(items, today=date(2026, 5, 28))[0]
    assert text.index("#1\n") < text.index("#2\n")
    assert text.index("#1\n") < text.index("[ACTION]")
    assert text.index("#2\n") < text.index("[NOISE]")


# --- Single-chunk happy path ---


def test_short_digest_fits_in_one_chunk():
    items = [_ce(subject="s1"), _ce(subject="s2", category="FYI")]
    chunks = build_digest(items, today=date(2026, 5, 28))
    assert len(chunks) == 1
    text = chunks[0]
    assert text.startswith("EmailTriage — 28/05/2026 — 2 e-mails")
    # Counts now live in the header block, immediately after the title.
    assert "ACTION: 1 | FYI: 1 | NOISE: 0" in text
    lines = text.splitlines()
    assert lines[0] == "EmailTriage — 28/05/2026 — 2 e-mails"
    assert lines[2] == "ACTION: 1 | FYI: 1 | NOISE: 0"
    assert "account: personal" in text
    assert "[ACTION]" in text and "[FYI]" in text


# --- Phase 6.1: Gmail deep-links ---


def test_render_email_block_gmail_link():
    item = _ce(gmail_id="abc123def456")
    block = _render_email_block(item, n=1)
    assert block.startswith(
        '<a href="https://mail.google.com/mail/u/0/#all/abc123def456">#1</a>\n'
    )


def test_render_email_block_imap_no_link():
    item = _ce(uid="42")
    block = _render_email_block(item, n=2)
    assert block.startswith("#2\n")
    assert "mail.google.com" not in block


def test_render_email_block_no_n_no_prefix():
    item = _ce(gmail_id="abc123")
    block = _render_email_block(item)
    assert not block.startswith("#")
    assert not block.startswith("<a")
    assert block.startswith("Sender:")


def test_build_digest_gmail_link_present():
    item = _ce(gmail_id="deadbeef")
    chunks = build_digest([item], today=date(2026, 5, 28))
    text = chunks[0]
    assert "mail.google.com" in text
    assert '<a href="https://mail.google.com/mail/u/0/#all/deadbeef">#1</a>' in text


def test_build_digest_imap_no_link():
    item = _ce(uid="99")
    chunks = build_digest([item], today=date(2026, 5, 28))
    assert all("mail.google.com" not in c for c in chunks)


def test_truncate_email_block_preserves_gmail_link():
    item = _ce(gmail_id="link123", subject="s" * 300, summary="t" * 3000)
    result = _truncate_email_block(item, budget=200, n=1)
    assert result.startswith('<a href="https://mail.google.com/mail/u/0/#all/link123">#1</a>\n')
    assert len(result) <= 200


def test_mixed_gmail_and_imap_links():
    gmail_item = _ce(account="personal", gmail_id="gmailid1", subject="Gmail email")
    imap_item = _ce(account="work", uid="77", subject="IMAP email")
    chunks = build_digest([gmail_item, imap_item], today=date(2026, 5, 28))
    text = chunks[0]
    assert "mail.google.com" in text
    assert "gmailid1" in text
    assert "#2\n" in text
