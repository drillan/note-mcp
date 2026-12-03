"""A capture that is not running, or not the one asked for, is not reported as a success (Issue #477).

The browser and the proxy are doubles; nothing is started.
"""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from playwright.async_api import Error as PlaywrightError

from note_mcp.investigator.core import CaptureSession, CaptureSessionManager, run_capture_session

EXIT_REPORT = "mitmdump exited with exit code 1 during the capture: boom"


def _page(*, closed: bool = False) -> MagicMock:
    """Return a page double that is closed when its close event is awaited."""
    page = MagicMock()
    page.is_closed.return_value = closed

    async def wait_for_event(*_: object, **__: object) -> None:
        page.is_closed.return_value = True

    page.wait_for_event = AsyncMock(side_effect=wait_for_event)
    return page


def _running_session(port: int = 8080) -> CaptureSession:
    """Return a session whose browser and proxy doubles are running."""
    session = CaptureSession(port)
    session._browser = MagicMock()
    session._browser.is_connected.return_value = True
    session._page = _page()
    session._context = MagicMock()
    session._context.pages = [session._page]
    session.proxy = MagicMock()
    session.proxy.exit_report.return_value = None
    return session


@pytest.fixture
def active() -> Generator[CaptureSession]:
    """The running session the manager holds, for note.com on port 8080."""
    session = _running_session()
    with (
        patch.object(CaptureSessionManager, "_instance", session),
        patch.object(CaptureSessionManager, "_domain", "note.com"),
        patch.object(CaptureSessionManager, "_output_file", Path("capture.flow")),
    ):
        yield session


class TestStartWhileCapturing:
    """get_or_create returns the existing session only when it is running with the same arguments."""

    @pytest.mark.asyncio
    async def test_same_arguments_return_the_running_session(self, active: CaptureSession) -> None:
        assert await CaptureSessionManager.get_or_create("note.com", 8080) is active

    @pytest.mark.asyncio
    @pytest.mark.parametrize(("domain", "port"), [("example.com", 8080), ("note.com", 9999)])
    async def test_other_arguments_raise_and_keep_the_session(
        self, active: CaptureSession, domain: str, port: int
    ) -> None:
        with pytest.raises(RuntimeError, match="already running for domain: note.com, port: 8080") as raised:
            await CaptureSessionManager.get_or_create(domain, port)

        assert "investigator_stop_capture" in str(raised.value)
        assert CaptureSessionManager._instance is active

    @pytest.mark.asyncio
    async def test_exited_mitmdump_raises(self, active: CaptureSession) -> None:
        active.proxy.exit_report.return_value = EXIT_REPORT  # type: ignore[attr-defined]

        with pytest.raises(RuntimeError, match=EXIT_REPORT) as raised:
            await CaptureSessionManager.get_or_create("note.com", 8080)

        assert "investigator_stop_capture" in str(raised.value)

    @pytest.mark.asyncio
    async def test_closed_browser_raises(self, active: CaptureSession) -> None:
        assert active._browser is not None
        active._browser.is_connected.return_value = False  # type: ignore[attr-defined]

        with pytest.raises(RuntimeError, match="browser"):
            await CaptureSessionManager.get_or_create("note.com", 8080)

    @pytest.mark.asyncio
    async def test_closed_page_raises(self, active: CaptureSession) -> None:
        # The tools act on this page only, so the session is of no use even if other tabs are open
        active._page = _page(closed=True)

        with pytest.raises(RuntimeError, match="browser"):
            await CaptureSessionManager.get_or_create("note.com", 8080)


class TestTrafficAfterMitmdumpExited:
    """The list up to the exit is not returned as if it were the whole traffic."""

    def test_get_traffic_raises(self, tmp_path: Path) -> None:
        session = _running_session()
        session.proxy.output_file = tmp_path / "capture.flow"
        session.proxy.output_file.write_bytes(b"")
        assert session.get_traffic() == []

        session.proxy.exit_report.return_value = EXIT_REPORT  # type: ignore[attr-defined]

        with pytest.raises(RuntimeError, match=EXIT_REPORT):
            session.get_traffic()


