"""Closing is finished although the caller is cancelled, and within a limit (Issue #476).

An MCP request is cancelled through an anyio cancel scope, where every await raises again.
The browser, Playwright and the proxy are fakes; nothing is started.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable, Generator
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import anyio
import anyio.lowlevel
import pytest

from note_mcp.auth.browser import login_with_browser
from note_mcp.browser.manager import BrowserManager
from note_mcp.investigator.core import CaptureSessionManager
from note_mcp.utils import cleanup
from note_mcp.utils.cleanup import close_all


def _recording(events: list[str], name: str, seconds: float = 0) -> Callable[[], Awaitable[None]]:
    """A close step that awaits, as closing a browser does."""

    async def close() -> None:
        events.append(f"{name} start")
        await anyio.sleep(seconds)
        events.append(f"{name} done")

    return close


_BOTH_DONE = ["first start", "first done", "second start", "second done"]


class TestCloseAllWhenCancelled:
    @pytest.mark.asyncio
    async def test_every_step_finishes_in_a_cancelled_scope(self) -> None:
        events: list[str] = []
        with anyio.CancelScope() as scope:
            scope.cancel()
            await close_all([("First", _recording(events, "first")), ("Second", _recording(events, "second"))])
            events.append("returned")
            # The cancellation is kept for the next await
            await anyio.lowlevel.checkpoint()
            events.append("not cancelled")

        assert events == [*_BOTH_DONE, "returned"]
        assert scope.cancelled_caught

    @pytest.mark.asyncio
    async def test_cancellation_during_a_step_does_not_cut_it(self) -> None:
        events: list[str] = []
        with anyio.CancelScope() as scope:

            async def cancel_then_close() -> None:
                scope.cancel()
                await _recording(events, "first", 0.01)()

            await close_all([("First", cancel_then_close), ("Second", _recording(events, "second"))])

        assert events == _BOTH_DONE

    @pytest.mark.asyncio
    async def test_task_cancellation_is_raised_after_the_remaining_steps(self) -> None:
        events: list[str] = []
        task = asyncio.create_task(
            close_all([("First", _recording(events, "first", 60)), ("Second", _recording(events, "second"))])
        )
        await asyncio.sleep(0.01)
        task.cancel()

        with pytest.raises(asyncio.CancelledError):
            await task

        assert events == ["first start", "second start", "second done"]

    @pytest.mark.asyncio
    async def test_failures_are_noted_on_the_task_cancellation(self) -> None:
        async def fail() -> None:
            raise OSError("disk")

        async def cancelled() -> None:
            raise asyncio.CancelledError

        with pytest.raises(asyncio.CancelledError) as exc_info:
            await close_all([("Closing A", fail), ("Closing B", cancelled), ("Closing C", fail)])

        assert exc_info.value.__notes__ == [
            "Closing C also failed: OSError: disk",
            "Closing A also failed: OSError: disk",
        ]


class TestCloseStepLimit:
    @pytest.fixture(autouse=True)
    def short_limit(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(cleanup, "CLOSE_STEP_TIMEOUT_SEC", 0.05)

    @pytest.mark.asyncio
    async def test_step_that_hangs_is_reported_and_the_next_one_runs(self) -> None:
        events: list[str] = []

        with pytest.raises(TimeoutError, match=r"^First did not finish within 0\.05 seconds$"):
            await close_all([("First", anyio.sleep_forever), ("Second", _recording(events, "second"))])

        assert events == ["second start", "second done"]

    @pytest.mark.asyncio
    async def test_step_that_hangs_is_noted_on_the_given_error(self) -> None:
        error = OSError("stdin broken")

        await close_all([("First", anyio.sleep_forever)], error=error)

        assert error.__notes__ == ["First also failed: TimeoutError: First did not finish within 0.05 seconds"]

    @pytest.mark.asyncio
    async def test_step_made_of_steps_within_their_limits_is_not_reported(self) -> None:
        events: list[str] = []

        async def nested() -> None:
            await close_all(
                [("First", _recording(events, "first", 0.035)), ("Second", _recording(events, "second", 0.035))]
            )

        await close_all([("Nested", nested)])

        assert events == _BOTH_DONE


@pytest.fixture
def events() -> Generator[list[str]]:
    """Events of the fake browser; the singletons are empty before and after."""

    def reset() -> None:
        BrowserManager._instance = None
        BrowserManager._playwright = None
        BrowserManager._browser = None
        BrowserManager._context = None
        BrowserManager._page = None
        BrowserManager._lock = None
        CaptureSessionManager._instance = None

    reset()
    yield []
    reset()


def _playwright(events: list[str], page: MagicMock) -> MagicMock:
    """async_playwright whose browser and driver record their closing."""
    context = MagicMock()
    context.new_page = AsyncMock(return_value=page)
    browser = MagicMock()
    browser.new_context = AsyncMock(return_value=context)
    browser.close = _recording(events, "browser")
    browser.is_connected.return_value = True
    playwright = MagicMock()
    playwright.chromium.launch = AsyncMock(return_value=browser)
    playwright.stop = _recording(events, "playwright")
    async_playwright = MagicMock()
    async_playwright.return_value.start = AsyncMock(return_value=playwright)
    return async_playwright


_BROWSER_CLOSED = ["browser start", "browser done", "playwright start", "playwright done"]


class TestCancelledLogin:
    @pytest.mark.asyncio
    async def test_waiting_login_closes_the_browser(self, events: list[str]) -> None:
        page = MagicMock()
        page.url = "https://note.com/login"
        page.goto = AsyncMock()

        async def wait_for_url(*_: object, **__: object) -> None:
            scope.cancel()
            await anyio.sleep_forever()

        page.wait_for_url = wait_for_url
        session_manager = MagicMock()
        session_manager.load.return_value = None
        with (
            patch("note_mcp.browser.manager.async_playwright", _playwright(events, page)),
            patch("note_mcp.auth.browser.SessionManager", return_value=session_manager),
            anyio.CancelScope() as scope,
        ):
            await login_with_browser(timeout=300)

        assert scope.cancelled_caught
        assert events == _BROWSER_CLOSED

    @pytest.mark.asyncio
    async def test_login_cancelled_while_playwright_starts_stops_the_driver(self, events: list[str]) -> None:
        """The driver process runs before start() returns the object that stops it."""
        async_playwright = _playwright(events, MagicMock())
        playwright: MagicMock = async_playwright.return_value.start.return_value

        async def launch(**_: object) -> None:
            # Awaits as the real one does, so the cancellation kept during the start is raised here
            await anyio.sleep_forever()

        playwright.chromium.launch = launch

        async def start() -> MagicMock:
            scope.cancel()
            await _recording(events, "driver", 0.01)()
            return playwright

        async_playwright.return_value.start = start
        with patch("note_mcp.browser.manager.async_playwright", async_playwright), anyio.CancelScope() as scope:
            await login_with_browser(timeout=300)

        assert scope.cancelled_caught
        assert events[:2] == ["driver start", "driver done"]
        assert events[-2:] == ["playwright start", "playwright done"]

    @pytest.mark.asyncio
    async def test_playwright_that_does_not_start_is_an_error(
        self, events: list[str], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr("note_mcp.browser.manager.PLAYWRIGHT_START_TIMEOUT_SEC", 0.05)
        async_playwright = _playwright(events, MagicMock())
        async_playwright.return_value.start = anyio.sleep_forever

        with (
            patch("note_mcp.browser.manager.async_playwright", async_playwright),
            pytest.raises(TimeoutError, match="Playwright did not start within 0.05 seconds"),
        ):
            async with asyncio.timeout(2):
                await BrowserManager.get_instance().get_page(headless=True)

    @pytest.mark.asyncio
    async def test_login_cancelled_while_closing_returns_no_session(self, events: list[str]) -> None:
        manager = MagicMock()

        async def close() -> None:
            scope.cancel()

        manager.close = close
        # Returned although cancelled, the session would be saved by note_login
        with (
            patch("note_mcp.auth.browser.BrowserManager.get_instance", return_value=manager),
            patch("note_mcp.auth.browser._login_in_new_browser", AsyncMock(return_value="session")),
            anyio.CancelScope() as scope,
        ):
            await login_with_browser(timeout=300)
            events.append("returned")

        assert events == []


class TestCancelledCapture:
    """The capture session holds mitmdump, which keeps its port until it is stopped."""

    @pytest.fixture(autouse=True)
    def proxy(self, events: list[str], monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        monkeypatch.setenv("APP_DATA_DIR", str(tmp_path))
        monkeypatch.setenv("USE_FILE_SESSION", "1")
        monkeypatch.setenv("NOTE_MCP_DATA_DIR", str(tmp_path))
        target = "note_mcp.investigator.core.ProxyManager"
        monkeypatch.setattr(f"{target}.start", lambda *_, **__: events.append("proxy.start"))
        monkeypatch.setattr(f"{target}.stop", lambda *_: events.append("proxy.stop"))

    @pytest.mark.asyncio
    async def test_cancelled_stop_also_stops_the_proxy(self, events: list[str]) -> None:
        with patch("playwright.async_api.async_playwright", _playwright(events, MagicMock())):
            await CaptureSessionManager.get_or_create("note.com")
        events.clear()

        with anyio.CancelScope() as scope:
            scope.cancel()
            await CaptureSessionManager.close()

        assert events == [*_BROWSER_CLOSED, "proxy.stop"]
        assert CaptureSessionManager.get_status() == {"active": False}

    @staticmethod
    async def _capture_with_slow_stop(events: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
        """Start a capture whose mitmdump takes 0.1 seconds to end, in the thread that waits for it."""

        def stop(_: object) -> None:
            events.append("proxy.stop start")
            time.sleep(0.1)
            events.append("proxy.stop done")

        monkeypatch.setattr("note_mcp.investigator.core.ProxyManager.stop", stop)
        with patch("playwright.async_api.async_playwright", _playwright(events, MagicMock())):
            await CaptureSessionManager.get_or_create("note.com")
        events.clear()

    @pytest.mark.asyncio
    async def test_cancelled_stop_waits_for_a_slow_proxy(
        self, events: list[str], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        await self._capture_with_slow_stop(events, monkeypatch)

        with anyio.CancelScope() as scope:
            scope.cancel()
            await CaptureSessionManager.close()

        assert events == [*_BROWSER_CLOSED, "proxy.stop start", "proxy.stop done"]

    @pytest.mark.asyncio
    async def test_task_cancelled_while_the_proxy_stops_waits_for_it(
        self, events: list[str], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        await self._capture_with_slow_stop(events, monkeypatch)
        task = asyncio.create_task(CaptureSessionManager.close())
        async with asyncio.timeout(5):
            while "proxy.stop start" not in events:
                await asyncio.sleep(0.005)
        task.cancel()

        with pytest.raises(asyncio.CancelledError):
            await task

        assert events[-1] == "proxy.stop done"

    @pytest.mark.asyncio
    async def test_step_limit_does_not_abandon_the_thread_stopping_the_proxy(
        self, events: list[str], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """ProxyManager.stop has its own limit, after which it kills mitmdump."""
        await self._capture_with_slow_stop(events, monkeypatch)
        monkeypatch.setattr(cleanup, "CLOSE_STEP_TIMEOUT_SEC", 0.03)

        await CaptureSessionManager.close()

        assert events[-1] == "proxy.stop done"

    @pytest.mark.asyncio
    async def test_start_cancelled_while_playwright_starts_stops_the_driver(self, events: list[str]) -> None:
        """The driver process runs before start() returns the object that stops it (Issue #482)."""
        async_playwright = _playwright(events, MagicMock())
        playwright: MagicMock = async_playwright.return_value.start.return_value

        async def launch(**_: object) -> None:
            # Awaits as the real one does, so the cancellation kept during the start is raised here
            await anyio.sleep_forever()

        playwright.chromium.launch = launch

        async def start() -> MagicMock:
            scope.cancel()
            await _recording(events, "driver", 0.01)()
            return playwright

        async_playwright.return_value.start = start
        with patch("playwright.async_api.async_playwright", async_playwright), anyio.CancelScope() as scope:
            await CaptureSessionManager.get_or_create("note.com")

        assert scope.cancelled_caught
        assert events == [
            "proxy.start",
            "driver start",
            "driver done",
            "playwright start",
            "playwright done",
            "proxy.stop",
        ]
        assert CaptureSessionManager.get_status() == {"active": False}

    @pytest.mark.asyncio
    async def test_playwright_that_does_not_start_is_an_error(
        self, events: list[str], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # The limit is the one of BrowserManager
        monkeypatch.setattr("note_mcp.browser.manager.PLAYWRIGHT_START_TIMEOUT_SEC", 0.05)
        async_playwright = _playwright(events, MagicMock())
        async_playwright.return_value.start = anyio.sleep_forever

        with (
            patch("playwright.async_api.async_playwright", async_playwright),
            pytest.raises(TimeoutError, match="Playwright did not start within 0.05 seconds"),
        ):
            async with asyncio.timeout(2):
                await CaptureSessionManager.get_or_create("note.com")

        assert events == ["proxy.start", "proxy.stop"]

    @pytest.mark.asyncio
    async def test_cancelled_start_also_stops_the_proxy(self, events: list[str]) -> None:
        async_playwright = _playwright(events, MagicMock())
        browser = async_playwright.return_value.start.return_value.chromium.launch.return_value

        async def new_context(**_: object) -> None:
            scope.cancel()
            await anyio.sleep_forever()

        browser.new_context = new_context
        with patch("playwright.async_api.async_playwright", async_playwright), anyio.CancelScope() as scope:
            await CaptureSessionManager.get_or_create("note.com")

        assert scope.cancelled_caught
        assert events == ["proxy.start", *_BROWSER_CLOSED, "proxy.stop"]
        assert CaptureSessionManager.get_status() == {"active": False}
