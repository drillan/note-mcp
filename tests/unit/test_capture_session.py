"""Tests for CaptureSession and ProxyManager failures (Issue #357, #360)."""

from __future__ import annotations

import subprocess
from collections.abc import Generator
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from playwright.async_api import Error as PlaywrightError

from note_mcp.auth.session import KeyringError
from note_mcp.investigator.core import MITMDUMP_READ_TIMEOUT_SEC, CaptureSession, ProxyManager
from note_mcp.models import ErrorCode, NoteAPIError, Session

# mitmdump -r ... --set flow_detail=1 output in the format the parser documents
# (core.py comments); not recorded from a real mitmdump run
MITMDUMP_OUTPUT = (
    "127.0.0.1:49898: GET https://note.com/api/v3/notes/n7379c02632c9 HTTP/2.0\n"
    "     << HTTP/2.0 200 OK 38.5k\n"
    "127.0.0.1:49898: POST https://note.com/api/v1/text_notes HTTP/2.0\n"
    "     << HTTP/2.0 201 Created 1.2k\n"
    "127.0.0.1:49898: GET https://note.com/api/v3/notes/n7379c02632c9 HTTP/2.0\n"
    "     << HTTP/2.0 200 OK 38.5k\n"
)


def _session(expires_at: int | None = None) -> Session:
    return Session(
        cookies={"_note_session_v5": "value"},
        user_id="1",
        username="dev_user",
        expires_at=expires_at,
        created_at=0,
    )


@pytest.fixture
def capture() -> CaptureSession:
    """CaptureSession with a browser context double."""
    session = CaptureSession()
    context = MagicMock()
    context.add_cookies = AsyncMock()
    session._context = context
    return session


@pytest.fixture
def session_manager_cls() -> Generator[MagicMock]:
    """SessionManager that reads no keyring or file."""
    with patch("note_mcp.auth.session.SessionManager") as cls:
        yield cls


class TestRestoreSession:
    """_restore_session raises read and cookie failures instead of starting without a session."""

    @pytest.mark.asyncio
    async def test_keyring_failure_is_raised(self, capture: CaptureSession, session_manager_cls: MagicMock) -> None:
        error = KeyringError(message="keyring locked", os_info="Linux")
        session_manager_cls.return_value.load.side_effect = error

        with pytest.raises(KeyringError) as exc_info:
            await capture._restore_session()

        assert exc_info.value is error

    @pytest.mark.asyncio
    async def test_corrupted_session_is_raised(self, capture: CaptureSession, session_manager_cls: MagicMock) -> None:
        error = NoteAPIError(code=ErrorCode.SESSION_CORRUPTED, message="corrupted")
        session_manager_cls.return_value.load.side_effect = error

        with pytest.raises(NoteAPIError) as exc_info:
            await capture._restore_session()

        assert exc_info.value is error

    @pytest.mark.asyncio
    async def test_add_cookies_failure_is_raised(self, capture: CaptureSession, session_manager_cls: MagicMock) -> None:
        session_manager_cls.return_value.load.return_value = _session()
        error = PlaywrightError("context closed")
        assert capture._context is not None
        capture._context.add_cookies.side_effect = error  # type: ignore[attr-defined]

        with pytest.raises(PlaywrightError) as exc_info:
            await capture._restore_session()

        assert exc_info.value is error

    @pytest.mark.asyncio
    async def test_without_context_raises(self, session_manager_cls: MagicMock) -> None:
        session_manager_cls.return_value.load.return_value = _session()
        capture = CaptureSession()

        with pytest.raises(RuntimeError, match="Session not started"):
            await capture._restore_session()

    @pytest.mark.asyncio
    async def test_no_saved_session_starts_without_cookies(
        self, capture: CaptureSession, session_manager_cls: MagicMock
    ) -> None:
        session_manager_cls.return_value.load.return_value = None

        assert await capture._restore_session() is False
        capture._context.add_cookies.assert_not_awaited()  # type: ignore[union-attr]

    @pytest.mark.asyncio
    async def test_expired_session_starts_without_cookies(
        self, capture: CaptureSession, session_manager_cls: MagicMock
    ) -> None:
        session_manager_cls.return_value.load.return_value = _session(expires_at=1)

        assert await capture._restore_session() is False
        capture._context.add_cookies.assert_not_awaited()  # type: ignore[union-attr]

    @pytest.mark.asyncio
    async def test_valid_session_adds_cookies(self, capture: CaptureSession, session_manager_cls: MagicMock) -> None:
        session_manager_cls.return_value.load.return_value = _session()

        assert await capture._restore_session() is True
        capture._context.add_cookies.assert_awaited_once_with(  # type: ignore[union-attr]
            [{"name": "_note_session_v5", "value": "value", "domain": ".note.com", "path": "/"}]
        )