class TestWaitForClose:
    """wait_for_close ends when no tab is open."""

    @pytest.mark.asyncio
    async def test_waits_for_every_tab(self) -> None:
        session = _running_session()
        assert session._context is not None
        first, second = _page(), _page()
        session._context.pages = [first, second]  # type: ignore[misc]

        await session.wait_for_close()

        first.wait_for_event.assert_awaited_once()
        second.wait_for_event.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_ends_when_every_tab_is_already_closed(self) -> None:
        # The user may close the browser while the automatic navigation is still running
        session = _running_session()
        assert session._context is not None
        closed = _page(closed=True)
        session._page = closed
        session._context.pages = [closed]  # type: ignore[misc]

        await session.wait_for_close()

        closed.wait_for_event.assert_not_awaited()


class TestRunCaptureSession:
    """The CLI's capture fails when mitmdump ended before the browser was closed."""

    @staticmethod
    def _session() -> MagicMock:
        session = MagicMock()
        session.start = AsyncMock(return_value=MagicMock(goto=AsyncMock()))
        session.wait_for_close = AsyncMock()
        session.close = AsyncMock()
        session.proxy.exit_report.return_value = None
        return session

    @pytest.mark.asyncio
    async def test_exited_mitmdump_raises_after_closing(self, tmp_path: Path) -> None:
        session = self._session()
        session.proxy.exit_report.return_value = EXIT_REPORT

        with (
            patch("note_mcp.investigator.core.CaptureSession", return_value=session),
            pytest.raises(RuntimeError, match=EXIT_REPORT),
        ):
            await run_capture_session(tmp_path / "capture.flow")

        session.close.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_close_failure_does_not_replace_the_first_error(self, tmp_path: Path) -> None:
        # After Ctrl-C the cancellation must stay the error, or the exit code would be another one
        session = self._session()
        error = ValueError("first")
        session.wait_for_close.side_effect = error
        session.close.side_effect = PlaywrightError("Connection closed")

        with (
            patch("note_mcp.investigator.core.CaptureSession", return_value=session),
            pytest.raises(ValueError) as raised,
        ):
            await run_capture_session(tmp_path / "capture.flow")

        assert raised.value is error
        assert any("Connection closed" in note for note in raised.value.__notes__)


class TestSandbox:
    """Chromium's sandbox is off only when the environment variable asks for it."""

    @staticmethod
    async def _launch_options(tmp_path: Path) -> dict[str, object]:
        session = CaptureSession()
        browser = MagicMock()
        browser.new_context = AsyncMock(return_value=MagicMock(new_page=AsyncMock()))
        playwright = MagicMock()
        playwright.chromium.launch = AsyncMock(return_value=browser)
        with (
            patch.object(session.proxy, "start"),
            patch("playwright.async_api.async_playwright") as async_playwright,
        ):
            async_playwright.return_value.start = AsyncMock(return_value=playwright)
            await session.start(tmp_path / "capture.flow", restore_session=False)
        options: dict[str, object] = playwright.chromium.launch.call_args.kwargs
        return options

    @pytest.mark.asyncio
    @pytest.mark.parametrize("value", [None, "", "0"])
    async def test_on_by_default(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, value: str | None) -> None:
        if value is None:
            monkeypatch.delenv("NOTE_MCP_INVESTIGATOR_NO_SANDBOX", raising=False)
        else:
            monkeypatch.setenv("NOTE_MCP_INVESTIGATOR_NO_SANDBOX", value)

        options = await self._launch_options(tmp_path)

        assert options["chromium_sandbox"] is True
        assert "--no-sandbox" not in str(options["args"])

    @pytest.mark.asyncio
    async def test_off_when_asked(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        monkeypatch.setenv("NOTE_MCP_INVESTIGATOR_NO_SANDBOX", "1")

        assert (await self._launch_options(tmp_path))["chromium_sandbox"] is False
