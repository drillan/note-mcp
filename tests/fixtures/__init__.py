"""Recorded note.com responses (tests/fixtures/note_responses/)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

NOTE_RESPONSES = Path(__file__).parent / "note_responses"


def load_note_response(name: str) -> dict[str, Any]:
    """Return the recorded response body in note_responses/<name>."""
    body: dict[str, Any] = json.loads((NOTE_RESPONSES / name).read_text(encoding="utf-8"))
    return body
