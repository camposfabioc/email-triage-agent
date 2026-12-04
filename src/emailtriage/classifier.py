"""LLM classification via Ollama (Phase 2)."""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass

import httpx

from emailtriage.gmail_client import Email

CATEGORIES: tuple[str, ...] = ("ACTION", "FYI", "NOISE")
_BODY_CHAR_LIMIT = 2000
_HTTP_TIMEOUT_SECONDS = 120.0

logger = logging.getLogger("emailtriage.classifier")

_SYSTEM_PROMPT = """Você é um classificador de e-mails pessoais. Para cada mensagem, atribua exatamente uma das três categorias e produza um resumo de UMA frase em português brasileiro.

Categorias:
- ACTION: exige resposta, decisão ou tarefa do destinatário. Exemplos: convite direcionado a mim, atualização de voo, consulta médica, conta a pagar, solicitação de aprovação. NÃO inclui alertas automáticos de segurança (Google, Apple, bancos) que apenas notificam atividade da própria conta — esses são FYI mesmo quando pedem "verifique se foi você".
- FYI: informação relevante sem ação explícita. Exemplos: confirmação de compra, documento compartilhado comigo, recibo, atualização de pedido entregue, security alert do google.
- NOISE: irrelevante para mim. Exemplos: newsletter, e-mail de marketing, notificação automática genérica, promoção, alerta de rede social.

Exemplos:
1) De: reservas@voos-azul.example / Assunto: "Seu voo LA3456 foi alterado" -> {"category":"ACTION","summary":"Voo LA3456 foi remarcado e exige confirmação ou nova reserva."}
2) De: agenda@clinica-saude.example / Assunto: "Lembrete: consulta amanhã às 9h" -> {"category":"ACTION","summary":"Lembrete de consulta médica marcada para amanhã às 9h."}
3) De: pedidos@loja-central.example / Assunto: "Pedido confirmado #12345" -> {"category":"FYI","summary":"Confirmação do pedido #12345 efetuado na loja."}
4) De: docs-noreply@workspace.example / Assunto: "Maria compartilhou um documento com você" -> {"category":"FYI","summary":"Maria compartilhou um documento no Google Drive."}
5) De: newsletter@blog-tech.example / Assunto: "This week in programming" -> {"category":"NOISE","summary":"Newsletter semanal do Medium sobre programação."}
6) De: promo@mercado-top.example / Assunto: "50% OFF só hoje!" -> {"category":"NOISE","summary":"E-mail promocional com desconto por tempo limitado."}
7) De: no-reply@accounts.workspace.example / Assunto: "Security alert" -> {"category":"FYI", "summary":"E-mail genérico de segurança do google, alerta se não foi vc"}

Responda APENAS com um objeto JSON válido no formato:
{"category": "ACTION" | "FYI" | "NOISE", "summary": "<uma frase em português brasileiro>"}
Sem texto adicional, sem markdown, sem explicações."""


@dataclass(frozen=True)
class Classification:
    category: str
    summary: str

    def __post_init__(self) -> None:
        if self.category not in CATEGORIES:
            raise ValueError(f"category must be one of {CATEGORIES}, got {self.category!r}")
        if not self.summary or not self.summary.strip():
            raise ValueError("summary must be a non-empty string")


@dataclass(frozen=True)
class OllamaConfig:
    host: str
    model: str


def _load_config() -> OllamaConfig:
    host = os.environ.get("OLLAMA_HOST", "http://localhost:11434").strip() or "http://localhost:11434"
    model = os.environ.get("OLLAMA_MODEL", "qwen2.5:3b").strip() or "qwen2.5:3b"
    return OllamaConfig(host=host, model=model)


def _build_user_prompt(email: Email) -> str:
    body = email.body_text or ""
    if len(body) > _BODY_CHAR_LIMIT:
        body = body[:_BODY_CHAR_LIMIT] + "\n[…truncated]"
    subject = email.subject or "(sem assunto)"
    return (
        f"From: {email.from_}\n"
        f"Subject: {subject}\n"
        f"Snippet: {email.snippet}\n"
        f"Body: {body}"
    )


def _call_ollama(config: OllamaConfig, system: str, user: str) -> str:
    url = f"{config.host.rstrip('/')}/api/chat"
    payload = {
        "model": config.model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "stream": False,
        "format": "json",
        "options": {"temperature": 0},
    }
    with httpx.Client(timeout=_HTTP_TIMEOUT_SECONDS) as client:
        response = client.post(url, json=payload)
        response.raise_for_status()
        data = response.json()
    return data["message"]["content"]


def _parse(content: str) -> Classification:
    obj = json.loads(content)
    category = obj.get("category")
    summary = obj.get("summary")
    if category not in CATEGORIES:
        raise ValueError(f"invalid category: {category!r}")
    if not isinstance(summary, str) or not summary.strip():
        raise ValueError("missing or empty summary")
    return Classification(category=category, summary=summary.strip())


def _fallback(email: Email) -> Classification:
    subject = email.subject if email.subject else "(sem assunto)"
    return Classification(category="NOISE", summary=f"[não classificado] {subject}")


def classify(email: Email, config: OllamaConfig | None = None) -> Classification:
    cfg = config or _load_config()
    user_prompt = _build_user_prompt(email)

    for attempt in (1, 2):
        try:
            content = _call_ollama(cfg, _SYSTEM_PROMPT, user_prompt)
            return _parse(content)
        except (httpx.HTTPError, json.JSONDecodeError, ValueError, KeyError) as exc:
            logger.warning(
                "classify attempt %d failed for subject=%r: %s",
                attempt,
                email.subject,
                exc,
            )

    return _fallback(email)
