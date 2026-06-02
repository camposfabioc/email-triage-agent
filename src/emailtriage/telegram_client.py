"""Telegram delivery (Phase 4).

Sends plain-text messages to a single configured Telegram chat using the Bot
API. Surgical retry policy: transient errors (network, HTTP 5xx, HTTP 429)
are retried with exponential backoff; permanent errors (bad token / bad
chat_id / message too long) fail fast. The bot token is never written to
errors or log records.
"""

from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass

import httpx

_API_BASE = "https://api.telegram.org"
_HTTP_TIMEOUT_SECONDS = 30.0
_MAX_ATTEMPTS = 3
_BACKOFF_SCHEDULE: tuple[float, ...] = (1.0, 2.0, 4.0)
_RETRY_AFTER_CAP_S = 60.0
_INTER_CHUNK_SLEEP_S = 0.25

logger = logging.getLogger("emailtriage.telegram_client")


class TelegramSendError(RuntimeError):
    """Raised when a Telegram send finally fails (after retries) or hits a
    permanent error (4xx other than 429)."""


@dataclass(frozen=True)
class TelegramConfig:
    bot_token: str
    chat_id: str


def _load_config() -> TelegramConfig:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token:
        raise ValueError("TELEGRAM_BOT_TOKEN is not set")
    if not chat_id:
        raise ValueError("TELEGRAM_CHAT_ID is not set")
    return TelegramConfig(bot_token=token, chat_id=chat_id)


def _short_body(text: str, token: str) -> str:
    snippet = text.replace("\n", " ").strip()
    if len(snippet) > 200:
        snippet = snippet[:200] + "…"
    # Defensive: never echo the token even if it somehow appears in the body.
    return snippet.replace(token, "<redacted>")


def _retry_after_seconds(response: httpx.Response) -> float | None:
    header = response.headers.get("Retry-After")
    if header is not None:
        try:
            return float(header)
        except ValueError:
            pass
    try:
        data = response.json()
    except (ValueError, httpx.DecodingError):
        return None
    if isinstance(data, dict):
        params = data.get("parameters")
        if isinstance(params, dict):
            ra = params.get("retry_after")
            if isinstance(ra, (int, float)):
                return float(ra)
    return None


def send(text: str, *, config: TelegramConfig | None = None) -> None:
    """Send a single Telegram message. Raises ``TelegramSendError`` on failure."""
    cfg = config or _load_config()
    url = f"{_API_BASE}/bot{cfg.bot_token}/sendMessage"
    payload = {
        "chat_id": cfg.chat_id,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }

    last_reason = "unknown error"
    for attempt in range(1, _MAX_ATTEMPTS + 1):
        wait_s: float | None = None
        try:
            with httpx.Client(timeout=_HTTP_TIMEOUT_SECONDS) as client:
                response = client.post(url, json=payload)
        except httpx.HTTPError as exc:
            last_reason = f"network error: {type(exc).__name__}"
            logger.warning(
                "telegram send attempt %d/%d failed: %s",
                attempt,
                _MAX_ATTEMPTS,
                last_reason,
            )
            if attempt < _MAX_ATTEMPTS:
                time.sleep(_BACKOFF_SCHEDULE[attempt - 1])
            continue

        status = response.status_code
        if 200 <= status < 300:
            return

        body_snippet = _short_body(response.text, cfg.bot_token)

        if status == 429:
            retry_after = _retry_after_seconds(response)
            wait_s = (
                min(retry_after, _RETRY_AFTER_CAP_S)
                if retry_after is not None
                else _BACKOFF_SCHEDULE[attempt - 1]
            )
            last_reason = f"HTTP 429 rate-limited (retry_after={retry_after})"
        elif 500 <= status < 600:
            wait_s = _BACKOFF_SCHEDULE[attempt - 1]
            last_reason = f"HTTP {status}: {body_snippet}"
        else:
            # 4xx other than 429 — permanent. Fail fast, no retry.
            raise TelegramSendError(
                f"Telegram rejected request: HTTP {status} — {body_snippet}"
            )

        logger.warning(
            "telegram send attempt %d/%d transient failure: %s",
            attempt,
            _MAX_ATTEMPTS,
            last_reason,
        )
        if attempt < _MAX_ATTEMPTS:
            time.sleep(wait_s)

    logger.error("telegram send failed after %d attempts: %s", _MAX_ATTEMPTS, last_reason)
    raise TelegramSendError(
        f"Telegram send failed after {_MAX_ATTEMPTS} attempts: {last_reason}"
    )


def get_updates(
    offset: int,
    *,
    timeout: int = 0,
    config: TelegramConfig | None = None,
) -> list[dict]:
    """Fetch pending updates from Telegram via getUpdates (short poll by default).

    Returns the raw list of update objects. ``offset`` must be the first
    unprocessed ``update_id`` (caller persists it). Raises
    ``TelegramSendError`` on permanent 4xx; for transient errors we return
    an empty list so the caller can retry on the next cron tick.
    """
    cfg = config or _load_config()
    url = f"{_API_BASE}/bot{cfg.bot_token}/getUpdates"
    params = {"offset": offset, "timeout": timeout, "allowed_updates": ["message"]}
    try:
        with httpx.Client(timeout=_HTTP_TIMEOUT_SECONDS + timeout) as client:
            response = client.get(url, params=params)
    except httpx.HTTPError as exc:
        logger.warning("telegram getUpdates network error: %s", type(exc).__name__)
        return []
    status = response.status_code
    if 200 <= status < 300:
        try:
            data = response.json()
        except ValueError:
            return []
        if not isinstance(data, dict) or not data.get("ok"):
            return []
        result = data.get("result")
        return list(result) if isinstance(result, list) else []
    if status == 429 or 500 <= status < 600:
        logger.warning("telegram getUpdates transient HTTP %d", status)
        return []
    body_snippet = _short_body(response.text, cfg.bot_token)
    raise TelegramSendError(
        f"Telegram getUpdates rejected: HTTP {status} — {body_snippet}"
    )


def send_digest(chunks: list[str], *, config: TelegramConfig | None = None) -> None:
    """Send each chunk as a separate Telegram message, pausing between chunks.

    Raises ``TelegramSendError`` on the first chunk that fails after retries;
    later chunks are not attempted.
    """
    if not chunks:
        return
    cfg = config or _load_config()
    for i, chunk in enumerate(chunks):
        send(chunk, config=cfg)
        if i < len(chunks) - 1:
            time.sleep(_INTER_CHUNK_SLEEP_S)
