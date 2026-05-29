"""Digest formatting (Phase 3).

Pure function: turns a list of classified emails into a list of plain-text
chunks, each ≤ 4096 chars (Telegram's per-message hard limit). Grouping is
account-first, then category (ACTION → FYI → NOISE), preserving input order
within a category.
"""

from __future__ import annotations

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
    header = _render_header(day, len(items))
    footer = _render_footer(_count_by_category(items))
    grouped = _group(items)
    return _pack(header, footer, grouped)


def _render_header(today: date, total: int) -> str:
    return f"EmailTriage — {today.strftime('%d/%m/%Y')} — {total} e-mails"


def _render_footer(counts: dict[str, int]) -> str:
    return " | ".join(f"{c}: {counts.get(c, 0)}" for c in CATEGORY_ORDER)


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


def _render_email_block(item: ClassifiedEmail) -> str:
    subject = item.email.subject if item.email.subject else "(sem assunto)"
    return (
        f"{item.email.from_}\n"
        f"{subject}\n"
        f"[{item.classification.category}] {item.classification.summary}"
    )


def _truncate_email_block(item: ClassifiedEmail, budget: int) -> str:
    """Best-effort truncation of an oversized email block to ≤ budget chars.

    Sender is preserved if possible; subject and summary are shortened first.
    """
    sender = item.email.from_
    cat = item.classification.category
    subject = item.email.subject if item.email.subject else "(sem assunto)"
    summary = item.classification.summary

    def render() -> str:
        return f"{sender}\n{subject}\n[{cat}] {summary}"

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


def _pack(
    header: str,
    footer: str,
    grouped: "OrderedDict[str, OrderedDict[str, list[ClassifiedEmail]]]",
) -> list[str]:
    """Greedy packing into ≤ TELEGRAM_MAX_CHARS chunks.

    Header lives on the first chunk; footer is appended to the last chunk
    (a new chunk is created if it would not fit).
    Continuation chunks repeat the `=== account: <name> ===` and `[CATEGORY]`
    sub-headers so each chunk stands alone.
    """
    flat: list[tuple[str, str, ClassifiedEmail]] = []
    for account, cats in grouped.items():
        for category, its in cats.items():
            for it in its:
                flat.append((account, category, it))

    chunks: list[str] = []
    current = header
    cur_account: str | None = None
    cur_category: str | None = None

    for account, category, item in flat:
        body = _render_email_block(item)

        if not current:
            addition = f"=== account: {account} ===\n[{category}]\n{body}"
        elif account != cur_account:
            addition = f"\n\n=== account: {account} ===\n[{category}]\n{body}"
        elif category != cur_category:
            addition = f"\n\n[{category}]\n{body}"
        else:
            addition = f"\n\n{body}"

        if len(current) + len(addition) <= TELEGRAM_MAX_CHARS:
            current += addition
            cur_account = account
            cur_category = category
            continue

        # Doesn't fit — flush current chunk and place this atom into a fresh one.
        chunks.append(current)
        current = ""
        cur_account = None
        cur_category = None

        fixed = f"=== account: {account} ===\n[{category}]\n"
        if len(fixed) + len(body) <= TELEGRAM_MAX_CHARS:
            current = fixed + body
        else:
            current = fixed + _truncate_email_block(item, TELEGRAM_MAX_CHARS - len(fixed))
        cur_account = account
        cur_category = category

    if current:
        chunks.append(current)

    if not chunks:
        # No items: header-only chunk; attach footer below.
        chunks.append(header)

    sep = "\n\n"
    if len(chunks[-1]) + len(sep) + len(footer) <= TELEGRAM_MAX_CHARS:
        chunks[-1] += sep + footer
    else:
        chunks.append(footer)

    return chunks