class TestStartWithFailedRestore:
    """start raises when restoring the saved session fails."""

    @pytest.mark.asyncio
    async def test_restore_failure_is_raised(self, tmp_path: Path) -> None:
        capture = CaptureSession()
        playwright = MagicMock()
        browser = MagicMock()
        context = MagicMock()
        playwright.chromium.launch = AsyncMock(return_value=browser)
        browser.new_context = AsyncMock(return_value=context)
        context.new_page = AsyncMock(return_value=MagicMock())
        error = KeyringError(message="keyring locked", os_info="Linux")

        with (
            patch.object(capture.proxy, "start"),
            patch.object(capture, "_verify_proxy_ready", return_value=True),
            patch("playwright.async_api.async_playwright") as async_playwright,
            patch.object(capture, "_restore_session", AsyncMock(side_effect=error)),
            pytest.raises(KeyringError) as exc_info,
        ):
            async_playwright.return_value.start = AsyncMock(return_value=playwright)
            await capture.start(tmp_path / "capture.flow")

        assert exc_info.value is error


@pytest.fixture
def flow_file(tmp_path: Path) -> Path:
    path = tmp_path / "capture.flow"
    path.write_bytes(b"")
    return path


@pytest.fixture
def started(flow_file: Path) -> CaptureSession:
    """CaptureSession whose proxy has written flow_file."""
    session = CaptureSession()
    session.proxy.output_file = flow_file
    return session


