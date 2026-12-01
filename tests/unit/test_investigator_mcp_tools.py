"""Tests for investigator MCP tools."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Generator
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from note_mcp.investigator.core import CaptureSessionManager
from note_mcp.investigator.mcp_tools import register_investigator_tools


class TestRegisterInvestigatorTools:
    """Tests for register_investigator_tools function."""

    def test_registers_tools_with_mcp(self) -> None:
        """Test that tools are registered with the MCP instance."""
        mock_mcp = MagicMock()

        # Create a list to track registered tools
        registered_tools: list[str] = []

        def tool_decorator() -> Callable[[Any], Any]:
            """Mock decorator that tracks function names."""

            def wrapper(func: Any) -> Any:
                registered_tools.append(func.__name__)
                return func

            return wrapper

        mock_mcp.tool = tool_decorator

        register_investigator_tools(mock_mcp)

        # Verify expected tools are registered
        expected_tools = [
            "investigator_start_capture",
            "investigator_stop_capture",
            "investigator_get_status",
            "investigator_navigate",
            "investigator_click",
            "investigator_type",
            "investigator_screenshot",
            "investigator_get_page_content",
            "investigator_get_traffic",
            "investigator_analyze",
            "investigator_export",
        ]

        for tool_name in expected_tools:
            assert tool_name in registered_tools, f"Tool {tool_name} not registered"

    def test_import_works(self) -> None:
        """Test that the module can be imported."""
        from note_mcp.investigator import register_investigator_tools

        assert callable(register_investigator_tools)


class TestStartCaptureWithoutAppDataDir:
    """investigator_start_capture reports a missing APP_DATA_DIR as a failed start."""

    @pytest.fixture(autouse=True)
    def reset_manager(self) -> Generator[None]:
        """Reset singleton state before and after each test."""
        CaptureSessionManager._instance = None
        CaptureSessionManager._domain = None
        CaptureSessionManager._output_file = None
        yield
        CaptureSessionManager._instance = None
        CaptureSessionManager._domain = None
        CaptureSessionManager._output_file = None

    @pytest.mark.asyncio
    async def test_returns_failed_start_message(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("APP_DATA_DIR", raising=False)
        tools: dict[str, Callable[..., Awaitable[str]]] = {}

        def tool_decorator() -> Callable[[Callable[..., Awaitable[str]]], Callable[..., Awaitable[str]]]:
            def wrapper(func: Callable[..., Awaitable[str]]) -> Callable[..., Awaitable[str]]:
                tools[func.__name__] = func
                return func

            return wrapper

        mock_mcp = MagicMock()
        mock_mcp.tool = tool_decorator
        register_investigator_tools(mock_mcp)

        with patch("note_mcp.investigator.core.CaptureSession") as capture_session_cls:
            capture_session_cls.return_value.start = AsyncMock()
            result = await tools["investigator_start_capture"]("note.com")

        assert result.startswith("Error: Failed to start capture session: ")
        assert "APP_DATA_DIR" in result
        capture_session_cls.assert_not_called()
