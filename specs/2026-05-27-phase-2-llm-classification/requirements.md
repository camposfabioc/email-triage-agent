# Phase 2 — Local LLM classification: Requirements

## Context
Third slice of work toward the EmailTriage agent described in [../mission.md](../mission.md). Phase 2 of [../roadmap.md](../roadmap.md) adds local LLM classification on top of the Phase 1 Gmail fetch. The deliverable is a callable `classifier.classify(email)` that takes an `Email` (from Phase 1) and returns a `Classification` with one of three categories and a one-sentence Brazilian Portuguese summary. The classifier talks to a local Ollama HTTP server. Phase 2 is library-level only — no orchestration, no digest formatting, no Telegram. The daily wiring lands in Phase 5.

## Scope

### In scope
- `Classification` dataclass with fields `category` (`ACTION` | `FYI` | `NOISE`) and `summary` (Brazilian Portuguese, 1 sentence)
- `classifier.classify(email: Email) -> Classification` calling Ollama's `/api/chat` endpoint
- Prompt design: task definition + the three categories with concrete examples drawn from [../original-requirements.md](../original-requirements.md) + a strict JSON schema instruction
- JSON output enforced via Ollama's `format: "json"` and validated app-side (category enum + non-empty summary)
- Retry-once on parse/validation failure; final fallback to `NOISE` with a flagged summary
- Input truncation: subject + from + snippet + first 2000 chars of `body_text`
- Configuration via env: `OLLAMA_HOST` (default `http://localhost:11434`) and `OLLAMA_MODEL` (default `qwen2.5:3b`)
- Unit tests with fixture emails and a mocked HTTP layer — no live Ollama calls in `pytest`
- Manual smoke-test script that classifies a few synthetic emails against the real Ollama server

### Out of scope (later phases)
- Iterating across the email list / orchestration (Phase 5)
- Digest formatting (Phase 3)
- Telegram delivery (Phase 4)
- Cron / RPi deployment (Phase 6)
- Model swap experiments / accuracy benchmarking on labeled data (Phase 7)
- Sender-domain pre-filtering to skip the LLM for obvious NOISE (Phase 7)
- Persisting classification results (Phase 7)

## Key decisions
- **Backend**: stays local. Ollama on `localhost:11434`, default model `qwen2.5:3b` (~2 GB at q4_K_M, ~5–10s/email on RPi 5 CPU). Mission's local-first principle is preserved; the RPi 5 is always-on so cron at 07:00 is reliable.
- **Endpoint**: Ollama `/api/chat` with `stream: false`, `format: "json"`, `options: {"temperature": 0}` for determinism.
- **Function signature**: `classify(email: Email) -> Classification`. Single-email API. The orchestrator in Phase 5 owns the loop. Keeps the function pure-ish and easy to test.
- **Return type**: `@dataclass(frozen=True) class Classification` with fields `category: Literal["ACTION","FYI","NOISE"]` and `summary: str`. Dataclass over dict so callers get type checking.
- **Summary language**: **Brazilian Portuguese**, always. The user is PT-BR; emails may be PT or EN; the digest is uniform. Enforced via prompt ("Responda sempre em português brasileiro").
- **Input shape sent to the LLM**: a compact block with `From`, `Subject`, `Snippet`, and `Body` (truncated to 2000 chars, with a `[…truncated]` marker when cut). Keeps prompt small and predictable.
- **Truncation rationale**: 2000 chars ≈ 500 tokens — bounded latency on RPi CPU, enough signal for triage. Long quoted replies and signatures rarely change the category.
- **Empty `body_text`**: still classify using subject + snippet only. Phase 1 already guarantees these fields exist.
- **JSON enforcement**: `format: "json"` (Ollama feature) + a one-line schema reminder in the prompt. App validates: `category` ∈ allowed set, `summary` is a non-empty trimmed string ≤ 200 chars.
- **Retry policy**: on parse failure or validation failure, retry the **same** call **once** (identical prompt, identical params). No prompt mutation — simpler, and the model's randomness is already 0 so this mostly catches transient HTTP errors. On second failure → fallback.
- **Fallback**: `Classification(category="NOISE", summary=f"[não classificado] {subject or '(sem assunto)'}")`. The flag prefix lets the digest visibly show that a classification failed without aborting the run.
- **HTTP errors**: connection errors / non-2xx are surfaced from the second attempt as the same fallback (not raised). Phase 5 will decide whether to count fallbacks as a run-level error; Phase 2 just returns the fallback `Classification` and logs at WARNING.
- **No module-level env reads**: `classify()` accepts an optional injected config object (or reads env inside the function body) so tests can override host/model without monkey-patching env. Matches the Phase 1 pattern of no module-scope env reads.
- **HTTP client**: `httpx` (already pinned in `requirements.txt` from Phase 0). Synchronous `httpx.Client`.
- **No new dependencies**.

## Prompt outline (informational; final wording lives in code)
- **System** (PT-BR):
  - Role: classificador de e-mails em três categorias.
  - Categories with crisp definitions from [../original-requirements.md](../original-requirements.md):
    - `ACTION` — requer resposta, decisão ou tarefa (convites direcionados, atualizações de voo, consultas médicas, contas a pagar, etc.)
    - `FYI` — informações relevantes sem ação explícita (confirmações de compra, documentos compartilhados, etc.)
    - `NOISE` — irrelevante (newsletters, marketing, notificações automáticas, etc.)
  - 2 short few-shot examples per category (concrete, drawn from the REQ.md flavor).
  - Output schema: `{"category": "ACTION|FYI|NOISE", "summary": "<uma frase em português brasileiro>"}`. JSON only, sem prosa.
- **User**: the truncated email block (`From: …`, `Subject: …`, `Snippet: …`, `Body: …`).

## Environment variables
Already in [../../.env.example](../../.env.example) from Phase 0:
- `OLLAMA_HOST` (default `http://localhost:11434`)
- `OLLAMA_MODEL` (default `qwen2.5:3b` — updated from Phase 0's original default as part of the RPi pivot)

No new env vars in this phase.

## Dependencies
- `httpx==0.27.2` — already pinned in [../../requirements.txt](../../requirements.txt) since Phase 0
- No new dependencies

## References
- Mission and principles: [../mission.md](../mission.md)
- Stack, model default, RPi deployment: [../tech-stack.md](../tech-stack.md)
- Phase ordering: [../roadmap.md](../roadmap.md)
- Original requirements (category definitions): [../original-requirements.md](../original-requirements.md)
- Phase 1 (`Email` dataclass shape): [../2026-05-18-phase-1-gmail-fetch/](../2026-05-18-phase-1-gmail-fetch/)
