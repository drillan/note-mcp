"""main() in a child process: closing on signals, the HTTP Host/Origin check and --investigator.

SIGTERM and SIGINT close the browser and the capture session before the server
exits (Issue #363, #369); the HTTP server checks Host and Origin (Issue #309).

The server runs in a child process (tests/integration/sigterm_server.py) whose
close steps only write to a marker file; no browser or mitmdump is started and
no tool is called.
"""

from __future__ import annotations

import http.client
import json
import os
import queue
import signal
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Generator
from http import HTTPStatus
from pathlib import Path
from typing import IO
from unittest.mock import AsyncMock, MagicMock

import anyio
import mcp.types
import pytest
from fastmcp import Client
from fastmcp.client.transports import StdioTransport

from note_mcp.browser.manager import BrowserManager
from note_mcp.investigator.core import CaptureSessionManager
from note_mcp.server import exit_close_steps
from note_mcp.utils.cleanup import close_all
from tests.integration.investigator_flag_server import FILE_SESSION_MODE, NO_FILE_SESSION_MODE
from tests.integration.sigterm_server import CLOSED_LINE, CLOSING_LINE, HANG_MODE, SLOW_MODE

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="signals from another process cannot be handled")

REPO_ROOT = Path(__file__).resolve().parents[2]
CHILD_MODULE = "tests.integration.sigterm_server"
INVESTIGATOR_CHILD_MODULE = "tests.integration.investigator_flag_server"
INVESTIGATOR_FLAG = "--investigator"
INVESTIGATOR_TOOL_PREFIX = "investigator_"
NOTE_TOOL_PREFIX = "note_"
CLOSE_MODE = "close"
# Logged by fastmcp once the lifespan and the SIGTERM receiver are in place
STARTED_LOG = "Starting MCP server"
STARTUP_TIMEOUT_SEC = 30.0
EXIT_TIMEOUT_SEC = 15.0
MARKER_POLL_INTERVAL_SEC = 0.1
LOOPBACK_HOST = "127.0.0.1"
# Logged by uvicorn once the port accepts connections
LISTENING_LOG = "Uvicorn running on"
MCP_PATH = "/mcp"
FOREIGN_HOST = "evil.example.com"
LAN_HOST = "mymachine.local"
# How long the server must keep running after the first signal while closing hangs
STILL_CLOSING_SEC = 2.0
# Answered over stdout once the server has read the request line from stdin
INITIALIZE_REQUEST = mcp.types.JSONRPCRequest(
    jsonrpc="2.0",
    id=1,
    method="initialize",
    params={
        "protocolVersion": mcp.types.LATEST_PROTOCOL_VERSION,
        "capabilities": {},
        "clientInfo": {"name": "test_main", "version": "0"},
    },
)


