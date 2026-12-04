# Phase 3 — Digest formatting: Requirements

## Context
Fifth slice of work toward the EmailTriage agent described in [../mission.md](../mission.md). Phase 3 of [../roadmap.md](../roadmap.md) turns the per-email `Classification` objects produced by Phase 2 into the human-readable digest that Phase 4 will send over Telegram. The deliverable is a pure function `formatter.build_digest(...)` that takes a list of classified emails (with their originating account) and returns a list of plain-text strings, each ≤ 4096 characters so it fits in a single Telegram message.

Phase 3 is library-level only: no Gmail, no Ollama, no Telegram, no env reads. The daily wiring lands in Phase 5.

## Scope

### In scope
- `ClassifiedEmail` dataclass (or equivalent) bundling `account: str`, `email: Email` (from Phase 1), `classification: Classification` (from Phase 2) so the formatter has a single typed input list
- `formatter.build_digest(items: list[ClassifiedEmail], *, today: date | None = None) -> list[str]` that:
  - Renders a header line on the first chunk
  - Groups items first by **account** (input order preserved), then by **category** in fixed order `ACTION → FYI → NOISE`
  - Emits a three-line block per email: sender / subject / `[CATEGORY] summary`
  - Omits empty categories within an account, and omits accounts that have zero emails
  - Renders a footer line on the last chunk with per-category totals
  - Splits the output into multiple strings whenever a single chunk would exceed 4096 chars — splitting **only** at email, category, or account boundaries, never mid-email
- Header format (PT-BR, first chunk only): `EmailTriage — DD/MM/YYYY — N e-mails`
- Footer format (last chunk only): `ACTION: x | FYI: y | NOISE: z`
- Empty input: returns a single chunk containing only the header (`… — 0 e-mails`) and the footer (`ACTION: 0 | FYI: 0 | NOISE: 0`). Keeps Phase 4's contract simple (`list[str]` always non-empty)
- Unit tests covering: nesting/order, omission of empty buckets, header/footer counts, chunk splitting at each allowed boundary, empty-input case, very-long-single-email handling
- No live I/O in tests — pure in/out

### Out of scope (later phases)
- Sending the chunks over Telegram (Phase 4)
- `main.py` orchestration that feeds the formatter (Phase 5)
- Cron / RPi deployment (Phase 6)
- Markdown/HTML formatting, emoji, or rich Telegram styling (Phase 7 if ever)
- Persisting digests for later review (Phase 7)
- Per-email Telegram messages (explicitly deferred in [../roadmap.md](../roadmap.md))

## Key decisions

- **Primary grouping by account, then by category**: the mission supports multiple Gmail accounts via Phase 1, and the user wants to read each inbox as a coherent block rather than have personal and work emails interleaved under a single `[ACTION]` heading. Within each account, the three categories still render in the fixed `ACTION → FYI → NOISE` order so the most urgent items appear first per account.
- **Input order preserved**: ordering within a category mirrors the order the orchestrator passes in. The orchestrator (Phase 5) decides chronology; the formatter does not re-sort. This keeps the formatter pure and avoids assumptions about whether `received_at` is set on every `Email`.
- **Three-line per-email block**:
  ```
  <from_>
  <subject or "(sem assunto)">
  [CATEGORY] <summary>
  ```
  Sender first because that is the strongest "is this for me?" signal; subject second; category + Portuguese summary third. Empty subjects fall back to `(sem assunto)` to match the Phase 2 fallback convention.
- **Return type `list[str]`**: always a list, length ≥ 1. Phase 4 iterates and sends one Telegram message per chunk. Simpler and more honest than `str | list[str]`.
- **Chunk size limit**: 4096 chars **per chunk**, matching Telegram's hard limit. The constant lives in `formatter.py` (`TELEGRAM_MAX_CHARS = 4096`) — no env var; this number is a property of Telegram, not configuration.
- **Split boundaries, in priority order**:
  1. Try the whole digest as one chunk.
  2. If too long, split at **account** boundaries.
  3. If a single account still exceeds the limit, split that account at **category** boundaries (each category block carries its `=== personal === [ACTION]` style headers).
  4. If a single category still exceeds the limit, split between **emails** within the category.
  5. If a single email block is itself larger than 4096 chars (subject + summary + sender pathologically long), truncate the subject and summary to fit, append `[truncado]` markers. Never break mid-line.
- **Header only on chunk 1, footer only on the last chunk**: keeps mid-chunks dense with content. Each chunk is otherwise self-describing because account/category subheaders repeat where needed.
- **Repeated subheaders across chunks**: when a single account's content spans multiple chunks, each chunk re-prints the `=== account: <name> ===` header at the top so the reader is never disoriented. Same for category sub-headers that continue across a split.
- **Pure function, no env, no I/O, no logging side effects**: matches the Phase 2 classifier's testability stance. `today` is injectable for tests; defaults to `date.today()` when `None`.
- **Date format `DD/MM/YYYY`**: matches PT-BR convention; consistent with the Portuguese summaries from Phase 2.
- **Counts come from the input list**, not from any external state: `N e-mails` in the header equals `len(items)`; per-category totals in the footer count items by `classification.category`.
- **No Markdown / no HTML**: Telegram is sent as plain text in this project. Brackets, pipes, and dashes are safe in plain mode; no escaping needed.
- **No new dependencies**: standard library only.

## Output sketch (informational; exact wording lives in code/tests)

```
EmailTriage — 28/05/2026 — 7 e-mails

=== account: personal ===
[ACTION]
joao@exemplo.com
Jantar sexta
[ACTION] Confirme presença no jantar de sexta.

maria@exemplo.com
Consulta médica 02/06
[ACTION] Reagendar a consulta médica de 2 de junho.

[FYI]
loja@x.com
Pedido #1234 enviado
[FYI] Seu pedido foi despachado e chega em 3 dias.

=== account: work ===
[ACTION]
chefe@empresa.com
Revisar proposta
[ACTION] Revisar proposta enviada e responder até amanhã.

[NOISE]
newsletter@empresa.com
Boletim semanal
[NOISE] Boletim semanal da empresa; sem ação necessária.

ACTION: 3 | FYI: 1 | NOISE: 3
```

## Environment variables
No new env vars. Phase 3 reads nothing from the environment.

## Dependencies
No new dependencies. Standard library only.

## References
- Mission and principles: [../mission.md](../mission.md)
- Stack and deployment target: [../tech-stack.md](../tech-stack.md)
- Phase ordering: [../roadmap.md](../roadmap.md)
- Original requirements (category definitions and digest line format): [../original-requirements.md](../original-requirements.md)
- Phase 1 (`Email` dataclass, `Account` model): [../2026-05-18-phase-1-gmail-fetch/](../2026-05-18-phase-1-gmail-fetch/)
- Phase 2 (`Classification` dataclass, fallback convention): [../2026-05-27-phase-2-llm-classification/](../2026-05-27-phase-2-llm-classification/)
- Phase 2.5 (shape of the integrated pipeline input): [../2026-05-27-phase-2.5-fetch-classify-integration/](../2026-05-27-phase-2.5-fetch-classify-integration/)
