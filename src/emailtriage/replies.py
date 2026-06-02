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

import json
import logging
import os
import sys
import time
import traceback
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import httpx
from dotenv import load_dotenv

from emailtriage.classifier import OllamaConfig, _load_config as _load_ollama_config
from emailtriage.gmail_client import (
    Account as GmailAccount,
    load_accounts as load_gmail_accounts,
    mark_read as gmail_mark_read,
    trash as gmail_trash,
)
from emailtriage.imap_client import (
    ImapAccount,
    load_imap_accounts,
    mark_read as imap_mark_read,
    trash as imap_trash,
)
from emailtriage.main import _JsonFormatter, _configure_logging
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
_OLLAMA_HTTP_TIMEOUT_SECONDS = 120.0
_ALLOWED_OPS: frozenset[str] = frozenset({"trash", "read"})

_SYSTEM_PROMPT = """Você traduz uma resposta do usuário (em português ou inglês) em um plano de ações sobre e-mails identificados por números #1..#N.

Operações permitidas:
- "trash": mover para o lixo / mover para a lixeira / move to trash / delete / apagar.
- "read": marcar como lido / mark as read.

Responda APENAS com um objeto JSON válido no formato:
{"actions": [{"ids": [1, 2, 5], "op": "trash"}, {"ids": [3, 4], "op": "read"}], "unrecognized": []}

Regras:
- Use somente os números que aparecem na lista fornecida.
- Se houver pedidos para operações fora de "trash" e "read", coloque-os como strings em "unrecognized".
- Sem texto adicional, sem markdown, sem explicações.
- Se a resposta não pedir ação alguma, devolva {"actions": [], "unrecognized": []}.
"""


# ---------- Parsing ----------


@dataclass(frozen=True)
class Action:
    op: str
    ids: list[int]


@dataclass(frozen=True)
class ParsedCommand:
    actions: list[Action]
    unrecognized: list[str]


def _build_user_prompt(reply_text: str, items: list[DigestItemRef]) -> str:
    lines = ["Resposta do usuário:", reply_text.strip(), "", "Lista de e-mails do último digest:"]
    for it in items:
        subject = it.subject or "(sem assunto)"
        lines.append(f"#{it.n} — {it.sender} — {subject}")
    return "\n".join(lines)


def _call_ollama(cfg: OllamaConfig, system: str, user: str) -> str:
    url = f"{cfg.host.rstrip('/')}/api/chat"
    payload = {
        "model": cfg.model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "stream": False,
        "format": "json",
        "options": {"temperature": 0},
    }
    with httpx.Client(timeout=_OLLAMA_HTTP_TIMEOUT_SECONDS) as client:
        response = client.post(url, json=payload)
        response.raise_for_status()
        data = response.json()
    return data["message"]["content"]


def _parse_response(content: str, valid_ids: set[int]) -> ParsedCommand:
    obj = json.loads(content)
    raw_actions = obj.get("actions") or []
    unrecognized = obj.get("unrecognized") or []
    actions: list[Action] = []
    for a in raw_actions:
        op = a.get("op")
        ids = a.get("ids") or []
        if op not in _ALLOWED_OPS:
            unrecognized.append(str(op))
            continue
        clean_ids: list[int] = []
        for raw in ids:
            try:
                n = int(raw)
            except (TypeError, ValueError):
                continue
            if n in valid_ids and n not in clean_ids:
                clean_ids.append(n)
        if clean_ids:
            actions.append(Action(op=op, ids=clean_ids))
    return ParsedCommand(actions=actions, unrecognized=[str(u) for u in unrecognized if u])


def parse_command(
    reply_text: str,
    items: list[DigestItemRef],
    *,
    cfg: OllamaConfig | None = None,
) -> ParsedCommand | None:
    """Returns the parsed plan, or ``None`` if Ollama failed twice."""
    cfg = cfg or _load_ollama_config()
    valid_ids = {it.n for it in items}
    user_prompt = _build_user_prompt(reply_text, items)
    for attempt in (1, 2):
        try:
            content = _call_ollama(cfg, _SYSTEM_PROMPT, user_prompt)
            return _parse_response(content, valid_ids)
        except (httpx.HTTPError, json.JSONDecodeError, ValueError, KeyError) as exc:
            logger.warning("parse_command attempt %d failed: %s", attempt, exc)
    return None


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
    else:
        raise RuntimeError(f"unknown kind {ref.kind!r} for #{ref.n}")


def _summarize(
    successes: dict[str, list[int]],
    failures: list[tuple[int, str, str]],
    unrecognized: list[str],
) -> str:
    parts: list[str] = []
    for op, label in (("trash", "movidos para lixo"), ("read", "marcados como lidos")):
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
) -> str:
    parsed = parse_command(text, state.items)
    if parsed is None:
        _log("parse_failed", run_id=run_id, text_len=len(text))
        return (
            "❓ Não entendi sua resposta. Exemplos: "
            "'mover 1,2,5 para lixo' ou 'marcar 3,4 como lido'."
        )
    if not parsed.actions and not parsed.unrecognized:
        _log("no_actions", run_id=run_id, text_len=len(text))
        return "ℹ️ Nenhuma ação reconhecida. Tente 'mover #N para lixo' ou 'marcar #N como lido'."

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

    return _summarize(successes, failures, parsed.unrecognized)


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

        ack = _process_message(text, state, cache, run_id=run_id)
        try:
            send(ack)
            _log("ack_sent", run_id=run_id, ack_len=len(ack))
        except TelegramSendError as exc:
            _log("ack_send_failed", run_id=run_id, error=repr(exc))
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
