"""Send a single test message to the configured Telegram chat."""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from dotenv import load_dotenv

from emailtriage.telegram_client import TelegramSendError, send


def main() -> int:
    load_dotenv()

    stamp = datetime.now().isoformat(timespec="seconds")
    text = f"EmailTriage smoke test — {stamp}"

    try:
        send(text)
    except ValueError as exc:
        print(f"Config error: {exc}", file=sys.stderr)
        print(
            "Hint: set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID in .env "
            "(see README Phase 0 §6).",
            file=sys.stderr,
        )
        return 2
    except TelegramSendError as exc:
        print(f"Send failed: {exc}", file=sys.stderr)
        return 1

    print("OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
