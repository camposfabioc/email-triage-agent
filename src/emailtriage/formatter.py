"""Digest formatting (Phase 3).

Pure function: turns a list of classified emails into a list of plain-text
chunks, each ≤ 4096 chars (Telegram's per-message hard limit). Grouping is
account-first, then category (ACTION → FYI → NOISE), preserving input order
within a category.
"""

from __future__ import annotations

import html
from collections import OrderedDict
from dataclasses import dataclass
from datetime import date

from emailtriage.classifier import CATEGORIES, Classification
from emailtriage.gmail_client import Email

TELEGRAM_MAX_CHARS = 4096
CATEGORY_ORDER: tuple[str, ...] = ("ACTION", "FYI", "NOISE")
_TRUNC_MARK = " [truncado]"


@dataclass(frozen=True)
class ClassifiedEmail:
    account: str
    email: Email
    classification: Classification


def build_digest(
    items: list[ClassifiedEmail],
    *,
    today: date | None = None,
) -> list[str]:
    """Render the daily digest as ≥1 Telegram-sized text chunks."""
    day = today or date.today()
    header = _render_header(day, len(items), _count_by_category(items))
    return _pack(header, ordered_items(items))


def ordered_items(items: list[ClassifiedEmail]) -> list[ClassifiedEmail]:
    """Return ``items`` in the same order the digest renders them.

    Order: account (input order) → category (ACTION → FYI → NOISE) → input
    order within category. Used both by the formatter and by the state-file
    writer so the displayed ``#N`` numbers and the persisted action map
    agree.
    """
    grouped = _group(items)
    flat: list[ClassifiedEmail] = []
    for _account, cats in grouped.items():
        for _category, its in cats.items():
            flat.extend(its)
    return flat


def _render_header(today: date, total: int, counts: dict[str, int]) -> str:
    title = f"EmailTriage — {today.strftime('%d/%m/%Y')} — {total} e-mails"
    counts_line = " | ".join(f"{c}: {counts.get(c, 0)}" for c in CATEGORY_ORDER)
    return f"{title}\n\n{counts_line}"


def _count_by_category(items: list[ClassifiedEmail]) -> dict[str, int]:
    counts = {c: 0 for c in CATEGORIES}
    for it in items:
        counts[it.classification.category] += 1
    return counts


def _group(
    items: list[ClassifiedEmail],
) -> "OrderedDict[str, OrderedDict[str, list[ClassifiedEmail]]]":
    """Group items as account → category → [items], preserving input order.

    Empty categories and empty accounts are omitted by construction (nothing
    is inserted unless an item exists for it).
    """
    grouped: OrderedDict[str, OrderedDict[str, list[ClassifiedEmail]]] = OrderedDict()
    for it in items:
        acc = grouped.setdefault(it.account, OrderedDict())
        acc.setdefault(it.classification.category, []).append(it)

    # Reorder each account's categories to the fixed CATEGORY_ORDER.
    for account, cats in grouped.items():
        ordered = OrderedDict()
        for cat in CATEGORY_ORDER:
            if cat in cats:
                ordered[cat] = cats[cat]
        grouped[account] = ordered
    return grouped


def _gmail_prefix(gmail_id: str | None, n: int | None) -> str:
    if n is None:
        return ""
    if gmail_id:
        return f'<a href="https://mail.google.com/mail/u/0/#all/{gmail_id}">#{n}</a>\n'
    return f"#{n}\n"


def _render_email_block(item: ClassifiedEmail, n: int | None = None) -> str:
    subject = item.email.subject if item.email.subject else "(sem assunto)"
    prefix = _gmail_prefix(item.email.gmail_id, n)
    return (
        f"{prefix}"
        f"Sender: {html.escape(item.email.from_)}\n"
        f"Subject: {html.escape(subject)}\n"
        f"[{item.classification.category}] {html.escape(item.classification.summary)}"
    )


def _truncate_email_block(item: ClassifiedEmail, budget: int, n: int | None = None) -> str:
    """Best-effort truncation of an oversized email block to ≤ budget chars.

    Sender is preserved if possible; subject and summary are shortened first.
    """
    sender = item.email.from_
    cat = item.classification.category
    subject = item.email.subject if item.email.subject else "(sem assunto)"
    summary = item.classification.summary
    prefix = _gmail_prefix(item.email.gmail_id, n)

    def render() -> str:
        return (
            f"{prefix}"
            f"Sender: {html.escape(sender)}\n"
            f"Subject: {html.escape(subject)}\n"
            f"[{cat}] {html.escape(summary)}"
        )

    while len(render()) > budget:
        if len(summary) > 40 and len(summary) >= len(subject):
            summary = summary[: max(20, len(summary) - 50)].rstrip() + _TRUNC_MARK
        elif len(subject) > 40:
            subject = subject[: max(20, len(subject) - 50)].rstrip() + _TRUNC_MARK
        elif len(sender) > 20:
            sender = sender[: max(10, len(sender) - 50)].rstrip() + _TRUNC_MARK
        else:
            # Hard truncate the whole thing
            return render()[: max(0, budget - len(_TRUNC_MARK))] + _TRUNC_MARK
    return render()


def _account_header(account: str) -> str:
    return f"<b>=== account: {html.escape(account)} ===</b>"


def _pack(
    header: str,
    flat: list[ClassifiedEmail],
) -> list[str]:
    """Greedy packing into ≤ TELEGRAM_MAX_CHARS chunks.

    Header (title + per-category counts) lives on the first chunk only.
    Continuation chunks repeat the bold `=== account: <name> ===` sub-header
    so each chunk stands alone. Each email block carries a stable global
    ``#N`` prefix (1..len(flat)) so a Telegram reply can reference items.
    """
    chunks: list[str] = []
    current = header
    cur_account: str | None = None

    for idx, item in enumerate(flat, start=1):
        account = item.account
        body = _render_email_block(item, n=idx)
        acct_hdr = _account_header(account)

        if not current:
            addition = f"{acct_hdr}\n\n{body}"
        elif account != cur_account:
            addition = f"\n\n{acct_hdr}\n\n{body}"
        else:
            addition = f"\n\n{body}"

        if len(current) + len(addition) <= TELEGRAM_MAX_CHARS:
            current += addition
            cur_account = account
            continue

        # Doesn't fit — flush current chunk and place this atom into a fresh one.
        chunks.append(current)
        current = ""
        cur_account = None

        fixed = f"{acct_hdr}\n\n"
        if len(fixed) + len(body) <= TELEGRAM_MAX_CHARS:
            current = fixed + body
        else:
            current = fixed + _truncate_email_block(item, TELEGRAM_MAX_CHARS - len(fixed), n=idx)
        cur_account = account

    if current:
        chunks.append(current)

    if not chunks:
        chunks.append(header)

    return chunks
