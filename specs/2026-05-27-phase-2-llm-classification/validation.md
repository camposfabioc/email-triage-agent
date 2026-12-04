# Phase 2 — Local LLM classification: Validation

Phase 2 is mergeable when **every** check below passes.

## Code surface
- [ ] `src/emailtriage/classifier.py` exports `Classification`, `classify`, and (for tests) `OllamaConfig`
- [ ] `Classification` is a frozen dataclass with exactly the fields `category: str` and `summary: str`
- [ ] `Classification.__post_init__` rejects categories outside `("ACTION", "FYI", "NOISE")` and rejects empty `summary`
- [ ] `classify` is annotated `(email: Email, config: OllamaConfig | None = None) -> Classification`
- [ ] `classifier.py` reads no env vars at module scope (all env access flows through `_load_config()`)
- [ ] The Ollama endpoint used is `<OLLAMA_HOST>/api/chat` with `stream: false`, `format: "json"`, and `options.temperature == 0`
- [ ] The HTTP client used is `httpx` with a configured timeout ≥ 60s

## Behavior
- [ ] Valid LLM responses parse into the correct `Classification` (one test per category)
- [ ] Invalid first response + valid second response → returns the second-attempt result (retry-once works)
- [ ] Two invalid responses → returns the fallback `Classification(category="NOISE", summary="[não classificado] <subject>")`
- [ ] Two HTTP errors (e.g. `httpx.ConnectError`) → fallback returned, no exception propagated to caller
- [ ] When `email.subject == ""`, the fallback summary uses `(sem assunto)`
- [ ] When `len(email.body_text) > 2000`, the prompt sent to Ollama truncates `Body:` at 2000 chars and appends `[…truncated]`
- [ ] `_load_config()` returns `OLLAMA_HOST=http://localhost:11434` and `OLLAMA_MODEL=qwen2.5:3b` when the env vars are unset, and respects them when set

## Prompt
- [ ] `_SYSTEM_PROMPT` mentions all three categories (`ACTION`, `FYI`, `NOISE`)
- [ ] `_SYSTEM_PROMPT` contains an explicit Brazilian-Portuguese instruction (e.g. `português`)
- [ ] `_SYSTEM_PROMPT` includes ≥ 2 few-shot examples per category drawn from the [REQ.md](../original-requirements.md) flavor
- [ ] `_SYSTEM_PROMPT` includes an explicit JSON-only schema instruction (`{"category": "...", "summary": "..."}`)

## Unit tests
- [ ] `.venv/bin/pytest -q` exits 0
- [ ] `tests/test_classifier.py` covers all the cases listed in `plan.md` §8
- [ ] No test performs a live HTTP call to Ollama (verify via `grep -R "httpx" tests/test_classifier.py` returning only mocked references, and the test suite passes without Ollama running)

## Manual smoke-test
- [ ] With Ollama running and `qwen2.5:3b` pulled, `python scripts/classifier_smoketest.py` exits 0
- [ ] Output prints one block per synthetic email showing the resulting `category` and `summary`
- [ ] The summary text is in Brazilian Portuguese for each of the three synthetic emails
- [ ] Spot-check: at least 2 of the 3 obvious synthetic emails are categorized correctly (accuracy tuning is Phase 7; this is just a sanity floor)

## Documentation
- [ ] `README.md` has a "Phase 2 — Classification" section covering the Ollama-running prerequisite, the default model, how to run `classifier_smoketest.py`, and a note that orchestration lands in Phase 5
- [ ] A reader who completed Phase 1 from the README alone can complete Phase 2 from the README alone

## Constitution alignment (cross-phase, RPi pivot)
These checks confirm the living docs were updated alongside Phase 2:
- [ ] `specs/mission.md` names the Raspberry Pi 5 / 8 GB always-on deployment target
- [ ] `specs/tech-stack.md` default model is `qwen2.5:3b` and has a "Deployment target" section describing the RPi 5 + NVMe setup
- [ ] `specs/roadmap.md` Phase 0 references `qwen2.5:3b` and Phase 6 describes deploying to the Pi
- [ ] `.env.example` and `scripts/ollama_smoketest.sh` default to `qwen2.5:3b`

## Sign-off
When all boxes are checked, Phase 2 is done. Move to Phase 3 (Digest formatting).
