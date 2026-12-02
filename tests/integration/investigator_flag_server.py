"""Child process of tests/integration/test_main.py: `python -m note_mcp` with the network blocked.

Usage: python -m tests.integration.investigator_flag_server <file-session|no-file-session> [note_mcp arguments]

Runs the package as `python -m note_mcp` does (runpy imports note_mcp's
__init__ before __main__), so what the package imports first is part of the
check (Issue #416). INVESTIGATOR_MODE is removed, so only the arguments can
enable investigator mode. "file-session" sets USE_FILE_SESSION=1 after
tests.isolation has removed it; NOTE_MCP_DATA_DIR is the temporary directory
tests.isolation sets. This process does not go through the conftest that
isolates tests, so it blocks the network, keyring and browser itself.
"""

from __future__ import annotations

import os
import runpy
import sys

import pytest

# Importing tests.isolation removes USE_FILE_SESSION and points NOTE_MCP_DATA_DIR at a temporary directory
from tests.isolation import block_external_access

FILE_SESSION_MODE = "file-session"
NO_FILE_SESSION_MODE = "no-file-session"


def _run() -> None:
    mode = sys.argv[1]
    if mode not in (FILE_SESSION_MODE, NO_FILE_SESSION_MODE):
        msg = f"Unknown mode: {mode}"
        raise ValueError(msg)
    sys.argv[1:] = sys.argv[2:]

    os.environ.pop("INVESTIGATOR_MODE", None)
    if mode == FILE_SESSION_MODE:
        os.environ["USE_FILE_SESSION"] = "1"

    # Never undone: the block lasts until this process exits
    block_external_access(pytest.MonkeyPatch())

    runpy.run_module("note_mcp", run_name="__main__", alter_sys=True)


if __name__ == "__main__":
    _run()
