"""MCP サーバーの終了でブラウザとキャプチャのセッションを閉じる（Issue #351, #364）."""

from __future__ import annotations

from collections.abc import Generator
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastmcp import Client

from note_mcp.investigator.core import CaptureSessionManager
from note_mcp.server import close_resources_on_exit, mcp


def _browser_manager(close: AsyncMock) -> MagicMock:
    manager = MagicMock()
    manager.close = close
    return manager


@pytest.fixture
def browser_close() -> Generator[AsyncMock]:
    """BrowserManager.close that launches and closes no browser."""
    close = AsyncMock()
    with patch("note_mcp.server.BrowserManager.get_instance", return_value=_browser_manager(close)):
        yield close


@pytest.fixture
def capture_close() -> Generator[AsyncMock]:
    """CaptureSessionManager.close that stops no proxy or browser."""
    with patch.object(CaptureSessionManager, "close", new_callable=AsyncMock) as close:
        yield close


class TestCloseResourcesOnExit:
    @pytest.mark.asyncio
    async def test_server_closes_the_browser_when_its_session_ends(
        self, browser_close: AsyncMock, capture_close: AsyncMock
    ) -> None:
        async with Client(mcp):
            browser_close.assert_not_awaited()

        browser_close.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_server_closes_the_capture_session_when_its_session_ends(
        self, browser_close: AsyncMock, capture_close: AsyncMock
    ) -> None:
        async with Client(mcp):
            capture_close.assert_not_awaited()

        capture_close.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_active_capture_session_is_closed_and_forgotten(self, browser_close: AsyncMock) -> None:
        session = MagicMock()
        session.close = AsyncMock()
        CaptureSessionManager._instance = session
        try:
            async with Client(mcp):
                pass

            session.close.assert_awaited_once()
            assert CaptureSessionManager.get_status() == {"active": False}
        finally:
            CaptureSessionManager._instance = None

    @pytest.mark.asyncio
    async def test_browser_close_failure_on_a_normal_exit_is_raised(
        self, browser_close: AsyncMock, capture_close: AsyncMock
    ) -> None:
        close_error = RuntimeError("browser close failed")
        browser_close.side_effect = close_error

        with pytest.raises(RuntimeError) as exc_info:
            async with close_resources_on_exit(mcp):
                pass

        assert exc_info.value is close_error
        capture_close.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_capture_close_failure_on_a_normal_exit_is_raised(
        self, browser_close: AsyncMock, capture_close: AsyncMock
    ) -> None:
        close_error = RuntimeError("capture close failed")
        capture_close.side_effect = close_error

        with pytest.raises(RuntimeError) as exc_info:
            async with close_resources_on_exit(mcp):
                pass

        assert exc_info.value is close_error
        browser_close.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_first_close_failure_is_raised_and_the_second_noted(
        self, browser_close: AsyncMock, capture_close: AsyncMock
    ) -> None:
        browser_error = RuntimeError("browser close failed")
        browser_close.side_effect = browser_error
        capture_close.side_effect = OSError("capture close failed")

        with pytest.raises(RuntimeError) as exc_info:
            async with close_resources_on_exit(mcp):
                pass

        assert exc_info.value is browser_error
        assert any(
            "Closing the capture session also failed: OSError: capture close failed" in note
            for note in exc_info.value.__notes__
        )

    @pytest.mark.asyncio
    async def test_server_error_is_kept_and_every_close_failure_noted(
        self, browser_close: AsyncMock, capture_close: AsyncMock
    ) -> None:
        server_error = OSError("stdin broken")
        browser_close.side_effect = RuntimeError("browser close failed")
        capture_close.side_effect = RuntimeError("capture close failed")

        with pytest.raises(OSError) as exc_info:
            async with close_resources_on_exit(mcp):
                raise server_error

        assert exc_info.value is server_error
        browser_close.assert_awaited_once()
        capture_close.assert_awaited_once()
        notes = exc_info.value.__notes__
        assert any("Closing the browser also failed: RuntimeError: browser close failed" in n for n in notes)
        assert any("Closing the capture session also failed: RuntimeError: capture close failed" in n for n in notes)
