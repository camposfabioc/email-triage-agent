# Phase 7 — Regex reply parser: Validation

## Automated

```bash
python -m pytest -q
```

All tests green, including new Phase 7 cases and the full pre-existing suite. No regressions.

### New test cases (all in `tests/test_replies.py`)

| Test | Asserts |
|---|---|
| `test_parse_regex_long_list` | 7 IDs from a comma+`e` list all appear in output |
| `test_parse_regex_multi_op_single_line` | Two ops from a single line parsed independently |
| `test_parse_regex_multiline` | Two ops on separate lines produce the same result as single-line |
| `test_parse_regex_tudo` | `apagar tudo` expands to all digest IDs |
| `test_parse_regex_read` | `marcar como lido` recognized as `read` |
| `test_parse_regex_invalid_ids_filtered` | Out-of-range IDs silently dropped |
| `test_parse_regex_unrecognized` | No keywords → `ParsedCommand(actions=[], unrecognized=[])` |
| `test_parse_regex_duplicate_ids` | Duplicate IDs in a list deduplicated to single entry |
| `test_parse_command_returns_parsed_command` | `parse_command()` always returns `ParsedCommand`, never `None` |

## Manual smoke test

Run directly on the Pi (or local dev):

```bash
python -c "
from emailtriage.replies import _parse_regex
ids = set(range(1, 15))

# Case 1: long list with 'e'
r = _parse_regex('apagar 2,3,4,5,6,8 e 13', ids)
assert r.actions[0].op == 'trash'
assert set(r.actions[0].ids) == {2,3,4,5,6,8,13}, r

# Case 2: two ops, one line
r = _parse_regex('favoritar 1 e 3, apagar 4', ids)
ops = {a.op: a.ids for a in r.actions}
assert ops['star'] == [1,3], ops
assert ops['trash'] == [4], ops

# Case 3: multi-line
r = _parse_regex('apagar 2,3\nfavoritar 5', ids)
ops = {a.op: a.ids for a in r.actions}
assert ops['trash'] == [2,3], ops
assert ops['star'] == [5], ops

print('all assertions passed')
"
```

## Done when

- `python -m pytest -q` exits 0 with all new and existing tests passing.
- The smoke test above prints `all assertions passed`.
- No import of `OllamaConfig` or `httpx` remains in `replies.py`.
- Sending a Telegram reply "apagar 1,2,3" from a real device executes trash on IDs 1, 2 and 3 — none skipped, none wrong.
- Commit landed with message `Phase 7: deterministic regex reply parser — replace qwen2.5:3b LLM in reply path`.
- `specs/roadmap.md` Phase 7 entry reflects the regex parser.
