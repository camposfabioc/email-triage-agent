"""Telegram reply handler — act on the last digest's emails.

Runs as ``python -m emailtriage.replies`` from a second cron entry. Polls
``getUpdates`` once, parses any new Telegram messages against the last
digest's ``#N`` mapping, and executes the requested actions (``trash`` /
``read``) on the underlying Gmail / IMAP accounts.

Hard rules:
- Only messages from the configured ``TELEGRAM_CHAT_ID`` are honored;
  everything else is logged and ignored.
- Stale digest state (older than ``_STATE_STALE_HOURS``) refuses to act —
  the user almost certainly didn't mean to act on yesterday's list.
- Bot token never appears in logs (inherited from telegram_client).
"""

from __future__ import annotations

import logging
import os
import re
import sys
import time
import traceback
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from dotenv import load_dotenv

from emailtriage.gmail_client import (
    Account as GmailAccount,
)
from emailtriage.gmail_client import (
    load_accounts as load_gmail_accounts,
)
from emailtriage.gmail_client import (
    mark_read as gmail_mark_read,
)
from emailtriage.gmail_client import (
    star as gmail_star,
)
from emailtriage.gmail_client import (
    trash as gmail_trash,
)
from emailtriage.imap_client import (
    ImapAccount,
    load_imap_accounts,
)
from emailtriage.imap_client import (
    mark_read as imap_mark_read,
)
from emailtriage.imap_client import (
    star as imap_star,
)
from emailtriage.imap_client import (
    trash as imap_trash,
)
from emailtriage.main import _configure_logging
from emailtriage.state import (
    DigestItemRef,
    DigestState,
    load_digest_state,
    read_offset,
    write_offset,
)
from emailtriage.telegram_client import TelegramSendError, get_updates, send

logger = logging.getLogger("emailtriage.replies")

_STATE_STALE_HOURS = 48


# ---------- Parsing ----------


@dataclass(frozen=True)
class Action:
    op: str
    ids: list[int]


@dataclass(frozen=True)
class ParsedCommand:
    actions: list[Action]
    unrecognized: list[str]


_MULTIWORD_KW: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"marcar\s+como\s+lido", re.IGNORECASE), "ler"),
    (re.compile(r"mark\s+as\s+read", re.IGNORECASE), "ler"),
]

_KW_TO_OP: dict[str, str] = {
    "apagar": "trash",
    "deletar": "trash",
    "delete": "trash",
    "trash": "trash",
    "lixo": "trash",
    "favoritar": "star",
    "estrelar": "star",
    "favorito": "star",
    "star": "star",
    "ler": "read",
    "marcar": "read",
}

_KW_SPLIT_RE = re.compile(
    r"\b(" + "|".join(re.escape(k) for k in sorted(_KW_TO_OP, key=len, reverse=True)) + r")\b",
    re.IGNORECASE,
)


def _parse_regex(text: str, valid_ids: set[int]) -> ParsedCommand:
    normalized = text
    for pattern, replacement in _MULTIWORD_KW:
        normalized = pattern.sub(replacement, normalized)

    tokens = _KW_SPLIT_RE.split(normalized)

    actions: list[Action] = []
    for i in range(1, len(tokens) - 1, 2):
        kw = tokens[i].lower()
        segment = tokens[i + 1]
        op = _KW_TO_OP.get(kw)
        if op is None:
            continue

        if re.search(r"\b(tudo|todos|all)\b", segment, re.IGNORECASE):
            ids = sorted(valid_ids)
        else:
            seen: set[int] = set()
            ids = []
            for raw in re.findall(r"\d+", segment):
                n = int(raw)
                if n in valid_ids and n not in seen:
                    seen.add(n)
                    ids.append(n)

        if ids:
            actions.append(Action(op=op, ids=ids))

    return ParsedCommand(actions=actions, unrecognized=[])


def parse_command(reply_text: str, items: list[DigestItemRef]) -> ParsedCommand:
    """Parse a user reply into an action plan using deterministic regex."""
    valid_ids = {it.n for it in items}
    return _parse_regex(reply_text, valid_ids)


