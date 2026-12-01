"""SIGTERM closes the browser and the capture session before the server exits (Issue #363).

The server runs in a child process (tests/integration/sigterm_server.py) whose
close steps only write to a marker file; no browser or mitmdump is started and
no tool is called.
"""

from __future__ import annotations

import os
import queue
import signal
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Generator
from pathlib import Path
from typing import IO
from unittest.mock import AsyncMock, MagicMock

import anyio
import pytest

from note_mcp.browser.manager import BrowserManager
from note_mcp.investigator.core import CaptureSessionManager
from note_mcp.server import exit_close_steps
from note_mcp.utils.cleanup import close_all
from tests.integration.sigterm_server import CLOSED_LINE, CLOSING_LINE, HANG_MODE

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="SIGTERM from another process cannot be handled")

REPO_ROOT = Path(__file__).resolve().parents[2]
CHILD_MODULE = "tests.integration.sigterm_server"
CLOSE_MODE = "close"
# Logged by fastmcp once the lifespan and the SIGTERM receiver are in place
STARTED_LOG = "Starting MCP server"
STARTUP_TIMEOUT_SEC = 30.0
EXIT_TIMEOUT_SEC = 15.0
MARKER_POLL_INTERVAL_SEC = 0.1
LOOPBACK_HOST = "127.0.0.1"


class ServerProcess:
    """note_mcp's main() in a child process, with its stderr read line by line."""

    def __init__(self, marker: Path, mode: str, server_args: list[str]) -> None:
        env = {**os.environ, "FASTMCP_SHOW_SERVER_BANNER": "false"}
        self.process = subprocess.Popen(
            [sys.executable, "-m", CHILD_MODULE, str(marker), mode, *server_args],
            cwd=REPO_ROOT,
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
        )
        self.stderr_lines: list[str] = []
        self._lines: queue.Queue[str | None] = queue.Queue()
        assert self.process.stderr is not None
        threading.Thread(target=self._read, args=(self.process.stderr,), daemon=True).start()

    def _read(self, stream: IO[str]) -> None:
        for line in stream:
            self._lines.put(line)
        self._lines.put(None)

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
        server = ServerProcess(marker, mode, server_args)
        servers.append(server)
        server.wait_for_log(STARTED_LOG)
        return server

    yield start
    for server in servers:
        server.stop()


TRANSPORTS = [pytest.param([], id="stdio"), pytest.param(_http_args(), id="http")]


class TestSigterm:
    @pytest.mark.parametrize("server_args", TRANSPORTS)
    def test_sigterm_closes_resources_and_ends_the_process_by_sigterm(
        self, start_server: StartServer, marker: Path, server_args: list[str]
    ) -> None:
        # stdin stays open: a client or process manager may send SIGTERM without closing it
        server = start_server(CLOSE_MODE, server_args)

        server.process.send_signal(signal.SIGTERM)

        assert server.wait() == -signal.SIGTERM
        assert _marker_lines(marker)[:2] == [CLOSING_LINE, CLOSED_LINE]

    def test_second_sigterm_ends_the_process_while_closing_hangs(self, start_server: StartServer, marker: Path) -> None:
        server = start_server(HANG_MODE, [])
        server.process.send_signal(signal.SIGTERM)
        _wait_for_marker_line(server, marker, CLOSING_LINE)

        server.process.send_signal(signal.SIGTERM)

        assert server.wait() == -signal.SIGTERM
        assert _marker_lines(marker) == [CLOSING_LINE]

    def test_closing_stdin_still_closes_resources_once_and_exits_normally(
        self, start_server: StartServer, marker: Path
    ) -> None:
        server = start_server(CLOSE_MODE, [])

        server.close_stdin()

        assert server.wait() == 0
        assert _marker_lines(marker) == [CLOSING_LINE, CLOSED_LINE]


class TestConcurrentClose:
    """Under HTTP, the SIGTERM receiver and the lifespan both run the close steps.

    uvicorn also stops the server on SIGTERM, so the lifespan's close can run
    while the receiver's close is in progress; the second must close nothing again.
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