class ServerProcess:
    """note_mcp's main() in a child process, with its stderr read line by line."""

    def __init__(self, marker: Path, mode: str, server_args: list[str], *, read_stdout: bool) -> None:
        env = {**os.environ, "FASTMCP_SHOW_SERVER_BANNER": "false"}
        self.process = subprocess.Popen(
            [sys.executable, "-m", CHILD_MODULE, str(marker), mode, *server_args],
            cwd=REPO_ROOT,
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE if read_stdout else subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
        )
        self.stderr_lines: list[str] = []
        self._lines: queue.Queue[str | None] = queue.Queue()
        self._stdout_lines: queue.Queue[str | None] = queue.Queue()
        assert self.process.stderr is not None
        threading.Thread(target=self._read, args=(self.process.stderr, self._lines), daemon=True).start()
        if self.process.stdout is not None:
            threading.Thread(target=self._read, args=(self.process.stdout, self._stdout_lines), daemon=True).start()

    @staticmethod
    def _read(stream: IO[str], lines: queue.Queue[str | None]) -> None:
        for line in stream:
            lines.put(line)
        lines.put(None)

    def wait_for_log(self, text: str) -> None:
        deadline = time.monotonic() + STARTUP_TIMEOUT_SEC
        while (remaining := deadline - time.monotonic()) > 0:
            try:
                line = self._lines.get(timeout=remaining)
            except queue.Empty:
                break
            if line is None:
                raise AssertionError(f"server exited before logging {text!r}: {self.stderr_lines}")
            self.stderr_lines.append(line)
            if text in line:
                return
        raise AssertionError(f"server did not log {text!r} within {STARTUP_TIMEOUT_SEC} s: {self.stderr_lines}")

    def wait_until_reading_stdin(self) -> None:
        """Send initialize over stdio and wait for the answer.

        Right after the startup log, the thread reading stdin may not be
        blocked in readline yet, and a signal arriving then ends the server
        without waiting for stdin; once the request is answered, the reader
        has gone back to readline.
        """
        assert self.process.stdin is not None
        self.process.stdin.write(INITIALIZE_REQUEST.model_dump_json(by_alias=True, exclude_none=True) + "\n")
        self.process.stdin.flush()
        try:
            line = self._stdout_lines.get(timeout=STARTUP_TIMEOUT_SEC)
        except queue.Empty:
            raise AssertionError(f"server did not answer initialize within {STARTUP_TIMEOUT_SEC} s") from None
        if line is None:
            raise AssertionError(f"server exited before answering initialize: {self.stderr_lines}")
        assert mcp.types.JSONRPCResponse.model_validate_json(line).id == INITIALIZE_REQUEST.id

    def assert_still_running(self) -> None:
        try:
            returncode = self.process.wait(timeout=STILL_CLOSING_SEC)
        except subprocess.TimeoutExpired:
            return
        raise AssertionError(f"server exited with {returncode} within {STILL_CLOSING_SEC} s")

    def wait(self) -> int:
        try:
            return self.process.wait(timeout=EXIT_TIMEOUT_SEC)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()
            raise AssertionError(f"server did not exit within {EXIT_TIMEOUT_SEC} s") from None

    def close_stdin(self) -> None:
        assert self.process.stdin is not None
        self.process.stdin.close()

    def stop(self) -> None:
        if self.process.poll() is None:
            self.process.kill()
            self.process.wait()
        if self.process.stdin is not None:
            self.process.stdin.close()


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind((LOOPBACK_HOST, 0))
        port: int = sock.getsockname()[1]
        return port


def _http_args() -> list[str]:
    return ["--http", "--host", LOOPBACK_HOST, "--port", str(_free_port())]


def _marker_lines(marker: Path) -> list[str]:
    return marker.read_text(encoding="utf-8").splitlines() if marker.exists() else []


def _wait_for_marker_line(server: ServerProcess, marker: Path, line: str) -> None:
    deadline = time.monotonic() + EXIT_TIMEOUT_SEC
    while line not in _marker_lines(marker):
        if server.process.poll() is not None:
            raise AssertionError(f"server exited with {server.process.returncode} before writing {line!r}")
        if time.monotonic() > deadline:
            raise AssertionError(f"{line!r} was not written within {EXIT_TIMEOUT_SEC} s")
        time.sleep(MARKER_POLL_INTERVAL_SEC)


@pytest.fixture
def marker(tmp_path: Path) -> Path:
    return tmp_path / "marker"


StartServer = Callable[[str, list[str]], ServerProcess]


@pytest.fixture
def start_server(marker: Path) -> Generator[StartServer]:
    """Start the server and wait until it serves; every server started is killed at teardown."""
    servers: list[ServerProcess] = []

    def start(mode: str, server_args: list[str]) -> ServerProcess:
        stdio = not server_args
        server = ServerProcess(marker, mode, server_args, read_stdout=stdio)
        servers.append(server)
        server.wait_for_log(STARTED_LOG)
        if stdio:
            server.wait_until_reading_stdin()
        return server

    yield start
    for server in servers:
        server.stop()


SIGNALS = [pytest.param(signal.SIGTERM, id="SIGTERM"), pytest.param(signal.SIGINT, id="SIGINT")]
TRANSPORTS = [pytest.param([], id="stdio"), pytest.param(_http_args(), id="http")]


