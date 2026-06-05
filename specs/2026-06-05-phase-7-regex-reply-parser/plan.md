# Phase 7 — Regex reply parser: Plan

Numbered task groups, executed in order. Each group ends in a verifiable state.

## 1. Roadmap update [repo]

Update Phase 7 entry in `specs/roadmap.md`:

```
## Phase 7 — Deterministic regex reply parser
- Replace the qwen2.5:3b Ollama call in `replies.py` with a deterministic regex parser
- Supported ops: `trash` (apagar/deletar/delete/lixo), `star` (favoritar/estrelar), `read` (ler/marcar como lido)
- Numbers extracted reliably from comma/space/`e` separated lists; multi-line messages supported
- `apagar tudo` expands to all current digest IDs
- Unrecognized input returns a help message with expected format
- Zero LLM dependency in the reply path; Ollama still used only for classification
```

## 2. Core parser function [repo]

File: `src/emailtriage/replies.py`

### 2.1 Remove Ollama plumbing

Delete the following:
- `import httpx` (only used for Ollama in this file)
- `from emailtriage.classifier import OllamaConfig, _load_config as _load_ollama_config`
- `_OLLAMA_HTTP_TIMEOUT_SECONDS` constant
- `_SYSTEM_PROMPT` constant
- `_build_user_prompt()` function
- `_call_ollama()` function
- `_parse_response()` function

### 2.2 Add `_parse_regex()`

New pure function, no I/O:

```python
import re

_MULTIWORD_KW: list[tuple[re.Pattern, str]] = [
    (re.compile(r"marcar\s+como\s+lido", re.IGNORECASE), "ler"),
    (re.compile(r"mark\s+as\s+read", re.IGNORECASE), "ler"),
]

_KW_TO_OP: dict[str, str] = {
    "apagar": "trash", "deletar": "trash", "delete": "trash",
    "trash": "trash", "lixo": "trash",
    "favoritar": "star", "estrelar": "star", "favorito": "star", "star": "star",
    "ler": "read",
}

_KW_SPLIT_RE = re.compile(
    r"\b(" + "|".join(re.escape(k) for k in sorted(_KW_TO_OP, key=len, reverse=True)) + r")\b",
    re.IGNORECASE,
)

def _parse_regex(text: str, valid_ids: set[int]) -> ParsedCommand:
    # 1. Normalize multi-word keywords first
    normalized = text
    for pattern, replacement in _MULTIWORD_KW:
        normalized = pattern.sub(replacement, normalized)

    # 2. Split by op keywords — produces [pre, kw1, segment1, kw2, segment2, ...]
    tokens = _KW_SPLIT_RE.split(normalized)

    actions: list[Action] = []
    # tokens[0] is pre-first-keyword text (ignored); pairs start at index 1
    for i in range(1, len(tokens) - 1, 2):
        kw = tokens[i].lower()
        segment = tokens[i + 1]
        op = _KW_TO_OP.get(kw)
        if op is None:
            continue

        # "tudo/todos/all" → expand to all valid IDs
        if re.search(r"\b(tudo|todos|all)\b", segment, re.IGNORECASE):
            ids = sorted(valid_ids)
        else:
            seen: set[int] = set()
            ids = []
            for raw in re.findall(r"\d+", segment):
                n = int(raw)
                if n in valid_ids and n not in seen:
                    seen.add(n)
                    ids.append(n)

        if ids:
            actions.append(Action(op=op, ids=ids))

    return ParsedCommand(actions=actions, unrecognized=[])
```

### 2.3 Update `parse_command()`

Replace current implementation (which calls Ollama) with:

```python
def parse_command(reply_text: str, items: list[DigestItemRef]) -> ParsedCommand:
    """Parse a user reply into an action plan using deterministic regex."""
    valid_ids = {it.n for it in items}
    return _parse_regex(reply_text, valid_ids)
```

- Remove `cfg: OllamaConfig | None = None` parameter.
- Return type changes from `ParsedCommand | None` to `ParsedCommand` (parser never fails).

### 2.4 Update `_process_message()`

- Remove the `if parsed is None` branch (parser never returns None).
- Update the "no actions" help message text to:  
  `"❓ Não entendi. Use: 'apagar N,M', 'favoritar N e M', 'ler N' — ou combine numa mensagem."`

## 3. Test updates [repo]

File: `tests/test_replies.py`

Remove all Ollama mocks (`httpx` patches, `_call_ollama` stubs). Replace with direct calls to `_parse_regex` and `parse_command`.

### New / updated test cases

| Test | Input | Expected |
|---|---|---|
| `test_parse_regex_long_list` | `"apagar 2,3,4,5,6,8 e 13"` | `trash [2,3,4,5,6,8,13]` |
| `test_parse_regex_multi_op_single_line` | `"favoritar 1 e 3, apagar 4"` | `star [1,3]` + `trash [4]` |
| `test_parse_regex_multiline` | `"apagar 2,3\nfavoritar 5"` | `trash [2,3]` + `star [5]` |
| `test_parse_regex_tudo` | `"apagar tudo"` | `trash [all valid_ids]` |
| `test_parse_regex_read` | `"marcar como lido 1 e 2"` | `read [1,2]` |
| `test_parse_regex_invalid_ids_filtered` | `"apagar 1,99"` (valid: 1..5) | `trash [1]` |
| `test_parse_regex_unrecognized` | `"esse email é spam"` | `ParsedCommand(actions=[], unrecognized=[])` |
| `test_parse_regex_duplicate_ids` | `"apagar 2 e 2 e 3"` | `trash [2,3]` (dedup) |
| `test_parse_command_returns_parsed_command` | any valid text | always `ParsedCommand`, never `None` |

Keep existing tests that cover `_process_message` dispatch and `_summarize` — only the parse setup changes (no mock needed).

## 4. Run test suite [repo/dev]

```bash
python -m pytest -q
```

All tests green, no regressions in existing formatter, state, or reply tests.

## 5. Commit [repo]

Staged paths:
- `src/emailtriage/replies.py`
- `tests/test_replies.py`
- `specs/roadmap.md`
- `specs/2026-06-05-phase-7-regex-reply-parser/`

Commit message: `Phase 7: deterministic regex reply parser — replace qwen2.5:3b LLM in reply path`
