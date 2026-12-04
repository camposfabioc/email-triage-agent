"""End-to-end orchestration (Phase 5).

Daily entrypoint wired by cron: ``python -m emailtriage.main``. Runs
fetch → classify → format → send, with structured JSON-lines logging,
partial-failure tolerance per account, and a top-level Telegram alert
when something escapes the per-account loop.
"""

from __future__ import annotations

import json
import logging
import sys
import time
import traceback
import uuid
from datetime import datetime, timezone

from dotenv import load_dotenv

from emailtriage.classifier import classify
from emailtriage.formatter import ClassifiedEmail, build_digest
from emailtriage.gmail_client import fetch_unread_last_24h, load_accounts
from emailtriage.imap_client import (
    fetch_unread_last_24h as imap_fetch_unread_last_24h,
)
from emailtriage.imap_client import (
    load_imap_accounts,
)
from emailtriage.state import write_digest_state
from emailtriage.telegram_client import TelegramSendError, send, send_digest

logger = logging.getLogger("emailtriage.main")


class _JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "level": record.levelname,
            "event": record.getMessage(),
        }
        extra = getattr(record, "extra_fields", None)
        if isinstance(extra, dict):
            payload.update(extra)
        return json.dumps(payload, default=str)


def _configure_logging() -> None:
    root = logging.getLogger("emailtriage")
    root.setLevel(logging.INFO)
    if any(getattr(h, "_emailtriage_json", False) for h in root.handlers):
        return
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(_JsonFormatter())
    handler._emailtriage_json = True  # type: ignore[attr-defined]
    root.addHandler(handler)
    root.propagate = False


def _log(event: str, **fields) -> None:
    logger.info(event, extra={"extra_fields": fields})


def _ms(start: float) -> int:
    return int((time.perf_counter() - start) * 1000)


def _try_send_alert(*, stage: str, exc: Exception, run_id: str) -> None:
    msg = f"EmailTriage failed: {stage} — {type(exc).__name__}: {str(exc)[:200]}"
    try:
        send(msg)
        _log("alert_sent", run_id=run_id, stage=stage)
    except Exception as alert_exc:  # noqa: BLE001 — never crash inside the alert path
        _log("alert_failed", run_id=run_id, stage=stage, error=repr(alert_exc))


def main() -> int:
    load_dotenv()
    _configure_logging()

    run_id = uuid.uuid4().hex
    t0 = time.perf_counter()
    _log("run_started", run_id=run_id, ts=datetime.now(timezone.utc).isoformat())

    try:
        gmail_accounts = load_accounts()
        imap_accounts = load_imap_accounts()
    except (ValueError, FileNotFoundError) as exc:
        _log("config_error", run_id=run_id, error=repr(exc))
        print(f"Configuration error: {exc}", file=sys.stderr)
        _log("run_finished", run_id=run_id, exit_code=2, total_duration_ms=_ms(t0))
        return 2

    fetchers: list[tuple[str, str, object, object]] = [
        ("gmail", a.name, a, fetch_unread_last_24h) for a in gmail_accounts
    ] + [
        ("imap", a.name, a, imap_fetch_unread_last_24h) for a in imap_accounts
    ]

    _log(
        "accounts_loaded",
        run_id=run_id,
        count=len(fetchers),
        gmail_count=len(gmail_accounts),
        imap_count=len(imap_accounts),
    )

    items: list[ClassifiedEmail] = []
    failed_accounts: list[tuple[str, str]] = []

    try:
        for provider, account_name, account, fetch_fn in fetchers:
            t_fetch = time.perf_counter()
            try:
                emails = fetch_fn(account)
            except Exception as exc:  # noqa: BLE001 — per-account isolation
                _log(
                    "account_fetch_failed",
                    run_id=run_id,
                    provider=provider,
                    account=account_name,
                    duration_ms=_ms(t_fetch),
                    error=repr(exc),
                )
                failed_accounts.append((account_name, repr(exc)))
                continue
            _log(
                "account_fetch_ok",
                run_id=run_id,
                provider=provider,
                account=account_name,
                count=len(emails),
                duration_ms=_ms(t_fetch),
            )

            t_cls = time.perf_counter()
            account_items: list[ClassifiedEmail] = []
            try:
                for email in emails:
                    account_items.append(
                        ClassifiedEmail(
                            account=account_name,
                            email=email,
                            classification=classify(email),
                        )
                    )
            except Exception as exc:  # noqa: BLE001 — per-account isolation
                _log(
                    "account_classify_failed",
                    run_id=run_id,
                    provider=provider,
                    account=account_name,
                    count=len(emails),
                    duration_ms=_ms(t_cls),
                    error=repr(exc),
                )
                failed_accounts.append((account_name, repr(exc)))
                continue
            items.extend(account_items)
            _log(
                "account_classify_ok",
                run_id=run_id,
                provider=provider,
                account=account_name,
                count=len(emails),
                duration_ms=_ms(t_cls),
            )

        t_build = time.perf_counter()
        chunks = build_digest(items)
        _log(
            "digest_built",
            run_id=run_id,
            chunk_count=len(chunks),
            total_chars=sum(len(c) for c in chunks),
            duration_ms=_ms(t_build),
        )

        t_send = time.perf_counter()
        try:
            send_digest(chunks)
        except TelegramSendError as exc:
            _log(
                "digest_send_failed",
                run_id=run_id,
                error=repr(exc),
                duration_ms=_ms(t_send),
            )
            _try_send_alert(stage="send_digest", exc=exc, run_id=run_id)
            _log(
                "run_finished",
                run_id=run_id,
                exit_code=1,
                total_duration_ms=_ms(t0),
                classified_total=len(items),
                failed_account_count=len(failed_accounts),
            )
            return 1
        _log(
            "digest_sent",
            run_id=run_id,
            chunk_count=len(chunks),
            duration_ms=_ms(t_send),
        )

        try:
            state_path = write_digest_state(items, run_id=run_id)
            if state_path is not None:
                _log(
                    "digest_state_written",
                    run_id=run_id,
                    path=str(state_path),
                    item_count=len(items),
                )
        except Exception as exc:  # noqa: BLE001 — never fail the run on state-write errors
            _log("digest_state_write_failed", run_id=run_id, error=repr(exc))

        if failed_accounts:
            names = ", ".join(name for name, _ in failed_accounts)
            try:
                send(f"EmailTriage — failed accounts: {names} — see logs")
                _log(
                    "partial_failure_alert_sent",
                    run_id=run_id,
                    failed_account_count=len(failed_accounts),
                )
            except Exception as exc:  # noqa: BLE001 — never crash inside alert path
                _log(
                    "partial_failure_alert_failed",
                    run_id=run_id,
                    error=repr(exc),
                )
            _log(
                "run_finished",
                run_id=run_id,
                exit_code=1,
                total_duration_ms=_ms(t0),
                classified_total=len(items),
                failed_account_count=len(failed_accounts),
            )
            return 1

        _log(
            "run_finished",
            run_id=run_id,
            exit_code=0,
            total_duration_ms=_ms(t0),
            classified_total=len(items),
            failed_account_count=0,
        )
        return 0

    except Exception as exc:  # noqa: BLE001 — catchall for unexpected escapes
        _log(
            "run_failed",
            run_id=run_id,
            stage="unexpected",
            error=repr(exc),
            traceback=traceback.format_exc(),
        )
        _try_send_alert(stage="unexpected", exc=exc, run_id=run_id)
        _log(
            "run_finished",
            run_id=run_id,
            exit_code=1,
            total_duration_ms=_ms(t0),
            classified_total=len(items),
            failed_account_count=len(failed_accounts),
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