class TestSignals:
    @pytest.mark.parametrize("signum", SIGNALS)
    @pytest.mark.parametrize("server_args", TRANSPORTS)
    def test_signal_closes_resources_and_ends_the_process_by_the_signal(
        self, start_server: StartServer, marker: Path, server_args: list[str], signum: signal.Signals
    ) -> None:
        # stdin stays open: a client or process manager may send the signal without closing it
        server = start_server(CLOSE_MODE, server_args)

        server.process.send_signal(signum)

        assert server.wait() == -signum
        assert _marker_lines(marker)[:2] == [CLOSING_LINE, CLOSED_LINE]

    @pytest.mark.parametrize("signum", SIGNALS)
    @pytest.mark.parametrize("server_args", TRANSPORTS)
    def test_close_outlasting_the_server_stop_finishes_and_ends_the_process_by_the_signal(
        self, start_server: StartServer, marker: Path, server_args: list[str], signum: signal.Signals
    ) -> None:
        # Under HTTP, uvicorn restores the signal handlers while this close is still running
        server = start_server(SLOW_MODE, server_args)

        server.process.send_signal(signum)

        assert server.wait() == -signum
        # Under HTTP the lifespan's close runs too and writes its own lines
        assert CLOSED_LINE in _marker_lines(marker)

    # Not under HTTP: uvicorn restores the handlers it found when serve() returns,
    # so a second signal sent after that is ignored
    @pytest.mark.parametrize("signum", SIGNALS)
    def test_second_signal_ends_the_process_while_closing_hangs(
        self, start_server: StartServer, marker: Path, signum: signal.Signals
    ) -> None:
        server = start_server(HANG_MODE, [])
        server.process.send_signal(signum)
        _wait_for_marker_line(server, marker, CLOSING_LINE)
        # The first signal does not cut the close short
        server.assert_still_running()

        server.process.send_signal(signum)

        assert server.wait() == -signum
        assert _marker_lines(marker) == [CLOSING_LINE]

    def test_closing_stdin_still_closes_resources_once_and_exits_normally(
        self, start_server: StartServer, marker: Path
    ) -> None:
        server = start_server(CLOSE_MODE, [])

        server.close_stdin()

        assert server.wait() == 0
        assert _marker_lines(marker) == [CLOSING_LINE, CLOSED_LINE]


def _post_initialize(port: int, headers: dict[str, str]) -> int:
    """Send initialize to the server on 127.0.0.1 and return the HTTP status.

    http.client instead of httpx2, which tests.isolation blocks.
    """
    connection = http.client.HTTPConnection(LOOPBACK_HOST, port, timeout=STARTUP_TIMEOUT_SEC)
    try:
        connection.request(
            "POST",
            MCP_PATH,
            body=INITIALIZE_REQUEST.model_dump_json(by_alias=True, exclude_none=True),
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json, text/event-stream",
                **headers,
            },
        )
        return connection.getresponse().status
    finally:
        connection.close()


