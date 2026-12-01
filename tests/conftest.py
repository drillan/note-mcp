"""Pytest configuration and shared fixtures for note-mcp tests.

This module provides common fixtures used across unit, integration, and contract tests.
"""

from __future__ import annotations

import json
import time
from collections.abc import Generator
from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from note_mcp.models import Session
from tests.api_patch import patch_api_client

if TYPE_CHECKING:
    pass


# ============================================================================
# e2e opt-in (Issue #304)
# ============================================================================

E2E_DIR = Path(__file__).parent / "e2e"
RUN_E2E_OPTION = "--run-e2e"


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        RUN_E2E_OPTION,
        action="store_true",
        help="Run tests/e2e against note.com. Use scripts/run_e2e_dev.sh, which passes it.",
    )


def _is_e2e(item: pytest.Item) -> bool:
    return E2E_DIR in item.path.parents


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    # Deselecting rather than --ignore or pytest_ignore_collect: both let a path
    # given on the command line through, so `pytest tests/e2e/test_x.py` would run
    e2e_items = [item for item in items if _is_e2e(item)]
    if not config.getoption(RUN_E2E_OPTION):
        if e2e_items:
            config.hook.pytest_deselected(items=e2e_items)
            items[:] = [item for item in items if not _is_e2e(item)]
        return
    if len(e2e_items) != len(items):
        raise pytest.UsageError(
            f"{RUN_E2E_OPTION} を付けるときは tests/e2e だけを走らせてください。"
            "ほかのテストの conftest が import する tests/isolation.py が、"
            "開発用アカウントの USE_FILE_SESSION と NOTE_MCP_DATA_DIR を書き換えます"
        )


# ============================================================================
# Session Fixtures
# ============================================================================


@pytest.fixture
def mock_session() -> Session:
    """Create a mock session for testing.

    Returns:
        A valid Session object with test credentials.
    """
    return Session(
        cookies={"note_gql_auth_token": "token123", "_note_session_v5": "session456"},
        user_id="user123",
        username="testuser",
        expires_at=int(time.time()) + 3600,
        created_at=int(time.time()),
    )


@pytest.fixture
def expired_session() -> Session:
    """Create an expired session for testing.

    Returns:
        A Session object that has already expired.
    """
    return Session(
        cookies={"note_gql_auth_token": "token123", "_note_session_v5": "session456"},
        user_id="user123",
        username="testuser",
        expires_at=int(time.time()) - 3600,  # Expired 1 hour ago
        created_at=int(time.time()) - 7200,
    )


# ============================================================================
# Keyring Fixtures
# ============================================================================


@pytest.fixture
def mock_keyring() -> Generator[MagicMock]:
    """Create a mock keyring for testing session storage.

    Yields:
        A mocked keyring module.
    """
    with patch("note_mcp.auth.session.keyring") as mock:
        mock.get_password.return_value = None
        yield mock


@pytest.fixture
def mock_keyring_with_session(mock_keyring: MagicMock, mock_session: Session) -> MagicMock:
    """Create a mock keyring with a stored session.

    Args:
        mock_keyring: The base mock keyring fixture.
        mock_session: The mock session to store.

    Returns:
        A mocked keyring that returns the mock session.
    """
    mock_keyring.get_password.return_value = json.dumps(mock_session.model_dump())
    return mock_keyring


# ============================================================================
# API Client Fixtures
# ============================================================================


@pytest.fixture
def mock_api_client() -> Generator[AsyncMock]:
    """Create a mock NoteAPIClient for testing API operations.

    Yields:
        A mocked NoteAPIClient that can be configured for specific tests.
    """
    with patch_api_client() as mock_client_class:
        mock_client = AsyncMock()
        mock_client_class.return_value = mock_client
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        yield mock_client


# ============================================================================
# Browser Fixtures
# ============================================================================


@pytest.fixture
def mock_browser_manager() -> Generator[tuple[MagicMock, AsyncMock]]:
    """Create a mock BrowserManager for testing browser operations.

    Yields:
        A tuple of (mock_manager, mock_page) for configuring browser behavior.
    """
    with patch("note_mcp.browser.preview.BrowserManager") as mock_manager_class:
        mock_manager = MagicMock()
        mock_manager_class.get_instance.return_value = mock_manager

        mock_page = AsyncMock()
        mock_page.goto = AsyncMock()
        mock_manager.get_page = AsyncMock(return_value=mock_page)

        yield mock_manager, mock_page
