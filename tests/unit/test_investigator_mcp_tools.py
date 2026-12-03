"""Tests for investigator MCP tools."""

from __future__ import annotations

import base64
from collections.abc import Awaitable, Callable, Generator
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastmcp import Client, FastMCP
from mcp_types import ImageContent
from playwright.async_api import Error as PlaywrightError
from playwright.async_api import TimeoutError as PlaywrightTimeoutError

from note_mcp.investigator.core import CaptureSession, CaptureSessionManager
from note_mcp.investigator.mcp_tools import register_investigator_tools
from tests.tool_error import tool_error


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
            "investigator_press_key",
            "investigator_type_keys",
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


class TestStartCaptureDescription:
    @pytest.mark.asyncio
    async def test_domain_example_is_the_host_of_the_api(self) -> None:
        """note.com's API is at https://note.com/api/…, which api.note.com does not record (Issue #504)."""
        mcp = FastMCP("test")
        register_investigator_tools(mcp)

        tool = await mcp.get_tool("investigator_start_capture")

        assert tool is not None
        assert "（例: note.com）" in tool.parameters["properties"]["domain"]["description"]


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
            result = await tool_error(tools["investigator_start_capture"]("note.com"))

        assert result.startswith("Error: Failed to start capture session: ")
        assert "APP_DATA_DIR" in result
        capture_session_cls.assert_not_called()


def _registered_tools() -> dict[str, Callable[..., Awaitable[str]]]:
    tools: dict[str, Callable[..., Awaitable[str]]] = {}

    def tool_decorator() -> Callable[[Callable[..., Awaitable[str]]], Callable[..., Awaitable[str]]]:
        def wrapper(func: Callable[..., Awaitable[str]]) -> Callable[..., Awaitable[str]]:
            tools[func.__name__] = func
            return func

        return wrapper

    mock_mcp = MagicMock()
    mock_mcp.tool = tool_decorator
    register_investigator_tools(mock_mcp)
    return tools


@pytest.fixture
def active_session() -> Generator[MagicMock]:
    """Active CaptureSession double returned to every tool."""
    session = MagicMock()
    for name in ("navigate", "click", "type_text", "press_key", "type_keys", "screenshot", "get_page_content"):
        setattr(session, name, AsyncMock())
    with patch.object(CaptureSessionManager, "get_active_session", AsyncMock(return_value=session)):
        yield session


# (tool, arguments, session method the tool calls)
SESSION_TOOLS: list[tuple[str, dict[str, str], str]] = [
    ("investigator_navigate", {"url": "https://note.com/drillan/n/n7379c02632c9"}, "navigate"),
    ("investigator_click", {"selector": "button"}, "click"),
    ("investigator_type", {"selector": "input", "text": "x"}, "type_text"),
    ("investigator_press_key", {"key": "Enter"}, "press_key"),
    ("investigator_type_keys", {"text": "x"}, "type_keys"),
    ("investigator_screenshot", {}, "screenshot"),
    ("investigator_get_page_content", {}, "get_page_content"),
    ("investigator_get_traffic", {}, "get_traffic"),
    ("investigator_analyze", {"pattern": "/api/"}, "analyze_traffic"),
    ("investigator_export", {"output_path": "traffic.json"}, "export_traffic"),
]


class TestWithoutSession:
    """Every tool that needs a session says that there is none."""

    @pytest.mark.asyncio
    @pytest.mark.parametrize(("tool", "arguments", "method"), SESSION_TOOLS)
    async def test_returns_error(self, tool: str, arguments: dict[str, str], method: str) -> None:
        with patch.object(CaptureSessionManager, "get_active_session", AsyncMock(return_value=None)):
            result = await tool_error(_registered_tools()[tool](**arguments))

        assert result == "Error: No active capture session. Start one first."


class TestScreenshotDescription:
    """The description names the part of the page that is taken (Issue #477)."""

    @pytest.mark.asyncio
    async def test_says_the_visible_part(self) -> None:
        page = MagicMock(screenshot=AsyncMock(return_value=b"png"))
        session = CaptureSession()
        session._page = page
        await session.screenshot()
        # full_page is off by default in Playwright
        page.screenshot.assert_awaited_once_with()

        description = _registered_tools()["investigator_screenshot"].__doc__

        assert description is not None
        assert "表示中の範囲" in description
        assert "ページ全体の" not in description


class TestScreenshotImage:
    """A client gets the screenshot as an MCP image, not as base64 text (Issue #496)."""

    @pytest.mark.asyncio
    async def test_result_is_one_png_image(self) -> None:
        png = b"\x89PNG\r\n\x1a\n\x00\xff"
        session = CaptureSession()
        session._page = MagicMock(screenshot=AsyncMock(return_value=png))
        mcp: FastMCP = FastMCP("investigator-test")
        register_investigator_tools(mcp)

        with patch.object(CaptureSessionManager, "get_active_session", AsyncMock(return_value=session)):
            async with Client(mcp) as client:
                result = await client.call_tool("investigator_screenshot")

        (content,) = result.content
        assert isinstance(content, ImageContent)
        assert content.mime_type == "image/png"
        assert base64.b64decode(content.data, validate=True) == png
        # The image is not sent a second time as a base64 string
        assert result.structured_content is None


