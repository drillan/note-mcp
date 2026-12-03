"""Tests for CaptureSession and ProxyManager failures (Issue #357, #358, #360) and the capture filter (Issue #301)."""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Generator
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, call, patch

import pytest
from mitmproxy import http
from mitmproxy.exceptions import FlowReadException
from mitmproxy.test import tflow
from playwright.async_api import Error as PlaywrightError

from note_mcp.auth.session import KeyringError
from note_mcp.investigator.core import (
    PROXY_HOST,
    PROXY_START_POLL_INTERVAL_SEC,
    PROXY_START_TIMEOUT_SEC,
    CaptureSession,
    ProxyManager,
    require_file_session,
)
from note_mcp.investigator.filters import domain_filter_expression
from note_mcp.models import ErrorCode, NoteAPIError, Session
from tests.mitmdump import SET_FLAG, proxy_start_command, save_flows, set_option_names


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
def file_session(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Point the session at a file in a temporary directory, as the dev data directory would."""
    monkeypatch.setenv("USE_FILE_SESSION", "1")
    monkeypatch.setenv("NOTE_MCP_DATA_DIR", str(tmp_path / "dev-data"))


def _browser_doubles() -> MagicMock:
    """Return a Playwright double whose launch gives a browser with a context and a page."""
    playwright = MagicMock()
    browser = MagicMock()
    context = MagicMock()
    playwright.chromium.launch = AsyncMock(return_value=browser)
    browser.new_context = AsyncMock(return_value=context)
    context.new_page = AsyncMock(return_value=MagicMock())
    return playwright


class TestRequireFileSession:
    """investigator reads no keyring session: the file session's location must be given (Issue #405)."""

    @pytest.mark.usefixtures("file_session")
    def test_both_given_passes(self) -> None:
        require_file_session()

    @pytest.mark.parametrize("value", [None, "0", "", "true"])
    def test_use_file_session_not_1_raises(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, value: str | None
    ) -> None:
        if value is None:
            monkeypatch.delenv("USE_FILE_SESSION", raising=False)
        else:
            monkeypatch.setenv("USE_FILE_SESSION", value)
        monkeypatch.setenv("NOTE_MCP_DATA_DIR", str(tmp_path))

        with pytest.raises(RuntimeError) as exc_info:
            require_file_session()

        message = str(exc_info.value)
        assert "未設定: USE_FILE_SESSION" in message
        assert "USE_FILE_SESSION=1 NOTE_MCP_DATA_DIR=<開発用のデータディレクトリ>" in message

    @pytest.mark.parametrize("value", [None, ""])
    def test_data_dir_unset_or_empty_raises(self, monkeypatch: pytest.MonkeyPatch, value: str | None) -> None:
        monkeypatch.setenv("USE_FILE_SESSION", "1")
        if value is None:
            monkeypatch.delenv("NOTE_MCP_DATA_DIR", raising=False)
        else:
            monkeypatch.setenv("NOTE_MCP_DATA_DIR", value)

        with pytest.raises(RuntimeError) as exc_info:
            require_file_session()

        message = str(exc_info.value)
        assert "未設定: NOTE_MCP_DATA_DIR" in message
        assert "USE_FILE_SESSION=1 NOTE_MCP_DATA_DIR=<開発用のデータディレクトリ>" in message

    def test_both_missing_lists_both(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("USE_FILE_SESSION", raising=False)
        monkeypatch.delenv("NOTE_MCP_DATA_DIR", raising=False)

        with pytest.raises(RuntimeError, match="未設定: USE_FILE_SESSION, NOTE_MCP_DATA_DIR"):
            require_file_session()

    @pytest.mark.usefixtures("file_session")
    def test_missing_directory_is_not_checked(self, tmp_path: Path) -> None:
        # A wrong directory starts the capture logged out, which is visible; it never reads the keyring
        assert not (tmp_path / "dev-data").exists()

        require_file_session()


class TestStartRequiresFileSession:
    """start checks the file session's location before the proxy and browser when restoring (Issue #405)."""

    @pytest.mark.asyncio
    async def test_restore_without_file_session_starts_nothing(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.delenv("USE_FILE_SESSION", raising=False)
        capture = CaptureSession()

        with (
            patch.object(capture.proxy, "start") as proxy_start,
            patch("playwright.async_api.async_playwright") as async_playwright,
            pytest.raises(RuntimeError, match="USE_FILE_SESSION"),
        ):
            await capture.start(tmp_path / "capture.flow", restore_session=True)

        proxy_start.assert_not_called()
        async_playwright.assert_not_called()

    @pytest.mark.asyncio
    async def test_without_restore_the_location_is_not_needed(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.delenv("USE_FILE_SESSION", raising=False)
        monkeypatch.delenv("NOTE_MCP_DATA_DIR", raising=False)
        capture = CaptureSession()

        with (
            patch.object(capture.proxy, "start") as proxy_start,
            patch("playwright.async_api.async_playwright") as async_playwright,
            patch.object(capture, "_restore_session", AsyncMock()) as restore,
        ):
            async_playwright.return_value.start = AsyncMock(return_value=_browser_doubles())
            await capture.start(tmp_path / "capture.flow", restore_session=False)

        proxy_start.assert_called_once()
        restore.assert_not_awaited()

    @pytest.mark.asyncio
    @pytest.mark.usefixtures("file_session")
    async def test_restore_with_file_session_starts(self, tmp_path: Path) -> None:
        capture = CaptureSession()

        with (
            patch.object(capture.proxy, "start") as proxy_start,
            patch("playwright.async_api.async_playwright") as async_playwright,
            patch.object(capture, "_restore_session", AsyncMock()) as restore,
        ):
            async_playwright.return_value.start = AsyncMock(return_value=_browser_doubles())
            await capture.start(tmp_path / "capture.flow", restore_session=True)

        proxy_start.assert_called_once()
        restore.assert_awaited_once()


class TestProxyHost:
    """mitmdump, the port check and the browser all use the loopback address (Issue #405)."""

    def test_proxy_host_is_loopback(self) -> None:
        assert PROXY_HOST == "127.0.0.1"

    def test_mitmdump_listens_on_proxy_host(self, tmp_path: Path) -> None:
        cmd = proxy_start_command(None, tmp_path / "capture.flow")

        index = cmd.index(f"listen_host={PROXY_HOST}")
        assert cmd[index - 1] == SET_FLAG

    def test_port_check_connects_to_proxy_host(self) -> None:
        from note_mcp.investigator.core import _port_accepts_connections

        with patch("note_mcp.investigator.core.socket.socket") as socket_cls:
            sock = socket_cls.return_value.__enter__.return_value
            sock.connect_ex.return_value = 1
            _port_accepts_connections(8080)

        sock.connect_ex.assert_called_once_with((PROXY_HOST, 8080))

    @pytest.mark.asyncio
    async def test_browser_proxy_is_proxy_host(self, tmp_path: Path) -> None:
        capture = CaptureSession(proxy_port=8081)
        playwright = _browser_doubles()

        with (
            patch.object(capture.proxy, "start"),
            patch("playwright.async_api.async_playwright") as async_playwright,
        ):
            async_playwright.return_value.start = AsyncMock(return_value=playwright)
            await capture.start(tmp_path / "capture.flow", restore_session=False)

        proxy = playwright.chromium.launch.call_args.kwargs["proxy"]
        assert proxy == {"server": f"http://{PROXY_HOST}:8081"}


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
    @pytest.mark.usefixtures("file_session")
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
            patch("playwright.async_api.async_playwright") as async_playwright,
            patch.object(capture, "_restore_session", AsyncMock(side_effect=error)),
            pytest.raises(KeyringError) as exc_info,
        ):
            async_playwright.return_value.start = AsyncMock(return_value=playwright)
            await capture.start(tmp_path / "capture.flow")

        assert exc_info.value is error


def _note_flow(method: str, path: str, status: int) -> http.HTTPFlow:
    flow = tflow.tflow(resp=http.Response.make(status))
    flow.request.scheme = "https"
    flow.request.host = "note.com"
    flow.request.port = 443
    flow.request.method = method
    flow.request.path = path
    return flow


@pytest.fixture
def started(tmp_path: Path) -> CaptureSession:
    """CaptureSession whose capture file holds three flows built with mitmproxy's test helpers."""
    path = tmp_path / "capture.flow"
    save_flows(
        path,
        [
            _note_flow("GET", "/api/v3/notes/n7379c02632c9", 200),
            _note_flow("POST", "/api/v1/text_notes", 201),
            _note_flow("GET", "/api/v3/notes/n7379c02632c9", 200),
        ],
    )
    session = CaptureSession()
    session.proxy.output_file = path
    return session


@pytest.fixture
def broken(tmp_path: Path) -> CaptureSession:
    """CaptureSession whose capture file is not one mitmproxy can read."""
    path = tmp_path / "broken.flow"
    path.write_bytes(b"not a flow")
    session = CaptureSession()
    session.proxy.output_file = path
    return session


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

    def test_broken_file_raises_with_path_and_cause(self, broken: CaptureSession) -> None:
        with pytest.raises(RuntimeError) as exc_info:
            broken.get_traffic()

        assert str(exc_info.value).startswith(f"Failed reading {broken.proxy.output_file}: FlowReadException: ")
        assert isinstance(exc_info.value.__cause__, FlowReadException)

    def test_missing_mitmproxy_raises(self, monkeypatch: pytest.MonkeyPatch, started: CaptureSession) -> None:
        monkeypatch.setitem(sys.modules, "mitmproxy", None)

        with pytest.raises(RuntimeError, match="^mitmproxy is not installed"):
            started.get_traffic()

    def test_empty_file_is_no_traffic(self, tmp_path: Path) -> None:
        session = CaptureSession()
        session.proxy.output_file = tmp_path / "empty.flow"
        session.proxy.output_file.write_bytes(b"")

        assert session.get_traffic() == []

    def test_returns_every_request_without_pattern(self, started: CaptureSession) -> None:
        # docs/api/investigator.md shows this result as the example of investigator_get_traffic
        assert started.get_traffic() == [
            {"method": "GET", "url": "https://note.com/api/v3/notes/n7379c02632c9", "status": 200},
            {"method": "POST", "url": "https://note.com/api/v1/text_notes", "status": 201},
            {"method": "GET", "url": "https://note.com/api/v3/notes/n7379c02632c9", "status": 200},
        ]

    def test_returns_only_requests_matching_the_pattern(self, started: CaptureSession) -> None:
        assert started.get_traffic(pattern="text_notes") == [
            {"method": "POST", "url": "https://note.com/api/v1/text_notes", "status": 201}
        ]


class TestAnalyzeTraffic:
    """analyze_traffic reports the traffic and lets read failures through."""

    def test_report_without_method(self, started: CaptureSession) -> None:
        # docs/api/investigator.md shows this report as the example of investigator_analyze
        assert started.analyze_traffic("/api/") == (
            "Traffic Analysis for pattern: /api/\n"
            "  Total requests: 3\n"
            "\n"
            "Requests by URL:\n"
            "  [2x] https://note.com/api/v3/notes/n7379c02632c9\n"
            "  [1x] https://note.com/api/v1/text_notes"
        )

    def test_report(self, started: CaptureSession) -> None:
        assert started.analyze_traffic("/api/", method="GET") == (
            "Traffic Analysis for pattern: /api/\n"
            "  Method filter: GET\n"
            "  Total requests: 2\n"
            "\n"
            "Requests by URL:\n"
            "  [2x] https://note.com/api/v3/notes/n7379c02632c9"
        )

    def test_read_failure_is_raised(self, broken: CaptureSession) -> None:
        with pytest.raises(RuntimeError, match="^Failed reading "):
            broken.analyze_traffic("/api/")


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


class TestKeyboardInput:
    """press_key and type_keys send keys to the element that has focus (Issue #412)."""

    @pytest.mark.asyncio
    async def test_press_key_presses_key(self) -> None:
        session = CaptureSession()
        page = MagicMock()
        page.keyboard.press = AsyncMock()
        session._page = page

        result = await session.press_key("Shift+Enter")

        page.keyboard.press.assert_awaited_once_with("Shift+Enter")
        assert result == "Pressed Shift+Enter"

    @pytest.mark.asyncio
    async def test_type_keys_types_key_by_key(self) -> None:
        session = CaptureSession()
        page = MagicMock()
        page.keyboard.type = AsyncMock()
        page.fill = AsyncMock()
        session._page = page

        result = await session.type_keys("本文")

        page.keyboard.type.assert_awaited_once_with("本文")
        page.fill.assert_not_awaited()
        assert result == "Typed 2 character(s) key by key"

    @pytest.mark.asyncio
    async def test_unknown_key_error_is_raised(self) -> None:
        session = CaptureSession()
        page = MagicMock()
        error = PlaywrightError('Keyboard.press: Unknown key: "Foo"')
        page.keyboard.press = AsyncMock(side_effect=error)
        session._page = page

        with pytest.raises(PlaywrightError) as exc_info:
            await session.press_key("Foo")

        assert exc_info.value is error

    @pytest.mark.asyncio
    @pytest.mark.parametrize(("method", "argument"), [("press_key", "Enter"), ("type_keys", "x")])
    async def test_without_session_raises(self, method: str, argument: str) -> None:
        with pytest.raises(RuntimeError, match="^Session not started$"):
            await getattr(CaptureSession(), method)(argument)


CORE = "note_mcp.investigator.core"


@pytest.fixture
def log_handle() -> MagicMock:
    handle = MagicMock()
    handle.read.return_value = b"Error logged during startup, exiting...\n"
    return handle


class TestProxyStart:
    """ProxyManager.start waits until mitmdump accepts connections, and says why it did not."""

    @pytest.fixture(autouse=True)
    def _in_tmp_path(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        """Keep the capture file start creates out of the repository."""
        monkeypatch.chdir(tmp_path)

    def test_capture_file_failure_raises_without_starting_mitmdump(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        output = tmp_path / "capture.flow"
        output.write_bytes(b"old")

        def fchmod(fd: int, mode: int) -> None:
            raise PermissionError("denied")

        monkeypatch.setattr(os, "fchmod", fchmod)
        with (
            patch(f"{CORE}.subprocess.Popen") as popen,
            patch(f"{CORE}._port_accepts_connections", return_value=False),
            pytest.raises(RuntimeError, match="denied") as exc_info,
        ):
            ProxyManager(port=8080).start(output)

        assert str(output) in str(exc_info.value)
        popen.assert_not_called()
        assert list(tmp_path.iterdir()) == [output]
        assert output.read_bytes() == b"old"

    def test_returns_once_port_accepts_connections(self, log_handle: MagicMock) -> None:
        proxy = ProxyManager(port=8080)
        process = MagicMock()
        process.poll.return_value = None

        with (
            patch(f"{CORE}.tempfile.TemporaryFile", return_value=log_handle),
            patch(f"{CORE}.subprocess.Popen", return_value=process) as popen,
            patch(f"{CORE}._port_accepts_connections", side_effect=[False, False, True]),
            patch(f"{CORE}.time.monotonic", return_value=0.0),
            patch(f"{CORE}.time.sleep") as sleep,
        ):
            proxy.start(Path("capture.flow"))

        assert popen.call_args.kwargs["stderr"] is log_handle
        assert popen.call_args.kwargs["stdout"] is subprocess.DEVNULL
        assert sleep.call_args_list == [call(PROXY_START_POLL_INTERVAL_SEC)]
        assert proxy.process is process
        log_handle.close.assert_not_called()

    def test_mitmdump_is_started_directly_without_the_callers_stdin(self, log_handle: MagicMock) -> None:
        # A launcher such as uv would take the SIGKILL of stop in mitmdump's place, and under stdio
        # the caller's stdin is the pipe the MCP messages come through (Issue #477)
        process = MagicMock()
        process.poll.return_value = None

        with (
            patch(f"{CORE}.tempfile.TemporaryFile", return_value=log_handle),
            patch(f"{CORE}.subprocess.Popen", return_value=process) as popen,
            patch(f"{CORE}._port_accepts_connections", side_effect=[False, True]),
        ):
            ProxyManager(port=8080).start(Path("capture.flow"))

        command = Path(popen.call_args.args[0][0])
        assert command.stem == "mitmdump"
        assert command.parent == Path(sys.executable).parent
        assert popen.call_args.kwargs["stdin"] is subprocess.DEVNULL

    def test_missing_mitmdump_raises_and_replaces_no_file(self, tmp_path: Path) -> None:
        output = tmp_path / "capture.flow"
        output.write_bytes(b"old")

        with (
            patch(f"{CORE}.shutil.which", return_value=None),
            patch(f"{CORE}.subprocess.Popen") as popen,
            patch(f"{CORE}._port_accepts_connections", return_value=False),
            pytest.raises(RuntimeError, match="uv sync --group dev"),
        ):
            ProxyManager(port=8080).start(output)

        popen.assert_not_called()
        assert output.read_bytes() == b"old"

    def test_log_is_not_written_to_a_named_path(self, log_handle: MagicMock) -> None:
        proxy = ProxyManager(port=8080)
        process = MagicMock()
        process.poll.return_value = None

        with (
            patch(f"{CORE}.open", create=True) as opened,
            patch(f"{CORE}.tempfile.TemporaryFile", return_value=log_handle),
            patch(f"{CORE}.subprocess.Popen", return_value=process),
            patch(f"{CORE}._port_accepts_connections", side_effect=[False, True]),
            patch(f"{CORE}.time.monotonic", return_value=0.0),
            patch(f"{CORE}.time.sleep"),
        ):
            proxy.start(Path("capture.flow"))

        opened.assert_not_called()

    def test_port_in_use_raises_without_starting_mitmdump(self) -> None:
        proxy = ProxyManager(port=8080)

        with (
            patch(f"{CORE}.tempfile.TemporaryFile") as temporary_file,
            patch(f"{CORE}.subprocess.Popen") as popen,
            patch(f"{CORE}._port_accepts_connections", return_value=True),
            pytest.raises(RuntimeError, match="8080"),
        ):
            proxy.start(Path("capture.flow"))

        popen.assert_not_called()
        temporary_file.assert_not_called()
        assert proxy.process is None
        assert not Path("capture.flow").exists()

    def test_exited_process_raises_with_exit_code_and_stderr(self, log_handle: MagicMock) -> None:
        proxy = ProxyManager(port=8080)
        process = MagicMock()
        process.poll.return_value = 1

        with (
            patch(f"{CORE}.tempfile.TemporaryFile", return_value=log_handle),
            patch(f"{CORE}.subprocess.Popen", return_value=process),
            patch(f"{CORE}._port_accepts_connections", return_value=False),
            patch(f"{CORE}.time.monotonic", return_value=0.0),
            patch(f"{CORE}.time.sleep"),
            pytest.raises(RuntimeError) as exc_info,
        ):
            proxy.start(Path("capture.flow"))

        message = str(exc_info.value)
        assert "8080" in message
        assert "exit code 1" in message
        assert "Error logged during startup, exiting..." in message
        log_handle.seek.assert_called_once_with(0)
        log_handle.close.assert_called_once()
        assert proxy._log_handle is None
        assert proxy.process is None

    def test_timeout_raises_and_stops_mitmdump(self, log_handle: MagicMock) -> None:
        proxy = ProxyManager(port=8080)
        process = MagicMock()
        process.poll.return_value = None

        with (
            patch(f"{CORE}.tempfile.TemporaryFile", return_value=log_handle),
            patch(f"{CORE}.subprocess.Popen", return_value=process),
            patch(f"{CORE}._port_accepts_connections", return_value=False),
            patch(f"{CORE}.time.monotonic", side_effect=[0.0, 1.0, PROXY_START_TIMEOUT_SEC]),
            patch(f"{CORE}.time.sleep"),
            pytest.raises(RuntimeError) as exc_info,
        ):
            proxy.start(Path("capture.flow"))

        message = str(exc_info.value)
        assert "8080" in message
        assert f"{PROXY_START_TIMEOUT_SEC}" in message
        process.terminate.assert_called_once()
        log_handle.close.assert_called_once()
        assert proxy._log_handle is None
        assert proxy.process is None

    def test_popen_failure_is_raised_and_closes_log(self, log_handle: MagicMock) -> None:
        proxy = ProxyManager(port=8080)
        error = FileNotFoundError("uv")

        with (
            patch(f"{CORE}.tempfile.TemporaryFile", return_value=log_handle),
            patch(f"{CORE}.subprocess.Popen", side_effect=error),
            patch(f"{CORE}._port_accepts_connections", return_value=False),
            pytest.raises(FileNotFoundError) as exc_info,
        ):
            proxy.start(Path("capture.flow"))

        assert exc_info.value is error
        log_handle.close.assert_called_once()
        assert proxy._log_handle is None

    def test_stop_failure_keeps_start_error(self, log_handle: MagicMock, caplog: pytest.LogCaptureFixture) -> None:
        proxy = ProxyManager(port=8080)
        process = MagicMock()
        process.poll.return_value = 1
        process.terminate.side_effect = OSError("terminate failed")

        with (
            patch(f"{CORE}.tempfile.TemporaryFile", return_value=log_handle),
            patch(f"{CORE}.subprocess.Popen", return_value=process),
            patch(f"{CORE}._port_accepts_connections", return_value=False),
            patch(f"{CORE}.time.monotonic", return_value=0.0),
            patch(f"{CORE}.time.sleep"),
            pytest.raises(RuntimeError, match="exit code 1") as exc_info,
        ):
            proxy.start(Path("capture.flow"))

        notes = getattr(exc_info.value, "__notes__", [])
        assert any("OSError: terminate failed" in note for note in notes)
        assert notes == ["Stopping mitmdump after the failed start also failed: OSError: terminate failed"]
        assert "Stopping mitmdump after the failed start failed" in caplog.text


class TestProxyStartFilter:
    """The domain filter limits which flows mitmdump writes to the capture file."""

    def test_domain_filter_is_the_save_stream_filter(self, tmp_path: Path) -> None:
        cmd = proxy_start_command("note.com", tmp_path / "capture.flow")

        index = cmd.index(f"save_stream_filter={domain_filter_expression('note.com')}")
        assert cmd[index - 1] == SET_FLAG
        assert set_option_names(cmd) == ["listen_host", "flow_detail", "save_stream_filter"]

    def test_no_domain_filter_sets_no_filter(self, tmp_path: Path) -> None:
        cmd = proxy_start_command(None, tmp_path / "capture.flow")

        assert set_option_names(cmd) == ["listen_host", "flow_detail"]


class TestCaptureSessionStartUsesProxyCheck:
    """The port check lives in ProxyManager.start; CaptureSession adds no second wait."""

    def test_no_separate_readiness_check(self) -> None:
        assert not hasattr(CaptureSession, "_verify_proxy_ready")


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


def _started_capture() -> tuple[CaptureSession, MagicMock, MagicMock, MagicMock]:
    """CaptureSession whose browser, Playwright and proxy are doubles."""
    session = CaptureSession()
    browser = MagicMock()
    browser.close = AsyncMock()
    playwright = MagicMock()
    playwright.stop = AsyncMock()
    proxy = MagicMock()
    session._browser = browser
    session._playwright = playwright
    session._context = MagicMock()
    session._page = MagicMock()
    session.proxy = proxy
    return session, browser, playwright, proxy


def _assert_closed(session: CaptureSession) -> None:
    assert session._browser is None
    assert session._playwright is None
    assert session._context is None
    assert session._page is None


class TestClose:
    """close closes the browser, stops Playwright and the proxy even when a step fails (Issue #364)."""

    @pytest.mark.asyncio
    async def test_closes_every_resource(self) -> None:
        session, browser, playwright, proxy = _started_capture()

        await session.close()

        browser.close.assert_awaited_once()
        playwright.stop.assert_awaited_once()
        proxy.stop.assert_called_once()
        _assert_closed(session)

    @pytest.mark.asyncio
    async def test_browser_close_failure_still_stops_playwright_and_proxy(self) -> None:
        session, browser, playwright, proxy = _started_capture()
        close_error = PlaywrightError("browser close failed")
        browser.close.side_effect = close_error

        with pytest.raises(PlaywrightError) as exc_info:
            await session.close()

        assert exc_info.value is close_error
        playwright.stop.assert_awaited_once()
        proxy.stop.assert_called_once()
        _assert_closed(session)

    @pytest.mark.asyncio
    async def test_playwright_stop_failure_still_stops_proxy(self) -> None:
        session, _browser, playwright, proxy = _started_capture()
        stop_error = PlaywrightError("playwright stop failed")
        playwright.stop.side_effect = stop_error

        with pytest.raises(PlaywrightError) as exc_info:
            await session.close()

        assert exc_info.value is stop_error
        proxy.stop.assert_called_once()
        _assert_closed(session)

    @pytest.mark.asyncio
    async def test_proxy_stop_failure_is_raised(self) -> None:
        session, _browser, _playwright, proxy = _started_capture()
        stop_error = subprocess.TimeoutExpired("mitmdump", 5)
        proxy.stop.side_effect = stop_error

        with pytest.raises(subprocess.TimeoutExpired) as exc_info:
            await session.close()

        assert exc_info.value is stop_error
        _assert_closed(session)

    @pytest.mark.asyncio
    async def test_first_failure_is_raised_and_later_ones_noted(self) -> None:
        session, browser, playwright, proxy = _started_capture()
        close_error = PlaywrightError("browser close failed")
        browser.close.side_effect = close_error
        playwright.stop.side_effect = RuntimeError("playwright stop failed")
        proxy.stop.side_effect = OSError("proxy stop failed")

        with pytest.raises(PlaywrightError) as exc_info:
            await session.close()

        assert exc_info.value is close_error
        notes = exc_info.value.__notes__
        assert any("Stopping Playwright also failed: RuntimeError: playwright stop failed" in n for n in notes)
        assert any("Stopping the proxy also failed: OSError: proxy stop failed" in n for n in notes)
        _assert_closed(session)

    @pytest.mark.asyncio
    async def test_unstarted_session_closes_without_error(self) -> None:
        session = CaptureSession()
        session.proxy = MagicMock()

        await session.close()

        session.proxy.stop.assert_called_once()
        _assert_closed(session)
