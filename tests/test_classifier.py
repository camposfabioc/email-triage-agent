"""Phase 2 unit tests — classifier (mocked Ollama, no network)."""

from __future__ import annotations

import json
from datetime import datetime, timezone

import httpx
import pytest

from emailtriage import classifier
from emailtriage.classifier import (
    _SYSTEM_PROMPT,
    CATEGORIES,
    Classification,
    OllamaConfig,
    _build_user_prompt,
    _load_config,
    classify,
)
from emailtriage.gmail_client import Email


def _email(subject: str = "Hi", body_text: str = "olá") -> Email:
    return Email(
        account="personal",
        from_="Alice <a@x.com>",
        subject=subject,
        snippet="snippet text",
        body_text=body_text,
        received_at=datetime(2026, 5, 27, tzinfo=timezone.utc),
    )


# --- Classification dataclass ---


def test_classification_accepts_valid_category():
    c = Classification(category="ACTION", summary="precisa responder")
    assert c.category == "ACTION"
    assert c.summary == "precisa responder"


@pytest.mark.parametrize("bad", ["OTHER", "action", "", "URGENT"])
def test_classification_rejects_invalid_category(bad):
    with pytest.raises(ValueError, match="category"):
        Classification(category=bad, summary="x")


@pytest.mark.parametrize("bad", ["", "   "])
def test_classification_rejects_empty_summary(bad):
    with pytest.raises(ValueError, match="summary"):
        Classification(category="FYI", summary=bad)


# --- _load_config ---


def test_load_config_defaults(monkeypatch):
    monkeypatch.delenv("OLLAMA_HOST", raising=False)
    monkeypatch.delenv("OLLAMA_MODEL", raising=False)
    cfg = _load_config()
    assert cfg.host == "http://localhost:11434"
    assert cfg.model == "qwen2.5:3b"


def test_load_config_respects_env(monkeypatch):
    monkeypatch.setenv("OLLAMA_HOST", "http://pi.local:11434")
    monkeypatch.setenv("OLLAMA_MODEL", "qwen2.5:7b")
    cfg = _load_config()
    assert cfg.host == "http://pi.local:11434"
    assert cfg.model == "qwen2.5:7b"


# --- _SYSTEM_PROMPT content ---


def test_system_prompt_mentions_all_categories():
    for cat in CATEGORIES:
        assert cat in _SYSTEM_PROMPT


def test_system_prompt_is_portuguese():
    assert "português" in _SYSTEM_PROMPT.lower()


# --- _build_user_prompt ---


def test_build_user_prompt_includes_fields():
    email = _email(subject="Olá", body_text="corpo curto")
    prompt = _build_user_prompt(email)
    assert "From: Alice <a@x.com>" in prompt
    assert "Subject: Olá" in prompt
    assert "Snippet: snippet text" in prompt
    assert "Body: corpo curto" in prompt


def test_build_user_prompt_truncates_long_body():
    email = _email(body_text="x" * 3000)
    prompt = _build_user_prompt(email)
    assert "[…truncated]" in prompt
    body_section = prompt.split("Body: ", 1)[1]
    # 2000 chars + newline + truncation marker
    assert body_section.count("x") == 2000


def test_build_user_prompt_empty_subject_uses_placeholder():
    email = _email(subject="", body_text="corpo")
    prompt = _build_user_prompt(email)
    assert "Subject: (sem assunto)" in prompt


# --- classify: happy path per category ---


@pytest.mark.parametrize(
    "category,summary",
    [
        ("ACTION", "Voo remarcado, exige confirmação."),
        ("FYI", "Confirmação de pedido recebida."),
        ("NOISE", "Newsletter semanal."),
    ],
)
def test_classify_happy_path(monkeypatch, category, summary):
    monkeypatch.setattr(
        classifier,
        "_call_ollama",
        lambda cfg, sys_p, user_p: json.dumps({"category": category, "summary": summary}),
    )
    result = classify(_email(), config=OllamaConfig(host="x", model="y"))
    assert result.category == category
    assert result.summary == summary


def test_classify_strips_whitespace_from_summary(monkeypatch):
    monkeypatch.setattr(
        classifier,
        "_call_ollama",
        lambda cfg, sys_p, user_p: json.dumps({"category": "FYI", "summary": "  resumo  "}),
    )
    result = classify(_email(), config=OllamaConfig(host="x", model="y"))
    assert result.summary == "resumo"


# --- classify: retry behavior ---


def test_classify_retries_once_on_invalid_json(monkeypatch):
    responses = iter(["not json at all", json.dumps({"category": "ACTION", "summary": "ok"})])
    monkeypatch.setattr(classifier, "_call_ollama", lambda *a, **kw: next(responses))
    result = classify(_email(), config=OllamaConfig(host="x", model="y"))
    assert result.category == "ACTION"
    assert result.summary == "ok"


def test_classify_retries_once_on_unknown_category(monkeypatch):
    responses = iter(
        [
            json.dumps({"category": "URGENT", "summary": "x"}),
            json.dumps({"category": "FYI", "summary": "depois deu certo"}),
        ]
    )
    monkeypatch.setattr(classifier, "_call_ollama", lambda *a, **kw: next(responses))
    result = classify(_email(), config=OllamaConfig(host="x", model="y"))
    assert result.category == "FYI"
    assert result.summary == "depois deu certo"


# --- classify: fallback ---


def test_classify_fallback_after_two_invalid_responses(monkeypatch):
    monkeypatch.setattr(classifier, "_call_ollama", lambda *a, **kw: "garbage")
    result = classify(_email(subject="Pagar boleto"), config=OllamaConfig(host="x", model="y"))
    assert result.category == "NOISE"
    assert result.summary == "[não classificado] Pagar boleto"


def test_classify_fallback_after_two_http_errors(monkeypatch):
    def boom(*a, **kw):
        raise httpx.ConnectError("nope")

    monkeypatch.setattr(classifier, "_call_ollama", boom)
    result = classify(_email(subject="Olá"), config=OllamaConfig(host="x", model="y"))
    assert result.category == "NOISE"
    assert result.summary == "[não classificado] Olá"


def test_classify_fallback_uses_placeholder_when_subject_empty(monkeypatch):
    monkeypatch.setattr(classifier, "_call_ollama", lambda *a, **kw: "garbage")
    result = classify(_email(subject=""), config=OllamaConfig(host="x", model="y"))
    assert result.category == "NOISE"
    assert result.summary == "[não classificado] (sem assunto)"


def test_classify_calls_ollama_at_most_twice(monkeypatch):
    calls = {"n": 0}

    def counter(*a, **kw):
        calls["n"] += 1
        return "garbage"

    monkeypatch.setattr(classifier, "_call_ollama", counter)
    classify(_email(), config=OllamaConfig(host="x", model="y"))
    assert calls["n"] == 2
