"""Isolation for every test outside e2e: no real network, keyring or session file.

Tests that forget to patch a dependency must fail, not reach note.com with
the developer's real session. On 2026-11-30 a unit test that missed a patch
created drafts on the production account and overwrote the stored username,
and integration login tests sent requests to note.com with fake cookies.

Imported by the conftest.py of tests/unit, integration, golden, contract and
performance. tests/unit/test_isolation.py fails when a test file outside
tests/e2e sits where no conftest imports it. The e2e tests need the real
network and do not import it, and tests/conftest.py must not import it either:
importing this module rewrites NOTE_MCP_DATA_DIR for the whole pytest run.
"""

from __future__ import annotations

import os
import tempfile
from collections.abc import Generator
from typing import NoReturn

import httpx2
import keyring
import pytest

# Module-level SessionManager instances are created at import time, so the
# environment must be isolated before any test module imports note_mcp.
os.environ.pop("USE_FILE_SESSION", None)
os.environ["NOTE_MCP_DATA_DIR"] = tempfile.mkdtemp(prefix="note-mcp-test-")


def _blocked(*_args: object, **_kwargs: object) -> NoReturn:
    raise RuntimeError("Tests outside e2e must not use the real network or keyring. Patch the dependency.")


async def _blocked_async(*_args: object, **_kwargs: object) -> NoReturn:
    _blocked()


def block_external_access(monkeypatch: pytest.MonkeyPatch) -> None:
    """Block the HTTP client and keyring that src uses.

    Also called by tests/integration/sigterm_server.py, a child process that no
    conftest isolates.
    """
    monkeypatch.setattr(httpx2.AsyncClient, "send", _blocked_async)
    monkeypatch.setattr(httpx2.Client, "send", _blocked)
    monkeypatch.setattr(keyring, "get_password", _blocked)
    monkeypatch.setattr(keyring, "set_password", _blocked)
    monkeypatch.setattr(keyring, "delete_password", _blocked)


@pytest.fixture(autouse=True)
def _isolate_external_access(monkeypatch: pytest.MonkeyPatch) -> Generator[None]:
    block_external_access(monkeypatch)
    yield