class TestUnexpectedErrors:
    """Unexpected exceptions leave the tools and fastmcp reports them as tool errors."""

    @pytest.mark.asyncio
    @pytest.mark.parametrize(("tool", "arguments", "method"), SESSION_TOOLS)
    async def test_session_tool_raises(
        self, active_session: MagicMock, tool: str, arguments: dict[str, str], method: str
    ) -> None:
        getattr(active_session, method).side_effect = ValueError("unexpected")

        with pytest.raises(ValueError, match="unexpected"):
            await _registered_tools()[tool](**arguments)

    @pytest.mark.asyncio
    async def test_start_capture_raises(self) -> None:
        with (
            patch.object(CaptureSessionManager, "get_or_create", AsyncMock(side_effect=ValueError("unexpected"))),
            pytest.raises(ValueError, match="unexpected"),
        ):
            await _registered_tools()["investigator_start_capture"]("note.com")

    @pytest.mark.asyncio
    async def test_stop_capture_raises(self) -> None:
        with (
            patch.object(CaptureSessionManager, "close", AsyncMock(side_effect=ValueError("unexpected"))),
            pytest.raises(ValueError, match="unexpected"),
        ):
            await _registered_tools()["investigator_stop_capture"]()

    @pytest.mark.asyncio
    async def test_fastmcp_reports_tool_error(self, active_session: MagicMock) -> None:
        from fastmcp import FastMCP
        from fastmcp.exceptions import ToolError

        mcp = FastMCP("investigator-test")
        register_investigator_tools(mcp)
        active_session.navigate.side_effect = ValueError("unexpected")

        with pytest.raises(ToolError, match=r"^Error calling tool 'investigator_navigate': unexpected$"):
            await mcp.call_tool("investigator_navigate", {"url": "https://note.com/drillan/n/n7379c02632c9"})


class TestTrafficReadFailure:
    """A capture that cannot be read is reported as an error, not as no traffic."""

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("tool", "arguments", "method"),
        [t for t in SESSION_TOOLS if t[2] in ("get_traffic", "analyze_traffic", "export_traffic")],
    )
    async def test_returns_error(
        self, active_session: MagicMock, tool: str, arguments: dict[str, str], method: str
    ) -> None:
        getattr(active_session, method).side_effect = RuntimeError("mitmdump failed (exit code 1): bad flow file")

        result = await tool_error(_registered_tools()[tool](**arguments))

        assert result == "Error: mitmdump failed (exit code 1): bad flow file"


class TestPlaywrightTimeout:
    """Playwright timeouts are reported as timeouts."""

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("tool", "arguments", "method", "expected"),
        [
            (
                "investigator_navigate",
                {"url": "https://note.com/drillan/n/n7379c02632c9"},
                "navigate",
                "Error: Navigation to https://note.com/drillan/n/n7379c02632c9 timed out.",
            ),
            ("investigator_click", {"selector": "button"}, "click", "Error: Click on 'button' timed out."),
            (
                "investigator_type",
                {"selector": "input", "text": "x"},
                "type_text",
                "Error: Typing into 'input' timed out.",
            ),
        ],
    )
    async def test_returns_timeout_message(
        self, active_session: MagicMock, tool: str, arguments: dict[str, str], method: str, expected: str
    ) -> None:
        getattr(active_session, method).side_effect = PlaywrightTimeoutError("Timeout 30000ms exceeded.")

        assert await tool_error(_registered_tools()[tool](**arguments)) == expected


class TestKeyboardTools:
    """investigator_press_key and investigator_type_keys (Issue #412)."""

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("tool", "arguments", "method", "argument"),
        [
            ("investigator_press_key", {"key": "Shift+Enter"}, "press_key", "Shift+Enter"),
            ("investigator_type_keys", {"text": "本文"}, "type_keys", "本文"),
        ],
    )
    async def test_returns_session_result(
        self, active_session: MagicMock, tool: str, arguments: dict[str, str], method: str, argument: str
    ) -> None:
        getattr(active_session, method).return_value = "done"

        assert await _registered_tools()[tool](**arguments) == "done"
        getattr(active_session, method).assert_awaited_once_with(argument)

    @pytest.mark.asyncio
    async def test_unknown_key_is_reported_as_tool_error(self, active_session: MagicMock) -> None:
        from fastmcp import FastMCP
        from fastmcp.exceptions import ToolError

        mcp = FastMCP("investigator-test")
        register_investigator_tools(mcp)
        active_session.press_key.side_effect = PlaywrightError('Keyboard.press: Unknown key: "Foo"')

        with pytest.raises(ToolError, match=r"^Error calling tool 'investigator_press_key': .*Unknown key: \"Foo\""):
            await mcp.call_tool("investigator_press_key", {"key": "Foo"})
