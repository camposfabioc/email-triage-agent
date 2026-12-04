# Phase 2 — Local LLM classification: Plan

Numbered task groups, executed in order. Each group ends in a verifiable state.

## 1. `Classification` dataclass
In `src/emailtriage/classifier.py`:
- Define the allowed categories as a module-level constant tuple: `CATEGORIES = ("ACTION", "FYI", "NOISE")`
- `@dataclass(frozen=True) class Classification:` with fields
  - `category: str` — one of `CATEGORIES` (validated at construction time via `__post_init__`)
  - `summary: str` — non-empty, trimmed, Brazilian Portuguese, 1 sentence

## 2. Ollama config helper (internal)
- `@dataclass(frozen=True) class OllamaConfig:` with fields
  - `host: str` (e.g. `http://localhost:11434`)
  - `model: str` (e.g. `qwen2.5:3b`)
- `def _load_config() -> OllamaConfig:` reads `OLLAMA_HOST` (default `http://localhost:11434`) and `OLLAMA_MODEL` (default `qwen2.5:3b`) from env. No module-level env reads.

## 3. Prompt builders
- Module-level constant `_SYSTEM_PROMPT` (PT-BR string): role definition, three category definitions with the wording from [../original-requirements.md](../original-requirements.md), two short few-shot examples per category, and an explicit JSON-only schema instruction.
- `def _build_user_prompt(email: Email) -> str` — formats the truncated email block:
  ```
  From: <email.from_>
  Subject: <email.subject or "(sem assunto)">
  Snippet: <email.snippet>
  Body: <truncated body_text>
  ```
  Truncation: if `len(body_text) > 2000`, slice to 2000 chars and append `\n[…truncated]`.

## 4. Ollama HTTP call (internal)
- `def _call_ollama(config: OllamaConfig, system: str, user: str) -> str` — single attempt
- POST to `f"{config.host}/api/chat"` with body:
  ```json
  {
    "model": "<config.model>",
    "messages": [
      {"role": "system", "content": "<system>"},
      {"role": "user", "content": "<user>"}
    ],
    "stream": false,
    "format": "json",
    "options": {"temperature": 0}
  }
  ```
- `httpx.Client(timeout=120.0)` (RPi 5 CPU inference can take tens of seconds; 120s is generous)
- Raises `httpx.HTTPError` on transport error or non-2xx; returns `response.json()["message"]["content"]` (a JSON string per Ollama's `format: "json"` contract)

## 5. JSON parsing + validation
- `def _parse(content: str) -> Classification` — `json.loads(content)`, then:
  - assert `obj["category"]` ∈ `CATEGORIES`
  - assert `obj["summary"]` is a non-empty string after `.strip()`
  - return `Classification(category=obj["category"], summary=obj["summary"].strip())`
- Raises `ValueError` on any failure (the caller decides retry/fallback)

## 6. Public `classify()` API with retry + fallback
- `def classify(email: Email, config: OllamaConfig | None = None) -> Classification:`
  - `config = config or _load_config()`
  - Build `system` and `user` prompts once
  - **Attempt 1**: try `_call_ollama` + `_parse`. On any exception (`httpx.HTTPError`, `ValueError`, `json.JSONDecodeError`), log WARNING and continue.
  - **Attempt 2** (identical call): same try. On failure, log WARNING.
  - **Fallback**: return `Classification(category="NOISE", summary=f"[não classificado] {email.subject or '(sem assunto)'}")`
- Uses the `logging` module (stdlib); logger name `emailtriage.classifier`

## 7. Manual smoke-test script
- `scripts/classifier_smoketest.py`:
  - Loads `.env`
  - Builds 3 synthetic `Email` objects, one per expected category (one obvious ACTION like a bill, one obvious FYI like a purchase confirmation, one obvious NOISE like a marketing newsletter)
  - For each: print the email summary line, call `classify(email)`, print the resulting `Classification`
  - Exits 0 if all three calls return (regardless of category accuracy — accuracy tuning is Phase 7)
  - Exits 1 if any call raises

## 8. Unit tests (mocked HTTP)
In `tests/test_classifier.py`:
- Use a fixture that monkeypatches `_call_ollama` to return canned JSON strings (no real HTTP).
- Cases:
  - **Happy path — each category**: three subtests asserting a canned `{"category":"ACTION","summary":"…"}` etc. parses into the right `Classification`.
  - **Whitespace in summary**: canned response with leading/trailing spaces → summary stripped.
  - **First attempt invalid JSON, second valid**: monkeypatch returns garbage then valid → returns the second-attempt `Classification`.
  - **First attempt unknown category, second valid**: `{"category":"OTHER",…}` then valid → returns the second-attempt `Classification`.
  - **Both attempts fail (invalid JSON twice)**: returns fallback `Classification(category="NOISE", summary="[não classificado] <subject>")`.
  - **Both attempts fail with HTTP error**: monkeypatch raises `httpx.ConnectError` twice → fallback returned, no exception propagated.
  - **Empty subject in fallback**: when `email.subject == ""`, fallback summary uses `(sem assunto)`.
  - **Body truncation**: build an `Email` with `body_text="x"*3000`, capture the `user` argument passed to `_call_ollama`, assert it contains `[…truncated]` and is at most ~2100 chars in the Body section.
- A second fixture file (or inline) tests `_load_config`:
  - Defaults applied when env unset
  - Env overrides respected
- A test asserts `_SYSTEM_PROMPT` contains the three category tokens (`ACTION`, `FYI`, `NOISE`) and a Portuguese-language marker (e.g. `português`).

## 9. README updates
Add a "Phase 2 — Classification" section to `README.md` covering:
1. Ensure Ollama is running and the configured `OLLAMA_MODEL` is pulled (link back to the Phase 0 Ollama step)
2. Note the default model `qwen2.5:3b` and that it can be swapped via `OLLAMA_MODEL`
3. How to run `python scripts/classifier_smoketest.py` and what to expect
4. Note that classification is library-level in this phase — the full daily run is wired up in Phase 5

## 10. Commit
- `git add` curated paths only:
  - `src/emailtriage/classifier.py`
  - `scripts/classifier_smoketest.py`
  - `tests/test_classifier.py`
  - `README.md`
  - Updated living constitution docs from the RPi pivot (`specs/mission.md`, `specs/tech-stack.md`, `specs/roadmap.md`, `.env.example`, `scripts/ollama_smoketest.sh`)
  - The new `specs/2026-05-27-phase-2-llm-classification/` directory
- Commit message: `Phase 2: Local LLM classification via Ollama`
