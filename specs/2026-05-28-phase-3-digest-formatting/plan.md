# Phase 3 — Digest formatting: Plan

Numbered task groups, executed in order. Each group ends in a verifiable state.

## 1. Roadmap update
- Update [../roadmap.md](../roadmap.md) Phase 3 bullets to reflect the agreed structure: account → category nesting, three-line per-email block, `list[str]` return, and split-at-boundary rules.

## 2. `ClassifiedEmail` aggregate
- In `src/emailtriage/formatter.py` (new module), define:
  ```python
  @dataclass(frozen=True)
  class ClassifiedEmail:
      account: str
      email: Email
      classification: Classification
  ```
- Import `Email` from `emailtriage.gmail_client` and `Classification` from `emailtriage.classifier`.
- No factory helpers — callers (Phase 5) build instances directly.

## 3. Core formatter logic
In the same `src/emailtriage/formatter.py`:

- Constant: `TELEGRAM_MAX_CHARS = 4096`.
- Constant: `CATEGORY_ORDER = ("ACTION", "FYI", "NOISE")`.
- Private helper `_render_email_block(item: ClassifiedEmail) -> str` returning the three-line block (`from_` / `subject or "(sem assunto)"` / `[CATEGORY] summary`).
- Private helper `_group(items) -> dict[str, dict[str, list[ClassifiedEmail]]]` building `{account: {category: [items...]}}` preserving input order for accounts and items within a category. Category dict iterates in `CATEGORY_ORDER`, skipping empty categories.
- Private helper `_render_header(today: date, total: int) -> str` → `EmailTriage — DD/MM/YYYY — N e-mails`.
- Private helper `_render_footer(counts: dict[str, int]) -> str` → `ACTION: x | FYI: y | NOISE: z` (always all three, zeros included).
- Private helper `_count_by_category(items) -> dict[str, int]`.
- Public function:
  ```python
  def build_digest(
      items: list[ClassifiedEmail],
      *,
      today: date | None = None,
  ) -> list[str]:
  ```
  Behavior:
  1. Resolve `today = today or date.today()`.
  2. Build header, footer, grouped structure.
  3. Render the full digest as one candidate string (header + per-account blocks + footer separated by blank lines).
  4. If `len(candidate) <= TELEGRAM_MAX_CHARS`, return `[candidate]`.
  5. Otherwise, run the splitter (next task).
  6. Empty `items`: return `[header + "\n\n" + footer]`.

## 4. Chunk splitter
Separate private function `_split_into_chunks(header, footer, grouped) -> list[str]` implementing the priority cascade from requirements:

- Build a list of "units" at decreasing granularity. Start with account-level units. If any single account unit would exceed the budget (accounting for header/footer where applicable), recursively break it into category units; if a category unit still exceeds, break into email units; if a single email unit exceeds, truncate via `_truncate_email_block`.
- Greedy packing: accumulate units into the current chunk while `len(chunk) + len(unit) + sep <= 4096`. Header lives in chunk 1; footer is appended to the last chunk after packing.
- When a chunk continues an account that started in the previous chunk, re-emit `=== account: <name> ===` (and the appropriate `[CATEGORY]` subheader) at the top of the continuation chunk so each chunk stands alone.
- `_truncate_email_block` shortens subject then summary, leaves sender intact, appends `[truncado]` on each truncated line.

## 5. Unit tests
New file `tests/test_formatter.py`. Use small fixture `Email` and `Classification` factories (helper at top of the test module). No live I/O.

Cases to cover:
- **Empty input** → returns `["EmailTriage — DD/MM/YYYY — 0 e-mails\n\nACTION: 0 | FYI: 0 | NOISE: 0"]`.
- **Single email** → single chunk, header + one account block + footer, counts correct.
- **Multi-account, multi-category** → accounts appear in input order; within each account, categories are in `ACTION → FYI → NOISE` order; empty categories are omitted; empty accounts are omitted.
- **Subject fallback** → email with `subject == ""` renders the subject line as `(sem assunto)`.
- **Counts** → header `N e-mails` matches `len(items)`; footer matches per-category counts including zeros.
- **`today` injection** → passing `today=date(2026, 5, 28)` puts `28/05/2026` in the header.
- **Chunking at account boundary** — synthesize items so total > 4096 but each account < 4096; expect ≥ 2 chunks, each ≤ 4096, no account split across chunks, header on first, footer on last.
- **Chunking at category boundary** — synthesize an account whose content exceeds 4096 but each category subsection fits; expect that account split between categories with the continuation chunk re-emitting `=== account: <name> ===`.
- **Chunking at email boundary** — synthesize a single category whose content exceeds 4096 but each email block fits; expect split between emails with continuation chunk re-emitting both account and category subheaders.
- **Pathologically long single email** — one item whose rendered block > 4096; expect `_truncate_email_block` to be invoked and the chunk to be ≤ 4096 with `[truncado]` markers; sender preserved.
- **No chunk exceeds 4096** — assert as a property check on every test case that produces multiple chunks.

## 6. README update
Add a brief "Phase 3 — Digest formatting" section to `README.md` documenting:
- The function signature and return type.
- The grouping and ordering rules.
- That the formatter is pure (no Telegram, no env).
- A short example of the output shape (the sketch from `requirements.md`, trimmed).

## 7. Manual verification
- `python -m pytest tests/test_formatter.py -v` passes.
- Run the existing Phase 2.5 dryrun, then in a Python REPL (or a tiny ad-hoc script — not committed) feed its results through `build_digest` and eyeball the chunks. Confirms the formatter behaves on real data without committing a smoketest script (that integration belongs in Phase 5).

## 8. Commit
- `git add` curated paths:
  - `src/emailtriage/formatter.py`
  - `tests/test_formatter.py`
  - `README.md`
  - `specs/roadmap.md`
  - `specs/2026-05-28-phase-3-digest-formatting/`
- Commit message: `Phase 3: Digest formatting with account/category grouping and Telegram chunking`
