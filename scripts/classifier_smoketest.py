"""Classify three synthetic emails against the local Ollama server and print results."""

from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from dotenv import load_dotenv

from emailtriage.classifier import classify
from emailtriage.gmail_client import Email


def _email(from_: str, subject: str, snippet: str, body: str) -> Email:
    return Email(
        account="smoketest",
        from_=from_,
        subject=subject,
        snippet=snippet,
        body_text=body,
        received_at=datetime.now(tz=timezone.utc),
    )


SAMPLES: list[Email] = [
    _email(
        from_="Skyline Air <noreply@skyline-air.example>",
        subject="Alteração no seu voo LA3456",
        snippet="O horário do seu voo foi alterado. Confirme a nova reserva.",
        body=(
            "Olá, informamos que o seu voo LA3456 do Rio de Janeiro para São Paulo "
            "foi remarcado de 08:00 para 11:30. Acesse o site para confirmar a nova "
            "reserva ou solicitar reembolso."
        ),
    ),
    _email(
        from_="Loja Prisma <pedidos@loja-prisma.example>",
        subject="Pedido #98765 confirmado",
        snippet="Seu pedido foi recebido e está em separação.",
        body=(
            "Obrigado pela sua compra. O pedido #98765 foi confirmado e será "
            "enviado em até 2 dias úteis. Você pode acompanhar pelo app."
        ),
    ),
    _email(
        from_="Dev Weekly <noreply@devweekly.example>",
        subject="This week in programming",
        snippet="Top stories curated for you.",
        body=(
            "Here are this week's top programming stories: 5 patterns for clean "
            "Python code, why Rust is winning, and more. Click to read."
        ),
    ),
]


def main() -> int:
    load_dotenv()

    failures = 0
    for i, email in enumerate(SAMPLES, start=1):
        print(f"--- sample {i} ---")
        print(f"From:    {email.from_}")
        print(f"Subject: {email.subject}")
        try:
            result = classify(email)
        except Exception as exc:  # noqa: BLE001 — smoketest surfaces any unexpected error
            print(f"ERROR: {exc!r}", file=sys.stderr)
            failures += 1
            continue
        print(f"Category: {result.category}")
        print(f"Summary:  {result.summary}")
        print()

    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
