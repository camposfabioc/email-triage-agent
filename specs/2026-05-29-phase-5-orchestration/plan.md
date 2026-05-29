# Phase 5 — End-to-end orchestration: Plan

Numbered task groups, executed in order. Each group ends in a verifiable state.

## 1. Roadmap update
- Refresh [../roadmap.md](../roadmap.md) Phase 5 bullets to reflect the agreed scope: partial-digest-on-failure, empty-day heartbeat via `build_digest([])`, JSON-lines structured logging with `run_id`, two-message failure surface (digest + separate alert), exit codes `0/1/2`.

## 2. `main.py` structured-logging helper
In `src/emailtriage/main.py`:
- `from __future__ import annotations`, imports for `json`, `logging`, `sys`, `time`, `traceback`, `uuid`, `datetime`.
- Module logger `logger = logging.getLogger("emailtriage.main")`.
- `_JsonFormatter(logging.Formatter)`: `format(record)` returns `json.dumps({"ts": ..., "level": record.levelname, "event": record.msg, **getattr(record, "extra_fields", {})})`. Always single-line, no trailing newline beyond what logging adds.
- `_configure_logging() -> None`: install one `StreamHandler(sys.stdout)` on the `emailtriage` root logger with `_JsonFormatter`, level `INFO`. Idempotent (guard if handlers already present, since tests may call `main()` multiple times).
- `_log(event: str, **fields) -> None`: thin wrapper `logger.info(event, extra={"extra_fields": fields})`. Used at every stage boundary.

## 3. Pipeline skeleton in `main()`
- `def main() -> int:`
  - `load_dotenv()`.
  - `_configure_logging()`.
  - `run_id = uuid.uuid4().hex`; `t0 = time.perf_counter()`.
  - `_log("run_started", run_id=run_id, ts=datetime.utcnow().isoformat() + "Z")`.
  - Wrap the rest in `try: ... except Exception:` to catch the unexpected (digest build, formatter, anything). Specific config / per-account paths are handled before that point.

## 4. Config + account load (exit 2 path)
- `try: accounts = load_accounts()` `except ValueError as exc:`
  - `_log("config_error", run_id=run_id, error=repr(exc))`.
  - `print(f"Configuration error: {exc}", file=sys.stderr)`.
  - `return 2` — **no Telegram interaction** (Telegram env may be missing too on a fresh setup).
- `_log("accounts_loaded", run_id=run_id, count=len(accounts))`.

## 5. Per-account fetch + classify loop
- `items: list[ClassifiedEmail] = []`
- `failed_accounts: list[tuple[str, str]] = []`  # (name, repr(exc))
- For `account in accounts`:
  - `t_fetch = time.perf_counter()`
  - `try: emails = fetch_unread_last_24h(account)`
  - `except Exception as exc:`
    - `_log("account_fetch_failed", run_id=run_id, account=account.name, duration_ms=int((time.perf_counter()-t_fetch)*1000), error=repr(exc))`
    - `failed_accounts.append((account.name, repr(exc)))`
    - `continue`
  - `_log("account_fetch_ok", run_id=run_id, account=account.name, count=len(emails), duration_ms=int((time.perf_counter()-t_fetch)*1000))`
  - `t_cls = time.perf_counter()`
  - `try:`
    - `for email in emails: items.append(ClassifiedEmail(account=account.name, email=email, classification=classify(email)))`
  - `except Exception as exc:`
    - `_log("account_classify_failed", run_id=run_id, account=account.name, count=len(emails), duration_ms=int((time.perf_counter()-t_cls)*1000), error=repr(exc))`
    - `failed_accounts.append((account.name, repr(exc)))`
    - `continue`
  - `_log("account_classify_ok", run_id=run_id, account=account.name, count=len(emails), duration_ms=int((time.perf_counter()-t_cls)*1000))`

## 6. Build + send digest (with top-level failure alert)
- `t_build = time.perf_counter()`
- `chunks = build_digest(items)`  # works for empty `items` (heartbeat)
- `_log("digest_built", run_id=run_id, chunk_count=len(chunks), total_chars=sum(len(c) for c in chunks), duration_ms=int((time.perf_counter()-t_build)*1000))`
- `t_send = time.perf_counter()`
- `try:`
  - `send_digest(chunks)`
  - `_log("digest_sent", run_id=run_id, chunk_count=len(chunks), duration_ms=int((time.perf_counter()-t_send)*1000))`
- `except TelegramSendError as exc:`
  - `_log("digest_send_failed", run_id=run_id, error=repr(exc), duration_ms=int((time.perf_counter()-t_send)*1000))`
  - `_try_send_alert(stage="send_digest", exc=exc, run_id=run_id)`
  - `_log("run_finished", run_id=run_id, exit_code=1, total_duration_ms=int((time.perf_counter()-t0)*1000), classified_total=len(items), failed_account_count=len(failed_accounts))`
  - `return 1`

## 7. Partial-failure alert (after digest delivered)
- If `failed_accounts`:
  - `names = ", ".join(name for name, _ in failed_accounts)`
  - `try:`
    - `send(f"EmailTriage — failed accounts: {names} — see logs")`
    - `_log("partial_failure_alert_sent", run_id=run_id, failed_account_count=len(failed_accounts))`
  - `except Exception as exc:` (`TelegramSendError` or anything else — never crash inside alert)
    - `_log("partial_failure_alert_failed", run_id=run_id, error=repr(exc))`
  - `_log("run_finished", run_id=run_id, exit_code=1, ...)`; `return 1`
