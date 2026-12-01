"""MCP サーバーの終了でブラウザを閉じる（Issue #351）."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastmcp import Client

from note_mcp.server import close_browser_on_exit, mcp


def _browser_manager(close: AsyncMock) -> MagicMock:
    manager = MagicMock()
    manager.close = close
    return manager


class TestCloseBrowserOnExit:
    @pytest.mark.asyncio
    async def test_server_closes_the_browser_when_its_session_ends(self) -> None:
        close = AsyncMock()
        with patch("note_mcp.server.BrowserManager.get_instance", return_value=_browser_manager(close)):
            async with Client(mcp):
                close.assert_not_awaited()

        close.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_close_failure_on_a_normal_exit_is_raised(self) -> None:
        close_error = RuntimeError("browser close failed")
        close = AsyncMock(side_effect=close_error)

        with (
            patch("note_mcp.server.BrowserManager.get_instance", return_value=_browser_manager(close)),
            pytest.raises(RuntimeError) as exc_info,
        ):
            async with close_browser_on_exit(mcp):
                pass

        assert exc_info.value is close_error

    @pytest.mark.asyncio
    async def test_server_error_is_kept_and_the_close_failure_noted(self) -> None:
        server_error = OSError("stdin broken")
        close = AsyncMock(side_effect=RuntimeError("browser close failed"))

        with (
            patch("note_mcp.server.BrowserManager.get_instance", return_value=_browser_manager(close)),
            pytest.raises(OSError) as exc_info,
        ):
            async with close_browser_on_exit(mcp):
                raise server_error

        assert exc_info.value is server_error
        close.assert_awaited_once()
        assert any("RuntimeError: browser close failed" in note for note in exc_info.value.__notes__)
