"""Count the questions asked in the app today, so the AI cannot cost much."""

import json
import os
import threading
from datetime import date

from energy.ai_service import SetupError
from energy.documents import DATA_DIR

COUNT_FILE = DATA_DIR / "questions_today.json"
DEFAULT_LIMIT = 50
# Two browser tabs can ask at the same moment, so they count one after the other.
LOCK = threading.Lock()


def get_limit() -> int:
    """Read DAILY_QUESTIONS from the .env file."""
    text = os.environ.get("DAILY_QUESTIONS", "").strip()
    if not text:
        return DEFAULT_LIMIT
    if not text.isdecimal():
        raise SetupError("Write a whole number after DAILY_QUESTIONS= in the .env file, such as 50.")
    return int(text)


def count_today() -> int:
    """How many questions were asked today. A new day starts at 0."""
    try:
        saved = json.loads(COUNT_FILE.read_text())
        return int(saved["asked"]) if saved["day"] == date.today().isoformat() else 0
    except (FileNotFoundError, ValueError, KeyError, TypeError):
        return 0


def questions_left() -> int:
    return max(0, get_limit() - count_today())


def use_question() -> bool:
    """Count one question. Return False if there are none left today."""
    with LOCK:
        if questions_left() == 0:
            return False
        COUNT_FILE.parent.mkdir(parents=True, exist_ok=True)
        saved = {"day": date.today().isoformat(), "asked": count_today() + 1}
        COUNT_FILE.write_text(json.dumps(saved))
        return True
