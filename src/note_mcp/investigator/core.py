"""HTTP traffic investigation core module.

Provides proxy management and capture session handling for API investigation.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import os
import re
import shutil
import socket
import subprocess
import sysconfig
import tempfile
import time
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import IO, TYPE_CHECKING, Any, ClassVar

import anyio

from note_mcp.auth.file_session import DATA_DIR_ENV
from note_mcp.auth.session import USE_FILE_SESSION_ENV
from note_mcp.browser.manager import start_playwright
from note_mcp.investigator.filters import domain_filter_expression
from note_mcp.investigator.flow_file import read_flows
from note_mcp.utils.cleanup import CloseStep, close_all, close_noting_failure
from note_mcp.utils.private_file import replace_with_private_file

if TYPE_CHECKING:
    from playwright.async_api import Browser, BrowserContext, Page, Playwright

logger = logging.getLogger(__name__)

# Timeout constants (Article 6: named constants for all timeouts)
PROXY_STOP_TIMEOUT_SEC: int = 5  # Timeout for stopping proxy process
PAGE_CLOSE_WAIT_TIMEOUT_MS: int = 0  # No time limit (Playwright's meaning of 0): the user closes the page
PAGE_NAVIGATION_TIMEOUT_MS: int = 30000  # Timeout for page navigation
PROXY_START_TIMEOUT_SEC: float = 8.0  # Time mitmdump has to accept connections after it is started
PROXY_START_POLL_INTERVAL_SEC: float = 0.5  # Wait between checks while mitmdump starts
PROXY_CONNECT_TIMEOUT_SEC: float = 1.0  # Timeout for one connection attempt to the proxy port

# Environment variable naming the directory where capture files are saved
APP_DATA_DIR_ENV: str = "APP_DATA_DIR"

# Environment variable that turns Chromium's sandbox off when it is "1", for machines where it does not start
NO_SANDBOX_ENV: str = "NOTE_MCP_INVESTIGATOR_NO_SANDBOX"

# The address mitmdump listens on, the port check connects to and the browser uses as its proxy.
# Loopback only: on every interface, other machines on the LAN could use the proxy (Issue #405)
PROXY_HOST: str = "127.0.0.1"

# The HTTP methods get_traffic lists
TRAFFIC_METHODS: frozenset[str] = frozenset({"GET", "POST", "PUT", "DELETE", "PATCH"})
# The status get_traffic gives a request that ended in an error without a response
NO_RESPONSE_STATUS: int = 0


def require_file_session() -> None:
    """Raise unless the session is read from a file whose directory is given.

    investigator runs on the developer's machine, whose keyring may hold the
    production account's session; restoring it would start the capture
    logged in to production (Issue #405). The condition matches the one
    SessionManager uses to choose the file backend, plus a non-empty
    NOTE_MCP_DATA_DIR, so ~/.note-mcp is not used either. Whether the
    directory exists is not checked: a wrong directory starts logged out,
    which is visible, and reads no keyring.

    Raises:
        RuntimeError: If USE_FILE_SESSION is not "1" or NOTE_MCP_DATA_DIR is
            unset or empty. The message names the missing variables.
    """
    missing = [
        name
        for name, given in (
            (USE_FILE_SESSION_ENV, os.environ.get(USE_FILE_SESSION_ENV) == "1"),
            (DATA_DIR_ENV, bool(os.environ.get(DATA_DIR_ENV))),
        )
        if not given
    ]
    if missing:
        msg = (
            "investigator はキーリングのセッションを読みません（本番のアカウントのセッションとの取り違えを防ぐため）。"
            f"ファイルのセッションの置き場所を指定してください。未設定: {', '.join(missing)}。"
            f"例: {USE_FILE_SESSION_ENV}=1 {DATA_DIR_ENV}=<開発用のデータディレクトリ>"
        )
        raise RuntimeError(msg)


def _port_accepts_connections(port: int) -> bool:
    """Return whether something accepts TCP connections on PROXY_HOST:port.

    Args:
        port: Port number to try.

    Returns:
        True if a connection was accepted.
    """
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(PROXY_CONNECT_TIMEOUT_SEC)
        return sock.connect_ex((PROXY_HOST, port)) == 0


def _mitmdump_path() -> str:
    """Return the mitmdump installed in the running interpreter's environment.

    Started directly, not through `uv run`: a SIGKILL would end only uv and
    leave mitmdump holding the port (Issue #477).

    Returns:
        Path to the mitmdump command.

    Raises:
        RuntimeError: If mitmproxy is not installed in this environment.
    """
    path = shutil.which("mitmdump", path=sysconfig.get_path("scripts"))
    if path is None:
        raise RuntimeError("mitmproxy is not installed. Run: uv sync --group dev")
    return path


async def _run_in_thread(blocking: Callable[[], None]) -> None:
    """Run a blocking function in a thread, and always wait for it to end.

    Not asyncio.to_thread or anyio.to_thread.run_sync: a task's cancel() would
    abandon the thread, and a close that follows a cancelled start could run
    before mitmdump is started and leave it running.

    Args:
        blocking: The function to run.

    Raises:
        asyncio.CancelledError: If cancelled meanwhile, once the function has
            ended; its own exception is then the cause.
        Exception: Whatever the function raised.
    """
    future = asyncio.get_running_loop().run_in_executor(None, blocking)
    cancelled: asyncio.CancelledError | None = None
    # The scope holds back anyio's cancellation, which is otherwise repeated at every await
    with anyio.CancelScope(shield=True):
        while not future.done():
            try:
                await asyncio.wait([future])
            except asyncio.CancelledError as e:
                cancelled = e
    if cancelled is not None:
        raise cancelled from future.exception()
    future.result()


class ProxyManager:
    """Manages mitmproxy (mitmdump) process lifecycle.

    Attributes:
        port: Proxy server port
        process: Subprocess running mitmdump
        output_file: Path to traffic capture file
    """

    def __init__(self, port: int = 8080) -> None:
        """Initialize proxy manager.

        Args:
            port: Port number for the proxy server
        """
        self.port = port
        self.process: subprocess.Popen[bytes] | None = None
        self.output_file: Path | None = None
        self._log_handle: IO[bytes] | None = None

    def start(self, output: Path, domain_filter: str | None = None) -> None:
        """Start mitmproxy in dump mode and wait until it accepts connections.

        The capture file is created empty with mode 600 before mitmdump is
        started, replacing an existing file: the traffic holds login cookies.

        Args:
            output: Path to save captured traffic, taken as it is (mitmdump's
                "+", "~" and strftime notations are not interpreted)
            domain_filter: Optional domain (e.g., "note.com"); only flows whose host
                contains it as is, ignoring case, are written to output
                (see filters.domain_filter_expression)

        Raises:
            RuntimeError: If mitmproxy is not installed, if the port already accepts
                connections before mitmdump is started, if the capture file cannot be created with
                mode 600, if mitmdump exits while starting (the message has its
                exit code and stderr), or if it does not accept connections
                within PROXY_START_TIMEOUT_SEC.
        """
        mitmdump = _mitmdump_path()

        # Without this check a process already listening on the port would pass the readiness check below
        if _port_accepts_connections(self.port):
            msg = (
                f"Port {self.port} is already accepting connections. Stop the process using it or choose another port."
            )
            raise RuntimeError(msg)

        self.output_file = output
        try:
            output.parent.mkdir(parents=True, exist_ok=True)
            # mitmdump truncates an existing -w file and keeps its mode, but creates a new one with the umask's
            with replace_with_private_file(output):
                pass
        except OSError as e:
            msg = f"Could not create the capture file {output}: {e}"
            raise RuntimeError(msg) from e

        cmd = [
            mitmdump,
            "--mode",
            f"regular@{self.port}",
            # The mode spec names no host, so mitmproxy listens on listen_host (its default '' is every interface)
            "--set",
            f"listen_host={PROXY_HOST}",
            "--set",
            "flow_detail=3",
            "-w",
            # mitmdump reads a leading "+" as append, a leading "~" as the home directory and "%" as strftime;
            # an absolute path with "%%" names the file created above and no other
            str(output.absolute()).replace("%", "%%"),
        ]

        # save_stream_filter limits the flows written by -w; a name mitmdump does not know is dropped silently
        if domain_filter:
            cmd.extend(["--set", f"save_stream_filter={domain_filter_expression(domain_filter)}"])

        # stderr goes to an unnamed temporary file, not PIPE: nobody reads it while mitmdump runs,
        # and a full pipe blocks the proxy (Issue #15). The file leaves no path behind.
        self._log_handle = tempfile.TemporaryFile()  # noqa: SIM115
        try:
            self.process = subprocess.Popen(
                cmd,
                # Not inherited: in a stdio server it is the pipe the MCP messages come through
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=self._log_handle,
            )
            self._wait_until_accepting(self.process)
        except BaseException as start_error:
            close_noting_failure("Stopping mitmdump after the failed start", self.stop, start_error)
            raise

    def _wait_until_accepting(self, process: subprocess.Popen[bytes]) -> None:
        """Wait until mitmdump accepts connections on the port.

        Args:
            process: The mitmdump process just started.

        Raises:
            RuntimeError: If the process exits or the port does not accept
                connections within PROXY_START_TIMEOUT_SEC.
        """
        deadline = time.monotonic() + PROXY_START_TIMEOUT_SEC
        while True:
            exit_code = process.poll()
            if exit_code is not None:
                msg = (
                    f"mitmdump exited with exit code {exit_code} while starting on port {self.port}: {self._read_log()}"
                )
                raise RuntimeError(msg)
            if _port_accepts_connections(self.port):
                logger.info("Proxy is ready on port %s", self.port)
                return
            if time.monotonic() >= deadline:
                msg = (
                    f"mitmdump did not accept connections on port {self.port} within {PROXY_START_TIMEOUT_SEC} seconds"
                )
                raise RuntimeError(msg)
            time.sleep(PROXY_START_POLL_INTERVAL_SEC)

    def _read_log(self) -> str:
        """Return what mitmdump wrote to stderr so far.

        Returns:
            The stderr text, stripped.

        Raises:
            RuntimeError: If the stderr file is not open.
        """
        if self._log_handle is None:
            msg = "mitmdump stderr is not open"
            raise RuntimeError(msg)
        self._log_handle.seek(0)
        # Not decoded strictly: an undecodable byte must not replace the startup failure being reported
        return self._log_handle.read().decode(errors="replace").strip()

    def _close_log_handle(self) -> None:
        """Close the mitmdump log file if it is open."""
        if self._log_handle:
            self._log_handle.close()
            self._log_handle = None

    def stop(self) -> None:
        """Stop mitmproxy process."""
        if self.process:
            self.process.terminate()
            try:
                self.process.wait(timeout=PROXY_STOP_TIMEOUT_SEC)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
            self.process = None
        self._close_log_handle()

    def is_running(self) -> bool:
        """Check if mitmproxy is running.

        Returns:
            True if process is running
        """
        return self.process is not None and self.process.poll() is None

    def exit_report(self) -> str | None:
        """Describe how mitmdump ended, if it ended without stop being called.

        Returns:
            The exit code, mitmdump's stderr and the capture file, which holds
            the traffic up to then; None if mitmdump is running, not started or
            stopped.
        """
        if self.process is None or self.process.poll() is None:
            return None
        return (
            f"mitmdump exited with exit code {self.process.returncode} during the capture: {self._read_log()} "
            f"(traffic after that is not recorded; {self.output_file} holds the traffic before it)"
        )


def _require_not_exited(proxy: ProxyManager) -> None:
    """Raise if mitmdump ended during the capture.

    Args:
        proxy: The capture's proxy.

    Raises:
        RuntimeError: With ProxyManager.exit_report's text.
    """
    exit_report = proxy.exit_report()
    if exit_report is not None:
        raise RuntimeError(exit_report)


class CaptureSession:
    """Manages a traffic capture session with browser.

    Combines ProxyManager with Playwright browser for interactive
    traffic investigation.
    """

    def __init__(self, proxy_port: int = 8080) -> None:
        """Initialize capture session.

        Args:
            proxy_port: Port for the proxy server
        """
        self.proxy = ProxyManager(proxy_port)
        self.proxy_port = proxy_port
        self._playwright: Playwright | None = None
        self._browser: Browser | None = None
        self._context: BrowserContext | None = None
        self._page: Page | None = None

    async def start(
        self,
        output: Path,
        domain_filter: str | None = None,
        restore_session: bool = True,
    ) -> Page:
        """Start capture session with browser.

        Args:
            output: Path to save captured traffic
            domain_filter: Optional domain to filter
            restore_session: Whether to restore saved session cookies. When
                true, the file session's location must be given.

        Returns:
            Playwright Page instance for interaction

        Raises:
            RuntimeError: If restore_session is true and the file session's
                location is not given (require_file_session); nothing is
                started then.
            TimeoutError: If Playwright does not start in time (start_playwright)
        """
        if restore_session:
            require_file_session()

        # Start proxy first; it returns once the proxy accepts connections
        await _run_in_thread(partial(self.proxy.start, output, domain_filter))

        # Start browser with proxy settings
        from playwright.async_api import async_playwright

        self._playwright = await start_playwright(async_playwright().start)
        # Use Playwright's bundled Chromium with certificate bypass flags
        # This avoids certificate trust issues with mitmproxy
        self._browser = await self._playwright.chromium.launch(
            headless=False,
            proxy={"server": f"http://{PROXY_HOST}:{self.proxy_port}"},
            # Given explicitly: Playwright's documentation says that it defaults to false
            chromium_sandbox=os.environ.get(NO_SANDBOX_ENV) != "1",
            args=[
                "--ignore-certificate-errors",  # Bypass all certificate validation
                "--allow-insecure-localhost",  # Allow insecure localhost connections
            ],
        )
        self._context = await self._browser.new_context(
            ignore_https_errors=True,
        )
        self._page = await self._context.new_page()

        # Restore session if available and requested
        if restore_session:
            await self._restore_session()

        return self._page

    async def _restore_session(self) -> bool:
        """Restore saved session cookies to browser context.

        A missing, expired or cookieless saved session is not a failure: the
        capture starts logged out, as when no one has logged in yet.

        Returns:
            True if session was restored, False if there was no valid saved session

        Raises:
            RuntimeError: If the browser context is not started
            KeyringError: If the saved session cannot be read from the keyring
            NoteAPIError: SESSION_CORRUPTED if the saved session cannot be parsed
            playwright.async_api.Error: If the cookies cannot be added to the context
        """
        from note_mcp.auth.session import SessionManager

        if not self._context:
            raise RuntimeError("Session not started")

        saved_session = SessionManager().load()
        if not saved_session or saved_session.is_expired() or not saved_session.cookies:
            logger.info("No valid saved session found - manual login required")
            return False

        logger.info("Restoring saved session cookies...")
        playwright_cookies: list[dict[str, Any]] = [
            {"name": name, "value": value, "domain": ".note.com", "path": "/"}
            for name, value in saved_session.cookies.items()
        ]
        await self._context.add_cookies(playwright_cookies)  # type: ignore[arg-type]
        logger.info(f"Restored {len(playwright_cookies)} cookies for user: {saved_session.username}")
        return True

    async def wait_for_close(self) -> None:
        """Wait until the user has closed every tab.

        Raises:
            RuntimeError: If the session is not started.
            playwright.async_api.Error: If a tab fails while it is open.
        """
        from playwright.async_api import Error as PlaywrightError

        if self._context is None:
            raise RuntimeError("Session not started")
        # Read again after each close: the user may have opened more tabs
        while open_pages := [page for page in self._context.pages if not page.is_closed()]:
            page = open_pages[0]
            try:
                await page.wait_for_event("close", timeout=PAGE_CLOSE_WAIT_TIMEOUT_MS)
            except PlaywrightError:
                # TargetClosedError is not exported by playwright.async_api, so closing is read from the page
                if not page.is_closed():
                    raise

    def stopped_reason(self) -> str | None:
        """Say why the session can no longer capture what the tools do.

        Returns:
            The reason, or None while mitmdump, the browser and the page the
            tools act on are running.
        """
        exit_report = self.proxy.exit_report()
        if exit_report is not None:
            return exit_report
        if self._browser is None or not self._browser.is_connected():
            return "The browser is closed"
        if self._page is None or self._page.is_closed():
            return "The browser tab the tools act on is closed"
        return None

    async def close(self) -> None:
        """Close the browser, stop Playwright and stop the proxy.

        Every step is attempted and every reference is dropped even when a step
        fails, so a failed browser close does not leave mitmdump holding the port.

        Raises:
            Exception: The first failure of the three steps; later failures are
                attached to it as notes.
        """
        browser, playwright = self._browser, self._playwright
        self._browser = None
        self._playwright = None
        self._context = None
        self._page = None

        steps: list[CloseStep] = []
        if browser is not None:
            steps.append(("Closing the browser", browser.close))
        if playwright is not None:
            steps.append(("Stopping Playwright", playwright.stop))
        steps.append(("Stopping the proxy", self._stop_proxy))
        await close_all(steps)

    async def _stop_proxy(self) -> None:
        """Stop the proxy, as a close step for close_all."""
        await _run_in_thread(self.proxy.stop)

    # =========================================================================
    # Browser operation methods for MCP tools
    # =========================================================================

    async def navigate(self, url: str) -> str:
        """Navigate to specified URL.

        Args:
            url: Target URL to navigate to

        Returns:
            Navigation result with page title

        Raises:
            RuntimeError: If session not started
        """
        if not self._page:
            raise RuntimeError("Session not started")
        await self._page.goto(url, wait_until="domcontentloaded")
        title = await self._page.title()
        return f"Navigated to {url}, title: {title}"

    async def click(self, selector: str) -> str:
        """Click element by CSS selector.

        Args:
            selector: CSS selector for target element

        Returns:
            Click result message

        Raises:
            RuntimeError: If session not started
        """
        if not self._page:
            raise RuntimeError("Session not started")
        await self._page.click(selector)
        return f"Clicked {selector}"

    async def type_text(self, selector: str, text: str) -> str:
        """Type text into specified element.

        Args:
            selector: CSS selector for input element
            text: Text to type

        Returns:
            Type result message

        Raises:
            RuntimeError: If session not started
        """
        if not self._page:
            raise RuntimeError("Session not started")
        await self._page.fill(selector, text)
        return f"Typed text into {selector}"

    async def press_key(self, key: str) -> str:
        """Press a key on the element that has focus.

        Args:
            key: Key in Playwright's notation (e.g. ``Enter``, ``Shift+Enter``, ``Backspace``)

        Returns:
            Press result message

        Raises:
            RuntimeError: If session not started
            playwright.async_api.Error: If Playwright does not know the key
        """
        if not self._page:
            raise RuntimeError("Session not started")
        await self._page.keyboard.press(key)
        return f"Pressed {key}"

    async def type_keys(self, text: str) -> str:
        """Type text key by key into the element that has focus.

        Unlike ``type_text`` (``fill``), each character is sent as key events,
        which editors such as ProseMirror handle.

        Args:
            text: Text to type

        Returns:
            Type result message

        Raises:
            RuntimeError: If session not started
        """
        if not self._page:
            raise RuntimeError("Session not started")
        await self._page.keyboard.type(text)
        return f"Typed {len(text)} character(s) key by key"

    async def screenshot(self) -> str:
        """Take screenshot of the visible part of the current page.

        Returns:
            Base64-encoded PNG screenshot

        Raises:
            RuntimeError: If session not started
        """
        if not self._page:
            raise RuntimeError("Session not started")
        screenshot_bytes = await self._page.screenshot()
        return base64.b64encode(screenshot_bytes).decode()

    async def get_page_content(self) -> str:
        """Get current page HTML content.

        Returns:
            Full HTML content of current page

        Raises:
            RuntimeError: If session not started
        """
        if not self._page:
            raise RuntimeError("Session not started")
        return await self._page.content()

    # =========================================================================
    # Traffic analysis methods
    # =========================================================================

    def get_traffic(self, pattern: str | None = None) -> list[dict[str, Any]]:
        """Get captured traffic, one entry per HTTP flow with a response or an error.

        The file is read with mitmproxy's FlowReader, not through mitmdump's
        output, where a response line and an error line look alike (Issue #444).

        Args:
            pattern: Optional regex pattern to filter URLs, searched in the whole URL

        Returns:
            List of traffic entries with method, url (never cut) and status (the
            response's status code, or NO_RESPONSE_STATUS without a response).
            Only the methods of TRAFFIC_METHODS are included.
            Empty only when the capture holds no matching traffic.

        Raises:
            RuntimeError: If the session is not started, mitmdump exited during
                the capture, the capture file is missing or cannot be read to its
                end, a URL is not valid UTF-8, or mitmproxy is not installed
        """
        flow_file = self.proxy.output_file
        if not flow_file:
            raise RuntimeError("Session not started")
        # Not the list up to the exit: what was done after it would look as if it sent nothing
        _require_not_exited(self.proxy)
        if not flow_file.exists():
            # ProxyManager.start creates the file, so a started session always has one
            raise RuntimeError(f"Capture file not found: {flow_file}")

        # Not at the top of the module: mitmproxy is in the dev group, and server.py always imports this module
        try:
            from mitmproxy import http
        except ImportError as e:
            raise RuntimeError("mitmproxy is not installed. Run: uv sync --group dev") from e

        traffic: list[dict[str, Any]] = []
        for flow in read_flows(flow_file):
            if not isinstance(flow, http.HTTPFlow) or flow.request.method not in TRAFFIC_METHODS:
                continue
            if flow.response is not None:
                status = flow.response.status_code
            elif flow.error is not None:
                status = NO_RESPONSE_STATUS
            else:
                continue

            url = flow.request.url
            try:
                url.encode()
            except UnicodeEncodeError as e:
                # Neither the MCP response nor the exported JSON could hold it
                raise RuntimeError(f"A URL in {flow_file} is not valid UTF-8: {url!r}") from e
            if pattern and not re.search(pattern, url):
                continue
            traffic.append({"method": flow.request.method, "url": url, "status": status})

        return traffic

    def analyze_traffic(self, pattern: str, method: str | None = None) -> str:
        """Analyze traffic matching pattern.

        Args:
            pattern: Regex pattern to match URLs
            method: Optional HTTP method filter

        Returns:
            Analysis result as formatted string
        """
        traffic = self.get_traffic(pattern)

        if method:
            traffic = [t for t in traffic if t["method"].upper() == method.upper()]

        if not traffic:
            return f"No traffic matching pattern: {pattern}"

        # Build analysis report
        lines = [f"Traffic Analysis for pattern: {pattern}"]
        if method:
            lines.append(f"  Method filter: {method}")
        lines.append(f"  Total requests: {len(traffic)}")
        lines.append("")

        # Group by URL
        url_counts: dict[str, int] = {}
        for t in traffic:
            url = t["url"]
            url_counts[url] = url_counts.get(url, 0) + 1

        lines.append("Requests by URL:")
        for url, count in sorted(url_counts.items(), key=lambda x: -x[1]):
            lines.append(f"  [{count}x] {url}")

        return "\n".join(lines)

    def export_traffic(self, output_path: str) -> str:
        """Export captured traffic to a JSON file of mode 600.

        Args:
            output_path: Path to output JSON file

        Returns:
            Export result message

        Raises:
            RuntimeError: As get_traffic
            OSError: If the file cannot be written
        """
        traffic = self.get_traffic()
        output = Path(output_path)
        output.parent.mkdir(parents=True, exist_ok=True)

        # URLs may hold tokens, so only the owner may read the file
        with replace_with_private_file(output) as f:
            json.dump(traffic, f, ensure_ascii=False, indent=2)

        return f"Exported {len(traffic)} requests to {output_path}"


def _capture_data_dir() -> Path:
    """Return the directory where capture files are saved.

    Returns:
        Path given by the APP_DATA_DIR environment variable.

    Raises:
        RuntimeError: If APP_DATA_DIR is not set or is empty.
    """
    value = os.environ.get(APP_DATA_DIR_ENV)
    if not value:
        raise RuntimeError(
            f"{APP_DATA_DIR_ENV} が設定されていません。"
            f"キャプチャの保存先のディレクトリを {APP_DATA_DIR_ENV} で指定してください"
        )
    return Path(value)


class CaptureSessionManager:
    """Singleton manager for sharing CaptureSession across MCP tools.

    Ensures only one capture session is active at a time
    and provides thread-safe access.
    """

    _instance: ClassVar[CaptureSession | None] = None
    _lock: ClassVar[asyncio.Lock] = asyncio.Lock()
    _domain: ClassVar[str | None] = None
    _output_file: ClassVar[Path | None] = None

    @classmethod
    async def get_or_create(
        cls,
        domain: str,
        port: int = 8080,
    ) -> CaptureSession:
        """Get the running session if it has the same arguments, or create a new one.

        Args:
            domain: Domain filter for traffic capture
            port: Proxy port number

        Returns:
            Active CaptureSession instance

        Raises:
            RuntimeError: If APP_DATA_DIR is not set or is empty, or if a session
                exists that has another domain or port or is no longer running.
                That session is kept until close is called.
            BaseException: Whatever CaptureSession.start raised, after the
                partly started session is closed. Nothing is kept, so the
                next call creates a new session.
        """
        async with cls._lock:
            if cls._instance is None:
                data_dir = _capture_data_dir()
                data_dir.mkdir(parents=True, exist_ok=True)
                session = CaptureSession(port)
                output_file = data_dir / f"capture_{int(time.time())}.flow"
                try:
                    await session.start(
                        output=output_file,
                        domain_filter=domain,
                        restore_session=True,
                    )
                except BaseException as start_error:
                    # Includes CancelledError: the proxy and browser started so far must not outlive the request
                    await close_all([("Closing the session after the failed start", session.close)], error=start_error)
                    raise
                cls._instance = session
                cls._domain = domain
                cls._output_file = output_file
                return session

            stopped_reason = cls._instance.stopped_reason()
            if stopped_reason is not None:
                raise RuntimeError(
                    f"The existing capture session is not running: {stopped_reason}. "
                    "Call investigator_stop_capture, then start again."
                )
            if (domain, port) != (cls._domain, cls._instance.proxy_port):
                raise RuntimeError(
                    "A capture session is already running for "
                    f"domain: {cls._domain}, port: {cls._instance.proxy_port}. "
                    "Call investigator_stop_capture before starting another one."
                )
            return cls._instance

    @classmethod
    async def get_active_session(cls) -> CaptureSession | None:
        """Get active session if exists (thread-safe).

        Returns:
            Active CaptureSession instance or None if no session is active
        """
        async with cls._lock:
            return cls._instance

    @classmethod
    async def close(cls) -> None:
        """Close active session if exists.

        The session is forgotten even when its close raises, and the
        exception is propagated; a half-closed session is never reused.
        """
        async with cls._lock:
            if cls._instance:
                try:
                    await cls._instance.close()
                finally:
                    cls._instance = None
                    cls._domain = None
                    cls._output_file = None

    @classmethod
    def get_status(cls) -> dict[str, Any]:
        """Get current session status.

        Returns:
            Status dict with active flag, domain, and output file
        """
        if cls._instance is None:
            return {"active": False}

        return {
            "active": True,
            "domain": cls._domain,
            "output_file": str(cls._output_file) if cls._output_file else None,
            "proxy_running": cls._instance.proxy.is_running(),
        }


async def run_capture_session(
    output: Path,
    initial_url: str = "https://note.com",
    proxy_port: int = 8080,
    domain_filter: str | None = None,
    restore_session: bool = True,
) -> None:
    """Run an interactive capture session.

    Starts proxy and browser, navigates to initial URL,
    then waits for user to close every tab.

    Args:
        output: Path to save captured traffic
        initial_url: URL to navigate to initially
        proxy_port: Port for proxy server
        domain_filter: Optional domain to filter traffic
        restore_session: Whether to restore saved session cookies

    Raises:
        RuntimeError: If mitmdump exited before the tabs were closed, or if the
            session cannot be started.
    """
    session = CaptureSession(proxy_port)

    try:
        page = await session.start(output, domain_filter, restore_session)

        from playwright.async_api import Error as PlaywrightError

        # The browser stays open after a failed automatic navigation: the user sees the page and navigates by hand
        try:
            await page.goto(initial_url, timeout=PAGE_NAVIGATION_TIMEOUT_MS, wait_until="domcontentloaded")
        except PlaywrightError as nav_error:
            logger.warning("Auto-navigation failed: %s", nav_error)
            logger.info("Please navigate manually in the browser")

        await session.wait_for_close()

        # Before the close, which ends mitmdump itself
        _require_not_exited(session.proxy)
    except BaseException as capture_error:
        # Includes the cancellation of Ctrl-C and SIGTERM, which a close failure must not replace
        await close_all([("Closing the capture session", session.close)], error=capture_error)
        raise
    await session.close()
