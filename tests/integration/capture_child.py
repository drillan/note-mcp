"""Child process of tests/integration/test_capture_signals.py: the CLI's capture without a browser or mitmdump.

Usage: python -m tests.integration.capture_child <port> <pid file> <output> <ready file>

Playwright is replaced by doubles whose page never closes, and mitmdump by
tests/integration/fake_mitmdump.py. The ready file is created when the capture
waits for the browser to be closed.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

# Importing tests.isolation also points NOTE_MCP_DATA_DIR at a temporary directory
from tests.integration.proxy_child import use_fake_mitmdump
from tests.isolation import block_external_access


def _run() -> None:
    port, pid_file, output, ready_file = sys.argv[1], Path(sys.argv[2]), sys.argv[3], Path(sys.argv[4])
    # Never undone: the replacements last until this process exits
    monkeypatch = pytest.MonkeyPatch()
    block_external_access(monkeypatch)
    use_fake_mitmdump(monkeypatch, int(port), pid_file)

    async def wait_for_event(*_: object, **__: object) -> None:
        ready_file.touch()
        await asyncio.Event().wait()

    page = MagicMock(goto=AsyncMock(), wait_for_event=wait_for_event)
    page.is_closed.return_value = False
    context = MagicMock(new_page=AsyncMock(return_value=page), pages=[page])
    browser = MagicMock(new_context=AsyncMock(return_value=context), close=AsyncMock())
    playwright = MagicMock(stop=AsyncMock())
    playwright.chromium.launch = AsyncMock(return_value=browser)
    async_playwright = MagicMock()
    async_playwright.return_value.start = AsyncMock(return_value=playwright)
    monkeypatch.setattr("playwright.async_api.async_playwright", async_playwright)

    from note_mcp.investigator.cli import app

    app(["capture", "--no-session", "--port", port, "--output", output])


if __name__ == "__main__":
    _run()