# ---------- Action dispatch ----------


@dataclass
class _AccountCache:
    gmail: dict[str, GmailAccount]
    imap: dict[str, ImapAccount]


def _load_accounts_cached() -> _AccountCache:
    return _AccountCache(
        gmail={a.name: a for a in load_gmail_accounts()},
        imap={a.name: a for a in load_imap_accounts()},
    )


def _dispatch_one(ref: DigestItemRef, op: str, cache: _AccountCache) -> None:
    if ref.kind == "gmail":
        account = cache.gmail.get(ref.account)
        if account is None:
            raise RuntimeError(f"gmail account {ref.account!r} not configured")
        if not ref.message_id:
            raise RuntimeError(f"missing gmail message_id for #{ref.n}")
        if op == "trash":
            gmail_trash(account, ref.message_id)
        elif op == "read":
            gmail_mark_read(account, ref.message_id)
        elif op == "star":
            gmail_star(account, ref.message_id)
    elif ref.kind == "imap":
        account = cache.imap.get(ref.account)
        if account is None:
            raise RuntimeError(f"imap account {ref.account!r} not configured")
        if not ref.uid:
            raise RuntimeError(f"missing imap uid for #{ref.n}")
        if op == "trash":
            imap_trash(account, ref.uid)
        elif op == "read":
            imap_mark_read(account, ref.uid)
        elif op == "star":
            imap_star(account, ref.uid)
    else:
        raise RuntimeError(f"unknown kind {ref.kind!r} for #{ref.n}")


def _summarize(
    successes: dict[str, list[int]],
    failures: list[tuple[int, str, str]],
    unrecognized: list[str],
) -> str:
    parts: list[str] = []
    for op, label in (
        ("trash", "movidos para lixo"),
        ("read", "marcados como lidos"),
        ("star", "favoritados"),
    ):
        if successes.get(op):
            ids = ", ".join(f"#{n}" for n in sorted(successes[op]))
            parts.append(f"{len(successes[op])} {label} ({ids})")
    if failures:
        details = "; ".join(f"#{n} ({op}): {err}" for n, op, err in failures)
        parts.append(f"⚠️ falhas: {details}")
    if unrecognized:
        parts.append(f"❓ não reconhecido: {', '.join(unrecognized)}")
    if not parts:
        return "ℹ️ Nenhuma ação executada."
    prefix = "✅" if not failures and not unrecognized else "⚠️"
    return f"{prefix} {' | '.join(parts)}"


# ---------- Main loop ----------


def _trigger_main_run() -> None:
    """Spawn a fresh emailtriage.main run as a subprocess after successful actions."""
    import subprocess
    subprocess.run([sys.executable, "-m", "emailtriage.main"], check=False)


def _log(event: str, **fields) -> None:
    logger.info(event, extra={"extra_fields": fields})


def _ms(start: float) -> int:
    return int((time.perf_counter() - start) * 1000)


def _is_stale(state: DigestState) -> bool:
    age = datetime.now(tz=timezone.utc) - state.sent_at.astimezone(timezone.utc)
    return age > timedelta(hours=_STATE_STALE_HOURS)


def _process_message(
    text: str,
    state: DigestState,
    cache: _AccountCache,
    *,
    run_id: str,
) -> tuple[str, bool]:
    """Return (ack_text, had_successes).

    had_successes is True when at least one action was dispatched without error,
    signalling the caller to trigger a fresh emailtriage.main run.
    """
    parsed = parse_command(text, state.items)
    if not parsed.actions:
        _log("no_actions", run_id=run_id, text_len=len(text))
        return (
            "❓ Não entendi. Use: 'apagar N,M', 'favoritar N e M', 'ler N' — ou combine numa mensagem.",
            False,
        )

    by_n = {it.n: it for it in state.items}
    successes: dict[str, list[int]] = {}
    failures: list[tuple[int, str, str]] = []

    for action in parsed.actions:
        for n in action.ids:
            ref = by_n.get(n)
            if ref is None:
                failures.append((n, action.op, "número desconhecido"))
                continue
            try:
                _dispatch_one(ref, action.op, cache)
                successes.setdefault(action.op, []).append(n)
                _log(
                    "action_ok",
                    run_id=run_id,
                    n=n,
                    op=action.op,
                    kind=ref.kind,
                    account=ref.account,
                )
            except Exception as exc:  # noqa: BLE001 — per-action isolation
                failures.append((n, action.op, type(exc).__name__))
                _log(
                    "action_failed",
                    run_id=run_id,
                    n=n,
                    op=action.op,
                    kind=ref.kind,
                    account=ref.account,
                    error=repr(exc),
                )

    had_successes = bool(successes)
    return _summarize(successes, failures, parsed.unrecognized), had_successes


