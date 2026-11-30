"""Isolation for unit tests: no real network, keyring or session file.

Unit tests that forget to patch a dependency must fail, not reach note.com
with the developer's real session. On 2026-11-30 a test that missed a patch
created drafts on the production account and overwrote the stored username.
"""

from __future__ import annotations

import os
import tempfile
from collections.abc import Generator
from typing import NoReturn

import httpx
import keyring
import pytest

# Module-level SessionManager instances are created at import time, so the
# environment must be isolated before any test module imports note_mcp.
os.environ.pop("USE_FILE_SESSION", None)
os.environ["NOTE_MCP_DATA_DIR"] = tempfile.mkdtemp(prefix="note-mcp-unit-")


def _blocked(*_args: object, **_kwargs: object) -> NoReturn:
    raise RuntimeError("Unit tests must not use the real network or keyring. Patch the dependency.")


async def _blocked_async(*_args: object, **_kwargs: object) -> NoReturn:
    _blocked()


@pytest.fixture(autouse=True)
def _isolate_external_access(monkeypatch: pytest.MonkeyPatch) -> Generator[None]:
    monkeypatch.setattr(httpx.AsyncClient, "send", _blocked_async)
    monkeypatch.setattr(httpx.Client, "send", _blocked)
    monkeypatch.setattr(keyring, "get_password", _blocked)
    monkeypatch.setattr(keyring, "set_password", _blocked)
    monkeypatch.setattr(keyring, "delete_password", _blocked)
    yield
