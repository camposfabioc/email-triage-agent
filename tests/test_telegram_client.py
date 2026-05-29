"""Phase 4 unit tests — Telegram client (mocked HTTP, no network, no sleep)."""

from __future__ import annotations

import httpx
import pytest

from emailtriage import telegram_client
from emailtriage.telegram_client import (
    TelegramConfig,
    TelegramSendError,
    _load_config,
    send,
    send_digest,
)

_CFG = TelegramConfig(bot_token="secret_token_xyz", chat_id="42")


# ---------- HTTP mocking infrastructure ----------


def _resp(status: int, body: str = "", headers: dict | None = None) -> httpx.Response:
    req = httpx.Request("POST", "https://api.telegram.org/bot/sendMessage")
    return httpx.Response(status, text=body, headers=headers or {}, request=req)


class _FakeClient:
    def __init__(self, scripted, recorder):
        self._scripted = scripted
        self._recorder = recorder

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def post(self, url, *, json):
        self._recorder["calls"].append({"url": url, "json": json})
        if not self._scripted:
            raise AssertionError("no more scripted responses")
        item = self._scripted.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


@pytest.fixture
def http(monkeypatch):
    """Patches httpx.Client and time.sleep; returns a recorder dict."""
    recorder = {"calls": [], "sleeps": [], "scripted": []}

    def factory(*a, **kw):
        return _FakeClient(recorder["scripted"], recorder)

    monkeypatch.setattr(telegram_client.httpx, "Client", factory)
    monkeypatch.setattr(telegram_client.time, "sleep", lambda s: recorder["sleeps"].append(s))
    return recorder


# ---------- _load_config ----------


def test_load_config_reads_env(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "abc")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "99")
    cfg = _load_config()
    assert cfg == TelegramConfig(bot_token="abc", chat_id="99")


@pytest.mark.parametrize("missing", ["TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"])
def test_load_config_raises_when_missing(monkeypatch, missing):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "abc")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "99")
    monkeypatch.delenv(missing, raising=False)
    with pytest.raises(ValueError, match=missing):
        _load_config()


# ---------- send: success path ----------


def test_send_success_first_attempt(http):
    http["scripted"] = [_resp(200, '{"ok":true}')]
    send("hello", config=_CFG)
    assert len(http["calls"]) == 1
    assert http["sleeps"] == []
    call = http["calls"][0]
    assert call["url"] == "https://api.telegram.org/botsecret_token_xyz/sendMessage"
    assert call["json"] == {
        "chat_id": "42",
        "text": "hello",
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }


# ---------- send: transient errors → retry → succeed ----------


def test_send_retries_on_5xx_then_succeeds(http):
    http["scripted"] = [_resp(503, "busy"), _resp(200, '{"ok":true}')]
    send("hi", config=_CFG)
    assert len(http["calls"]) == 2
    assert http["sleeps"] == [1.0]


def test_send_retries_on_network_error_then_succeeds(http):
    http["scripted"] = [httpx.ConnectError("dns"), _resp(200, '{"ok":true}')]
    send("hi", config=_CFG)
    assert len(http["calls"]) == 2
    assert http["sleeps"] == [1.0]


# ---------- send: 429 handling ----------


def test_send_429_honors_retry_after_header(http):
    http["scripted"] = [
        _resp(429, '{"ok":false}', headers={"Retry-After": "3"}),
        _resp(200, '{"ok":true}'),
    ]
    send("hi", config=_CFG)
    assert http["sleeps"] == [3.0]


def test_send_429_honors_parameters_retry_after_json(http):
    http["scripted"] = [
        _resp(429, '{"ok":false,"parameters":{"retry_after":7}}'),
        _resp(200, '{"ok":true}'),
    ]
    send("hi", config=_CFG)
    assert http["sleeps"] == [7.0]


def test_send_429_caps_retry_after_at_cap(http):
    http["scripted"] = [
        _resp(429, "", headers={"Retry-After": "9999"}),
        _resp(200, '{"ok":true}'),
    ]
    send("hi", config=_CFG)
    assert http["sleeps"] == [telegram_client._RETRY_AFTER_CAP_S]


def test_send_429_without_retry_after_falls_back_to_backoff(http):
    http["scripted"] = [_resp(429, ""), _resp(200, '{"ok":true}')]
    send("hi", config=_CFG)
    assert http["sleeps"] == [1.0]


# ---------- send: permanent failure (no retry) ----------


def test_send_400_raises_immediately_no_retry(http):
    http["scripted"] = [_resp(400, '{"description":"Bad Request: chat not found"}')]
    with pytest.raises(TelegramSendError, match="HTTP 400"):
        send("hi", config=_CFG)
    assert len(http["calls"]) == 1
    assert http["sleeps"] == []


def test_send_401_raises_immediately_no_retry(http):
    http["scripted"] = [_resp(401, "Unauthorized")]
    with pytest.raises(TelegramSendError, match="HTTP 401"):
        send("hi", config=_CFG)
    assert len(http["calls"]) == 1


# ---------- send: exhaust retries ----------


def test_send_exhausts_retries_on_persistent_5xx(http):
    http["scripted"] = [_resp(500, "boom")] * 3
    with pytest.raises(TelegramSendError, match="after 3 attempts"):
        send("hi", config=_CFG)
    assert len(http["calls"]) == 3
    assert http["sleeps"] == [1.0, 2.0]  # no sleep after final attempt


# ---------- send: token redaction ----------


def test_send_error_message_does_not_contain_bot_token(http):
    http["scripted"] = [_resp(400, "Unauthorized: token secret_token_xyz used wrong")]
    with pytest.raises(TelegramSendError) as exc_info:
        send("hi", config=_CFG)
    assert "secret_token_xyz" not in str(exc_info.value)
    assert "<redacted>" in str(exc_info.value)


def test_send_exhausted_error_does_not_contain_bot_token(http):
    http["scripted"] = [_resp(500, "Internal secret_token_xyz problem")] * 3
    with pytest.raises(TelegramSendError) as exc_info:
        send("hi", config=_CFG)
    assert "secret_token_xyz" not in str(exc_info.value)


# ---------- send_digest ----------


def test_send_digest_sends_each_chunk_with_inter_chunk_sleep(http):
    http["scripted"] = [_resp(200, '{"ok":true}')] * 3
    send_digest(["a", "b", "c"], config=_CFG)
    assert len(http["calls"]) == 3
    texts = [c["json"]["text"] for c in http["calls"]]
    assert texts == ["a", "b", "c"]
    # 2 inter-chunk sleeps, no per-chunk retry sleeps
    assert http["sleeps"] == [
        telegram_client._INTER_CHUNK_SLEEP_S,
        telegram_client._INTER_CHUNK_SLEEP_S,
    ]


def test_send_digest_stops_on_failure(http):
    http["scripted"] = [
        _resp(200, '{"ok":true}'),
        _resp(400, "Bad Request"),
    ]
    with pytest.raises(TelegramSendError):
        send_digest(["a", "b", "c"], config=_CFG)
    # Two POSTs (chunk 1 success, chunk 2 fail), chunk 3 never attempted.
    assert len(http["calls"]) == 2
    # One inter-chunk sleep after chunk 1; no sleep after the failing chunk 2.
    assert http["sleeps"] == [telegram_client._INTER_CHUNK_SLEEP_S]


def test_send_digest_noop_on_empty_list(http):
    send_digest([], config=_CFG)
    assert http["calls"] == []
    assert http["sleeps"] == []