def main() -> int:
    load_dotenv()
    _configure_logging()
    run_id = uuid.uuid4().hex
    t0 = time.perf_counter()
    _log("replies_run_started", run_id=run_id, ts=datetime.now(timezone.utc).isoformat())

    state = load_digest_state()
    if state is None:
        _log("no_digest_state", run_id=run_id)
        _log("replies_run_finished", run_id=run_id, exit_code=0, total_duration_ms=_ms(t0))
        return 0
    if _is_stale(state):
        _log(
            "stale_digest_state",
            run_id=run_id,
            sent_at=state.sent_at.isoformat(),
            stale_hours=_STATE_STALE_HOURS,
        )
        _log("replies_run_finished", run_id=run_id, exit_code=0, total_duration_ms=_ms(t0))
        return 0

    chat_id_env = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not chat_id_env:
        _log("config_error", run_id=run_id, error="TELEGRAM_CHAT_ID is not set")
        _log("replies_run_finished", run_id=run_id, exit_code=2, total_duration_ms=_ms(t0))
        return 2

    offset = read_offset()
    try:
        updates = get_updates(offset)
    except TelegramSendError as exc:
        _log("get_updates_failed", run_id=run_id, error=repr(exc))
        _log("replies_run_finished", run_id=run_id, exit_code=1, total_duration_ms=_ms(t0))
        return 1

    if not updates:
        _log("no_updates", run_id=run_id, offset=offset)
        _log("replies_run_finished", run_id=run_id, exit_code=0, total_duration_ms=_ms(t0))
        return 0

    max_update_id = offset - 1
    processed = 0
    skipped = 0

    try:
        cache = _load_accounts_cached()
    except Exception as exc:  # noqa: BLE001 — surface config issues
        _log("accounts_load_failed", run_id=run_id, error=repr(exc))
        _log("replies_run_finished", run_id=run_id, exit_code=1, total_duration_ms=_ms(t0))
        return 1

    for upd in updates:
        update_id = upd.get("update_id")
        if isinstance(update_id, int):
            max_update_id = max(max_update_id, update_id)
        message = upd.get("message")
        if not isinstance(message, dict):
            skipped += 1
            continue
        chat = message.get("chat") or {}
        chat_id = chat.get("id")
        if str(chat_id) != chat_id_env:
            _log("chat_mismatch_skipped", run_id=run_id, chat_id=str(chat_id))
            skipped += 1
            continue
        text = (message.get("text") or "").strip()
        if not text:
            skipped += 1
            continue

        ack, had_successes = _process_message(text, state, cache, run_id=run_id)
        try:
            send(ack)
            _log("ack_sent", run_id=run_id, ack_len=len(ack))
        except TelegramSendError as exc:
            _log("ack_send_failed", run_id=run_id, error=repr(exc))

        if had_successes:
            _log("triggering_main_run", run_id=run_id)
            _trigger_main_run()

        processed += 1

    write_offset(max_update_id + 1)
    _log(
        "replies_run_finished",
        run_id=run_id,
        exit_code=0,
        processed=processed,
        skipped=skipped,
        new_offset=max_update_id + 1,
        total_duration_ms=_ms(t0),
    )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001 — last-resort log
        logging.getLogger("emailtriage.replies").error(
            "replies_run_crashed: %s\n%s", repr(exc), traceback.format_exc()
        )
        sys.exit(1)