- Else:
  - `_log("run_finished", run_id=run_id, exit_code=0, total_duration_ms=..., classified_total=len(items), failed_account_count=0)`
  - `return 0`

## 8. Top-level catchall + module entry
- Outer `try/except Exception as exc:` around steps 5–7 (after the exit-2 config block) catches anything unexpected (e.g. a formatter bug). Inside:
  - `_log("run_failed", run_id=run_id, stage="unknown", error=repr(exc), traceback=traceback.format_exc())`
  - `_try_send_alert(stage="unexpected", exc=exc, run_id=run_id)`
  - `_log("run_finished", run_id=run_id, exit_code=1, total_duration_ms=..., classified_total=len(items), failed_account_count=len(failed_accounts))`
  - `return 1`
- Helper `_try_send_alert(*, stage: str, exc: Exception, run_id: str) -> None`:
  - `msg = f"EmailTriage failed: {stage} — {type(exc).__name__}: {str(exc)[:200]}"`
  - `try: send(msg)` → `_log("alert_sent", run_id=run_id, stage=stage)`
  - `except Exception as alert_exc: _log("alert_failed", run_id=run_id, stage=stage, error=repr(alert_exc))`
- `if __name__ == "__main__": raise SystemExit(main())`.

## 9. Unit tests
New file `tests/test_main.py`. Strategy: monkeypatch the symbols *as imported into `emailtriage.main`* (`load_accounts`, `fetch_unread_last_24h`, `classify`, `build_digest`, `send_digest`, `send`, `load_dotenv`). Capture log output by attaching a list-collecting handler to the `emailtriage` logger before each test (or use `caplog`).

Cases:
- **Happy path, 2 accounts, 3 emails total**: all stages log, `send_digest` called once with the formatter's chunk list, no `send` (no alert), returns `0`. Assert event sequence: `run_started → accounts_loaded → account_fetch_ok×2 → account_classify_ok×2 → digest_built → digest_sent → run_finished(exit_code=0)`.
- **Empty heartbeat**: `fetch_unread_last_24h` returns `[]` for all accounts, `build_digest([])` is called and its output is passed to `send_digest`. Returns `0`. Asserts `classified_total=0` in `run_finished`.
- **One account fetch fails**: account A raises `RuntimeError("auth expired")`; account B succeeds with 2 emails. Digest contains only B's items, `send_digest` called once, then `send` called once with `"EmailTriage — failed accounts: A — see logs"`. Returns `1`.
- **One account classify fails mid-loop**: simulate `classify` raising on the second email of account A; A is recorded as failed (no partial-account inclusion), B's items still in digest. Returns `1`.
- **All accounts fail**: digest still built (empty) and sent, alert message sent listing all account names, returns `1`.
- **`load_accounts` raises `ValueError`**: returns `2`, no `send_digest`/`send` calls, no `run_started→digest_built` events past `config_error`.
- **`send_digest` raises `TelegramSendError`**: alert `send` is called with `f"EmailTriage failed: send_digest — TelegramSendError: ..."`, returns `1`.
- **`send_digest` raises AND alert `send` also raises**: no exception escapes `main`, `alert_failed` event logged, returns `1`.
- **Unexpected formatter exception**: monkeypatch `build_digest` to raise `RuntimeError`. `alert_sent` event present, returns `1`.
- **Logging format**: assert one specific log line parses as JSON and contains expected keys (`event`, `ts`, `run_id`, plus stage fields).
- **`run_id` stable across stages**: extract `run_id` from `run_started`, assert every other event in the same run carries the same `run_id`.
- **No retry at orchestration layer**: when `send_digest` raises, it's only called once (not retried by `main`).

## 10. README update
New "Phase 5 — End-to-end orchestration" section in `README.md`:
1. What it does: one-command daily run (`python -m emailtriage.main`).
2. Pre-reqs: every prior phase's env vars present (point to Phase 1/2/4 sections).
3. Exit codes (`0` success, `1` partial/send failure, `2` config error).
4. Failure model: partial digest + separate alert; top-level failures send a short Telegram alert; alert errors are swallowed.
5. Logging: JSON-lines to stdout, one event per stage boundary, correlated by `run_id`. Quick `jq` snippet for filtering by event.
6. Empty-day heartbeat: confirms a "0 e-mails" message is the expected morning behavior on quiet days.

## 11. Manual verification
- `python -m pytest tests/test_main.py -v` — all green.
- `python -m pytest` — full suite still green (Phase 1/2/3/4 unaffected).
- `python -m emailtriage.main` against real Gmail + Ollama + Telegram:
  - Digest message lands in the chat.
  - Stdout contains a stream of JSON-lines events, all sharing one `run_id`.
  - Exit code `0`.
- Force a partial failure: temporarily point one account's token file to a non-existent path, rerun:
  - Digest still arrives covering the other account.
  - A second Telegram message lists the failed account by name.
  - Exit code `1`.
- Force a config error: blank `GMAIL_ACCOUNTS` in `.env`, rerun:
  - Exit code `2`, stderr names the missing config, no Telegram messages sent.
- Force a delivery failure: corrupt `TELEGRAM_BOT_TOKEN`, rerun:
  - Stdout shows `digest_send_failed` and `alert_failed` (since the alert uses the same broken token).
  - Exit code `1`. Bot token never appears in stdout (Phase 4 redaction inherited).

## 12. Commit
- `git add` curated paths:
  - `src/emailtriage/main.py`
  - `tests/test_main.py`
  - `README.md`
  - `specs/roadmap.md`
  - `specs/2026-05-29-phase-5-orchestration/`
- Commit message: `Phase 5: end-to-end orchestration with structured logging and partial-failure alerts`
