# Phase 7 — Regex reply parser: Requirements

## Context

The reply handler (`replies.py`) currently delegates command parsing to the local Ollama model (`qwen2.5:3b`). The model silently drops IDs or misassigns operations in multi-action, multi-number commands (e.g. "apagar 2,3,4,5,6,8 e 13" returns incorrect or incomplete actions). Root cause: a 3B model lacks the reliable extraction capacity needed for this task.

The fix is to replace the LLM call entirely for the parsing step with a deterministic regex parser. The LLM is only needed for open-ended classification (Phase 2); for reply parsing, the input structure is well-defined and the user is willing to use a predictable vocabulary.

## Scope

### In scope

**Supported operations and their aliases**

| Canonical op | Accepted keywords |
|---|---|
| `trash`  | `apagar`, `deletar`, `delete`, `trash`, `lixo` |
| `star`   | `favoritar`, `estrelar`, `favorito`, `star` |
| `read`   | `ler`, `marcar como lido`, `mark as read`, `read` |

**Number extraction**
- Digits separated by: commas, spaces, `e`, `and`, or any combination thereof.
- Multi-line messages: newlines are treated as separators — each line is parsed the same as any intra-line boundary.
- `tudo` / `todos` / `all` immediately after an op keyword expands to all IDs in the current digest.

**Multi-command in a single message**
- A message may contain multiple op-number groups, in any order, on the same line or on separate lines.
- Example (single line): `"apagar 2,3 e favoritar 5"` → trash [2,3] + star [5]
- Example (multi-line):
  ```
  apagar 2,3
  favoritar 5
  ```
  → same result as above.

**ID validation**
- Any ID not present in the current digest's `valid_ids` set is silently dropped (same as current behaviour).
- Duplicate IDs within a single op are deduplicated.

**Unrecognized input**
- If the message contains no recognized op keyword: send back a help message and return `(msg, False)` — no action taken.
- Help message (exact): `"❓ Não entendi. Use: 'apagar N,M', 'favoritar N e M', 'ler N' — ou combine numa mensagem."`

### Out of scope

- Free-form natural language that doesn't follow the keyword+number pattern (e.g. "esse email de spam pode sair"). These are not supported and return the help message.
- LLM fallback for unrecognized text. No Ollama call in the replies path.
- Any changes to `classifier.py` — Ollama continues to be used for email classification.
- Any UX changes to the digest or Telegram delivery.

## Key decisions

- **No LLM in the replies path.** The 3B model is too unreliable for list extraction. Deterministic parsing is a strict improvement for the supported vocabulary, with zero latency overhead.
- **`parse_command()` signature simplified.** The `cfg: OllamaConfig | None` parameter is removed (it was only needed to pass Ollama config). Return type changes from `ParsedCommand | None` to `ParsedCommand` — the regex parser never fails.
- **`_process_message()` no longer receives `None` from `parse_command`.** The `parse_failed` log event and its corresponding user-facing error are replaced by the help message for unrecognized input.
- **Multi-word keywords normalized before splitting.** "marcar como lido" and "mark as read" are replaced with their canonical op token before single-word regex splitting, to avoid "marcar" being matched alone.

## Environment / config

No new env vars. No new dependencies (`re` is stdlib).  
`httpx` import is removed from `replies.py` (was only used for the Ollama call; classifier still uses it).

## Files added / changed

- `src/emailtriage/replies.py` — replaces `_call_ollama`, `_parse_response`, `_build_user_prompt`, `_SYSTEM_PROMPT`, `_OLLAMA_HTTP_TIMEOUT_SECONDS` with `_parse_regex`; updates `parse_command`; removes Ollama/httpx imports.
- `tests/test_replies.py` — replaces all Ollama mocks with direct `_parse_regex` / `parse_command` calls; adds cases for long lists, multi-line, multi-op, "tudo", unrecognized input.
- `specs/roadmap.md` — Phase 7 entry updated to reflect the regex parser.

## References

- Phase 5.5 (reply handler, LLM parse loop): [../2026-05-29-phase-5-orchestration/](../2026-05-29-phase-5-orchestration/)
- Phase 6.2 (star action): [../2026-06-05-phase-6.2-star-redigest/](../2026-06-05-phase-6.2-star-redigest/)
- Current implementation: `src/emailtriage/replies.py` lines 62–162
