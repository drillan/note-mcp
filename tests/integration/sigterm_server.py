"""Child process of tests/integration/test_main.py: note_mcp's main() with marker close steps.

Usage: python -m tests.integration.sigterm_server <marker> <close|hang> [note_mcp arguments]

The close steps the server runs when it stops are replaced by steps that append
"closing" and then "closed" to the marker file ("hang" stops after "closing"),
so no browser or mitmdump is started. This process does not go through the
conftest that isolates tests, so it blocks the network and keyring itself.
"""

from __future__ import annotations

import sys
from pathlib import Path

import anyio
import pytest

# Importing tests.isolation also points NOTE_MCP_DATA_DIR at a temporary directory
from tests.isolation import block_external_access

CLOSING_LINE = "closing"
CLOSED_LINE = "closed"
HANG_MODE = "hang"


def _append(marker: Path, line: str) -> None:
    with marker.open("a", encoding="utf-8") as file:
        file.write(line + "\n")


def _run() -> None:
    marker = Path(sys.argv[1])
    hang = sys.argv[2] == HANG_MODE
    sys.argv[1:] = sys.argv[3:]

    # Never undone: the block lasts until this process exits
    block_external_access(pytest.MonkeyPatch())

    import note_mcp.server as server

    async def mark_closed() -> None:
        _append(marker, CLOSING_LINE)
        if hang:
            await anyio.sleep_forever()
        _append(marker, CLOSED_LINE)

    server.exit_close_steps = lambda: [("Marking the close", mark_closed)]

    from note_mcp.__main__ import main

    main()


if __name__ == "__main__":
    _run()