def _completed(returncode: int, stdout: str = "", stderr: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(args=["mitmdump"], returncode=returncode, stdout=stdout, stderr=stderr)


class TestGetTraffic:
    """get_traffic raises when the capture cannot be read instead of returning an empty list."""

    def test_without_output_file_raises(self) -> None:
        with pytest.raises(RuntimeError, match="Session not started"):
            CaptureSession().get_traffic()

    def test_missing_flow_file_raises(self, tmp_path: Path) -> None:
        session = CaptureSession()
        missing = tmp_path / "missing.flow"
        session.proxy.output_file = missing

        with pytest.raises(RuntimeError, match=str(missing)):
            session.get_traffic()

    def test_mitmdump_failure_raises_with_exit_code_and_stderr(self, started: CaptureSession) -> None:
        with (
            patch("note_mcp.investigator.core.subprocess.run", return_value=_completed(1, stderr="bad flow file")),
            pytest.raises(RuntimeError) as exc_info,
        ):
            started.get_traffic()

        assert "1" in str(exc_info.value)
        assert "bad flow file" in str(exc_info.value)

    def test_timeout_raises(self, started: CaptureSession) -> None:
        timeout = subprocess.TimeoutExpired(cmd=["mitmdump"], timeout=MITMDUMP_READ_TIMEOUT_SEC)

        with (
            patch("note_mcp.investigator.core.subprocess.run", side_effect=timeout),
            pytest.raises(RuntimeError, match=f"{MITMDUMP_READ_TIMEOUT_SEC}") as exc_info,
        ):
            started.get_traffic()

        assert exc_info.value.__cause__ is timeout

    def test_missing_uv_is_raised(self, started: CaptureSession) -> None:
        with (
            patch("note_mcp.investigator.core.subprocess.run", side_effect=FileNotFoundError("uv")),
            pytest.raises(FileNotFoundError),
        ):
            started.get_traffic()

    def test_empty_output_is_no_traffic(self, started: CaptureSession) -> None:
        with patch("note_mcp.investigator.core.subprocess.run", return_value=_completed(0)):
            assert started.get_traffic() == []

    def test_returns_every_request_without_pattern(self, started: CaptureSession) -> None:
        # docs/api/investigator.md shows this result as the example of investigator_get_traffic
        with patch("note_mcp.investigator.core.subprocess.run", return_value=_completed(0, stdout=MITMDUMP_OUTPUT)):
            traffic = started.get_traffic()

        assert traffic == [
            {"method": "GET", "url": "https://note.com/api/v3/notes/n7379c02632c9", "status": 200},
            {"method": "POST", "url": "https://note.com/api/v1/text_notes", "status": 201},
            {"method": "GET", "url": "https://note.com/api/v3/notes/n7379c02632c9", "status": 200},
        ]

    def test_parses_requests_and_statuses(self, started: CaptureSession) -> None:
        with patch("note_mcp.investigator.core.subprocess.run", return_value=_completed(0, stdout=MITMDUMP_OUTPUT)):
            traffic = started.get_traffic(pattern="text_notes")

        assert traffic == [{"method": "POST", "url": "https://note.com/api/v1/text_notes", "status": 201}]


class TestAnalyzeTraffic:
    """analyze_traffic reports the parsed traffic and lets read failures through."""

    def test_report_without_method(self, started: CaptureSession) -> None:
        # docs/api/investigator.md shows this report as the example of investigator_analyze
        with patch("note_mcp.investigator.core.subprocess.run", return_value=_completed(0, stdout=MITMDUMP_OUTPUT)):
            report = started.analyze_traffic("/api/")

        assert report == (
            "Traffic Analysis for pattern: /api/\n"
            "  Total requests: 3\n"
            "\n"
            "Requests by URL:\n"
            "  [2x] https://note.com/api/v3/notes/n7379c02632c9\n"
            "  [1x] https://note.com/api/v1/text_notes"
        )

    def test_report(self, started: CaptureSession) -> None:
        with patch("note_mcp.investigator.core.subprocess.run", return_value=_completed(0, stdout=MITMDUMP_OUTPUT)):
            report = started.analyze_traffic("/api/", method="GET")

        assert report == (
            "Traffic Analysis for pattern: /api/\n"
            "  Method filter: GET\n"
            "  Total requests: 2\n"
            "\n"
            "Requests by URL:\n"
            "  [2x] https://note.com/api/v3/notes/n7379c02632c9"
        )

    def test_read_failure_is_raised(self, started: CaptureSession) -> None:
        with (
            patch("note_mcp.investigator.core.subprocess.run", return_value=_completed(1, stderr="bad flow file")),
            pytest.raises(RuntimeError, match="bad flow file"),
        ):
            started.analyze_traffic("/api/")


class TestWaitForClose:
    """wait_for_close ends only when the page is closed."""

    @pytest.mark.asyncio
    async def test_returns_when_page_closes(self) -> None:
        session = CaptureSession()
        page = MagicMock()
        page.wait_for_event = AsyncMock(return_value=None)
        session._page = page

        await session.wait_for_close()

        page.wait_for_event.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_playwright_error_after_page_closed_ends_wait(self) -> None:
        session = CaptureSession()
        page = MagicMock()
        page.wait_for_event = AsyncMock(side_effect=PlaywrightError("Target page, context or browser has been closed"))
        page.is_closed.return_value = True
        session._page = page

        await session.wait_for_close()

    @pytest.mark.asyncio
    async def test_playwright_error_with_page_open_is_raised(self) -> None:
        session = CaptureSession()
        page = MagicMock()
        error = PlaywrightError("Page crashed")
        page.wait_for_event = AsyncMock(side_effect=error)
        page.is_closed.return_value = False
        session._page = page

        with pytest.raises(PlaywrightError) as exc_info:
            await session.wait_for_close()

        assert exc_info.value is error

    @pytest.mark.asyncio
    async def test_other_error_is_raised(self) -> None:
        session = CaptureSession()
        page = MagicMock()
        page.wait_for_event = AsyncMock(side_effect=ValueError("unexpected"))
        page.is_closed.return_value = True
        session._page = page

        with pytest.raises(ValueError, match="unexpected"):
            await session.wait_for_close()


class TestProxyStartFailure:
    """ProxyManager.start closes its log file when mitmdump does not start."""

    def test_exited_process_raises_and_closes_log(self) -> None:
        proxy = ProxyManager(port=8080)
        process = MagicMock()
        process.poll.return_value = 1
        log_handle = MagicMock()

        with (
            patch("note_mcp.investigator.core.open", return_value=log_handle, create=True),
            patch("note_mcp.investigator.core.subprocess.Popen", return_value=process),
            patch("note_mcp.investigator.core.time.sleep"),
            pytest.raises(RuntimeError, match="8080"),
        ):
            proxy.start(Path("capture.flow"))

        log_handle.close.assert_called_once()
        assert proxy._log_handle is None

    def test_popen_failure_is_raised_and_closes_log(self) -> None:
        proxy = ProxyManager(port=8080)
        log_handle = MagicMock()
        error = FileNotFoundError("uv")

        with (
            patch("note_mcp.investigator.core.open", return_value=log_handle, create=True),
            patch("note_mcp.investigator.core.subprocess.Popen", side_effect=error),
            patch("note_mcp.investigator.core.time.sleep"),
            pytest.raises(FileNotFoundError) as exc_info,
        ):
            proxy.start(Path("capture.flow"))

        assert exc_info.value is error
        log_handle.close.assert_called_once()
        assert proxy._log_handle is None


class TestRunCaptureSessionNavigation:
    """The CLI keeps the browser open only when the automatic navigation fails in Playwright."""

    @pytest.mark.asyncio
    async def test_playwright_error_keeps_waiting_for_close(self, tmp_path: Path) -> None:
        from note_mcp.investigator.core import run_capture_session

        page = MagicMock()
        page.goto = AsyncMock(side_effect=PlaywrightError("Timeout 30000ms exceeded"))
        with patch("note_mcp.investigator.core.CaptureSession") as cls:
            session = cls.return_value
            session.start = AsyncMock(return_value=page)
            session.wait_for_close = AsyncMock()
            session.close = AsyncMock()
            await run_capture_session(tmp_path / "capture.flow")

        session.wait_for_close.assert_awaited_once()
        session.close.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_other_error_is_raised_and_closes(self, tmp_path: Path) -> None:
        from note_mcp.investigator.core import run_capture_session

        page = MagicMock()
        page.goto = AsyncMock(side_effect=ValueError("unexpected"))
        with patch("note_mcp.investigator.core.CaptureSession") as cls:
            session = cls.return_value
            session.start = AsyncMock(return_value=page)
            session.wait_for_close = AsyncMock()
            session.close = AsyncMock()
            with pytest.raises(ValueError, match="unexpected"):
                await run_capture_session(tmp_path / "capture.flow")

        session.wait_for_close.assert_not_awaited()
        session.close.assert_awaited_once()
