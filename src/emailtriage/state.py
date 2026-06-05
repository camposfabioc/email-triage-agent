"""Persistence for the digest → reply round-trip.

After a successful digest send, ``main`` writes ``state/last_digest.json``
mapping each displayed ``#N`` to the underlying ``(kind, account,
message_id|uid)`` so the reply handler can act on the same emails the user
saw in Telegram. The state directory also holds the Telegram getUpdates
offset.

Layout under ``STATE_DIR`` (default ``./state``):

    last_digest.json   — overwritten each digest run (only when items > 0)
    telegram_offset    — single int, the next-unprocessed update_id
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from emailtriage.formatter import ClassifiedEmail, ordered_items

_DEFAULT_STATE_DIR = "./state"
_STATE_VERSION = 1
_DIGEST_FILE = "last_digest.json"
_OFFSET_FILE = "telegram_offset"


@dataclass(frozen=True)
class DigestItemRef:
    """Reference back to a single email shown in the last digest."""

    n: int
    account: str
    kind: str           # "gmail" or "imap"
    message_id: str | None  # Gmail API id (when kind == "gmail")
    uid: str | None         # IMAP UID (when kind == "imap")
    sender: str
    subject: str
    # Added in Phase 6.2 for re-digest. Default "" keeps old state files loadable.
    category: str = ""
    summary: str = ""


@dataclass(frozen=True)
class DigestState:
    run_id: str
    sent_at: datetime
    items: list[DigestItemRef]


def state_dir() -> Path:
    return Path(os.environ.get("STATE_DIR", _DEFAULT_STATE_DIR))


def _digest_path() -> Path:
    return state_dir() / _DIGEST_FILE


def _offset_path() -> Path:
    return state_dir() / _OFFSET_FILE


def _item_ref(n: int, item: ClassifiedEmail) -> DigestItemRef:
    email = item.email
    if email.gmail_id is not None:
        kind = "gmail"
    elif email.uid is not None:
        kind = "imap"
    else:
        # Shouldn't happen — both fetchers set one of the two — but stay
        # defensive: classify it as unknown so the reply handler can skip
        # gracefully instead of mis-routing.
        kind = "unknown"
    return DigestItemRef(
        n=n,
        account=item.account,
        kind=kind,
        message_id=email.gmail_id,
        uid=email.uid,
        sender=email.from_,
        subject=email.subject or "",
        category=item.classification.category,
        summary=item.classification.summary,
    )


def write_digest_state(
    items: list[ClassifiedEmail],
    *,
    run_id: str,
    sent_at: datetime | None = None,
) -> Path | None:
    """Persist the digest→action map. Returns the written path, or ``None``
    on empty-day heartbeat (nothing actionable to write).
    """
    if not items:
        return None
    ordered = ordered_items(items)
    refs = [_item_ref(n, it) for n, it in enumerate(ordered, start=1)]
    payload = {
        "version": _STATE_VERSION,
        "run_id": run_id,
        "sent_at": (sent_at or datetime.now(tz=timezone.utc)).isoformat(),
        "items": [ref.__dict__ for ref in refs],
    }
    path = _digest_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2))
    tmp.replace(path)
    return path


def load_digest_state() -> DigestState | None:
    path = _digest_path()
    if not path.exists():
        return None
    data = json.loads(path.read_text())
    sent_at = datetime.fromisoformat(data["sent_at"])
    refs = [DigestItemRef(**it) for it in data.get("items", [])]
    return DigestState(run_id=data["run_id"], sent_at=sent_at, items=refs)


def read_offset() -> int:
    path = _offset_path()
    if not path.exists():
        return 0
    raw = path.read_text().strip()
    return int(raw) if raw else 0


def write_offset(offset: int) -> None:
    path = _offset_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(str(offset))
    tmp.replace(path)