class TestHttpHostOriginCheck:
    """The HTTP server rejects requests a web page could send through DNS rebinding (Issue #309)."""

    @pytest.fixture
    def port(self) -> int:
        return _free_port()

    @pytest.fixture
    def start_http_server(self, start_server: StartServer, port: int) -> Callable[[], None]:
        def start() -> None:
            server = start_server(CLOSE_MODE, ["--http", "--host", LOOPBACK_HOST, "--port", str(port)])
            server.wait_for_log(LISTENING_LOG)

        return start

    @pytest.mark.parametrize("host", [LOOPBACK_HOST, "localhost"])
    def test_loopback_host_is_accepted(self, start_http_server: Callable[[], None], port: int, host: str) -> None:
        start_http_server()

        assert _post_initialize(port, {"Host": f"{host}:{port}"}) == HTTPStatus.OK

    def test_foreign_host_is_rejected(self, start_http_server: Callable[[], None], port: int) -> None:
        start_http_server()

        assert _post_initialize(port, {"Host": FOREIGN_HOST}) == HTTPStatus.MISDIRECTED_REQUEST

    def test_foreign_origin_is_rejected(self, start_http_server: Callable[[], None], port: int) -> None:
        start_http_server()

        status = _post_initialize(port, {"Host": f"{LOOPBACK_HOST}:{port}", "Origin": f"http://{FOREIGN_HOST}"})

        assert status == HTTPStatus.FORBIDDEN

    def test_host_in_fastmcp_setting_is_accepted(
        self, start_http_server: Callable[[], None], port: int, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("FASTMCP_HTTP_ALLOWED_HOSTS", json.dumps([LAN_HOST]))
        start_http_server()

        assert _post_initialize(port, {"Host": f"{LAN_HOST}:{port}"}) == HTTPStatus.OK
        assert _post_initialize(port, {"Host": FOREIGN_HOST}) == HTTPStatus.MISDIRECTED_REQUEST


class TestConcurrentClose:
    """Under HTTP, the signal receiver and the lifespan both run the close steps.

    uvicorn also stops the server on SIGTERM and SIGINT, so the lifespan's close
    can run while the receiver's close is in progress; the second must close nothing again.
    """

    @pytest.fixture(autouse=True)
    def _reset_managers(self) -> Generator[None]:
        yield
        BrowserManager._instance = None
        BrowserManager._browser = None
        BrowserManager._playwright = None
        BrowserManager._context = None
        BrowserManager._page = None
        BrowserManager._lock = None
        CaptureSessionManager._instance = None

    async def test_second_concurrent_close_closes_nothing_again(self) -> None:
        browser = MagicMock()
        browser.close = AsyncMock()
        playwright = MagicMock()
        playwright.stop = AsyncMock()
        session = MagicMock()
        session.close = AsyncMock()
        BrowserManager._lock = None
        BrowserManager._browser = browser
        BrowserManager._playwright = playwright
        CaptureSessionManager._instance = session

        async with anyio.create_task_group() as tg:
            tg.start_soon(close_all, exit_close_steps())
            tg.start_soon(close_all, exit_close_steps())

        browser.close.assert_awaited_once()
        playwright.stop.assert_awaited_once()
        session.close.assert_awaited_once()


def _investigator_child_env() -> dict[str, str]:
    # The child removes INVESTIGATOR_MODE itself; removed here too so the parent's value cannot leak
    env = {**os.environ, "FASTMCP_SHOW_SERVER_BANNER": "false"}
    env.pop("INVESTIGATOR_MODE", None)
    return env


class TestInvestigatorFlag:
    """`python -m note_mcp --investigator` enables investigator mode as INVESTIGATOR_MODE=1 does (Issue #416)."""

    async def test_flag_registers_investigator_tools(self) -> None:
        transport = StdioTransport(
            command=sys.executable,
            args=["-m", INVESTIGATOR_CHILD_MODULE, FILE_SESSION_MODE, INVESTIGATOR_FLAG],
            env=_investigator_child_env(),
            cwd=str(REPO_ROOT),
        )

        async with Client(transport) as client:
            names = [tool.name for tool in await client.list_tools()]

        assert any(name.startswith(INVESTIGATOR_TOOL_PREFIX) for name in names), names
        assert any(name.startswith(NOTE_TOOL_PREFIX) for name in names), names

    def test_flag_without_file_session_stops_before_serving(self) -> None:
        completed = subprocess.run(
            [sys.executable, "-m", INVESTIGATOR_CHILD_MODULE, NO_FILE_SESSION_MODE, INVESTIGATOR_FLAG],
            cwd=REPO_ROOT,
            env=_investigator_child_env(),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=STARTUP_TIMEOUT_SEC,
            check=False,
        )

        assert completed.returncode != 0
        assert "RuntimeError" in completed.stderr
        assert "USE_FILE_SESSION" in completed.stderr
        assert STARTED_LOG not in completed.stderr

    async def test_without_flag_registers_no_investigator_tools(self) -> None:
        transport = StdioTransport(
            command=sys.executable,
            args=["-m", INVESTIGATOR_CHILD_MODULE, FILE_SESSION_MODE],
            env=_investigator_child_env(),
            cwd=str(REPO_ROOT),
        )

        async with Client(transport) as client:
            names = [tool.name for tool in await client.list_tools()]

        assert not any(name.startswith(INVESTIGATOR_TOOL_PREFIX) for name in names), names
        assert any(name.startswith(NOTE_TOOL_PREFIX) for name in names), names
