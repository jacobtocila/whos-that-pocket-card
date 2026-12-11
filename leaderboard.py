"""Top scores saved on the computer running the app (leaderboard.json).

Boards are keyed like "Endless · Easy" or "Daily · 2026-12-10". Scores are worked out by the
game on the server, so players can't submit made-up numbers, only a name.
"""

import json
from datetime import date
from pathlib import Path

LEADERBOARD_FILE = Path("leaderboard.json")
TOP = 10            # entries kept per board
NAME_LENGTH = 16


def load() -> dict[str, list[dict]]:
    if not LEADERBOARD_FILE.exists():
        return {}
    try:
        return json.loads(LEADERBOARD_FILE.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}


def board_name(mode: str, difficulty: str, day: date | None = None) -> str:
    if mode == "Daily":
        return f"Daily · {(day or date.today()).isoformat()}"
    return f"Endless · {difficulty}"


def clean_name(name: str) -> str:
    """Trim spaces and length; keep it plain text."""
    name = " ".join(name.split())[:NAME_LENGTH]
    return "".join(ch for ch in name if ch.isprintable()) or "Anonymous"


def add(board: str, name: str, score: int, detail: str) -> int:
    """Add an entry, keep the top scores, and return its place (1-based, 0 = didn't make it)."""
    boards = load()
    entry = {"name": clean_name(name), "score": score, "detail": detail,
             "date": date.today().isoformat()}
    entries = boards.setdefault(board, [])
    entries.append(entry)
    entries.sort(key=lambda e: e["score"], reverse=True)
    boards[board] = entries[:TOP]
    LEADERBOARD_FILE.write_text(json.dumps(boards, indent=2, ensure_ascii=False), encoding="utf-8")
    return boards[board].index(entry) + 1 if entry in boards[board] else 0


def top(board: str) -> list[dict]:
    return load().get(board, [])
