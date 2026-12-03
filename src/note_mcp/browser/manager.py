"""Browser manager for Playwright automation.

Provides singleton browser instance management with page reuse.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Generator
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any, ClassVar

import anyio
from playwright.async_api import Page, async_playwright

from note_mcp.models import ErrorCode, NoteAPIError
from note_mcp.utils.cleanup import CloseStep, close_all

if TYPE_CHECKING:
    from playwright.async_api import Browser, BrowserContext, Playwright


# Limit of starting Playwright's driver, since a cancellation does not end it. Chosen here, not
# measured: Playwright has no limit for this step (its 3 minutes are for launching a browser)
PLAYWRIGHT_START_TIMEOUT_SEC = 30.0


async def start_playwright(start: Callable[[], Awaitable[Playwright]]) -> Playwright:
    """Start Playwright, shielded from the cancellation of the caller's scope.

    Cut in the middle, the driver would run on with nothing left to stop it. A cancellation is
    raised by the caller's next await, when the returned object can stop the driver.

    Args:
        start: The start method of async_playwright()

    Returns:
        The started Playwright; the caller must keep it before its next await

    Raises:
        TimeoutError: If Playwright does not start within PLAYWRIGHT_START_TIMEOUT_SEC; its
            driver process may remain then
    """
    with anyio.move_on_after(PLAYWRIGHT_START_TIMEOUT_SEC, shield=True):
        return await start()
    raise TimeoutError(f"Playwright did not start within {PLAYWRIGHT_START_TIMEOUT_SEC} seconds")


def _login_in_progress_error() -> NoteAPIError:
    return NoteAPIError(
        code=ErrorCode.LOGIN_IN_PROGRESS,
        message="ログイン中のため、実行できません。ログインが終わってから、もう一度実行してください。",
    )


class BrowserManager:
    """Manages Playwright browser instance as singleton.

    Provides page reuse. The owner closes the browser with close(): the MCP
    server does it when its lifespan ends (note_mcp.server.close_resources_on_exit).
    Uses asyncio.Lock for thread-safe access.

    Class Attributes:
        _instance: Singleton instance
        _browser: Playwright Browser instance
        _context: Browser context
        _page: Reusable page instance
        _lock: Async lock for thread-safe access
        _login_task: The task logging in, which has the browser to itself
        _page_crashed: Whether the reusable page has crashed; Playwright does not call it closed
    """

    _instance: ClassVar[BrowserManager | None] = None
    _playwright: Playwright | None = None
    _browser: Browser | None = None
    _context: BrowserContext | None = None
    _page: Page | None = None
    _lock: asyncio.Lock | None = None
    _login_task: asyncio.Task[Any] | None = None
    _page_crashed: bool = False

    def __init__(self) -> None:
        """Initialize browser manager.

        Should not be called directly. Use get_instance() instead.
        """
        pass

    @classmethod
    def get_instance(cls) -> BrowserManager:
        """Get singleton instance of BrowserManager.

        Returns:
            BrowserManager singleton instance
        """
        if cls._instance is None:
            cls._instance = cls()
            cls._lock = asyncio.Lock()
        return cls._instance

    @classmethod
    @contextmanager
    def reserved_for_login(cls) -> Generator[None]:
        """Keep the browser for the login of the current task.

        Until the block ends, get_page() of any other task and a second login are refused. They
        do not wait for the login, which may take minutes. close() is not refused, because the
        server closes the browser when it stops.

        Raises:
            NoteAPIError: LOGIN_IN_PROGRESS if a login has the browser already
        """
        if cls._login_task is not None:
            raise _login_in_progress_error()
        cls._login_task = asyncio.current_task()
        try:
            yield
        finally:
            cls._login_task = None

    @classmethod
    def require_no_login(cls) -> None:
        """Raise if another task is logging in.

        Raises:
            NoteAPIError: LOGIN_IN_PROGRESS if so
        """
        if cls._login_task is not None and cls._login_task is not asyncio.current_task():
            raise _login_in_progress_error()

    @classmethod
    def _on_page_crash(cls, page: Page) -> None:
        # The notice of a page replaced meanwhile says nothing about the current one
        if page is cls._page:
            cls._page_crashed = True

    @classmethod
    async def _async_cleanup(cls) -> None:
        """Close the browser and stop Playwright, raising the first failure.

        Both steps are attempted and every reference is dropped even when a step
        fails, so the next get_page() launches a new browser instead of reusing a
        half-closed one.

        Raises:
            Exception: The first failure of browser.close() or playwright.stop();
                a failure of the second step is attached to it as a note.
        """
        browser, playwright = cls._browser, cls._playwright
        cls._browser = None
        cls._playwright = None
        cls._context = None
        cls._page = None
        cls._page_crashed = False

        steps: list[CloseStep] = []
        if browser is not None:
            steps.append(("Closing the browser", browser.close))
        if playwright is not None:
            steps.append(("Stopping Playwright", playwright.stop))
        await close_all(steps)

    async def _ensure_browser(self, headless: bool | None = None) -> None:
        """Ensure browser is started.

        Args:
            headless: If True, run in headless mode. If False, show browser window.
                     If None, use the default from config (NOTE_MCP_TEST_HEADLESS env var).

        Raises:
            TimeoutError: If Playwright does not start within PLAYWRIGHT_START_TIMEOUT_SEC
        """
        if self._playwright is None:
            self.__class__._playwright = await start_playwright(async_playwright().start)
        playwright = self._playwright
        assert playwright is not None

        if self._browser is None:
            if headless is None:
                from note_mcp.browser.config import get_headless_mode

                headless = get_headless_mode()
            self.__class__._browser = await playwright.chromium.launch(headless=headless)
        browser = self._browser
        assert browser is not None

        if self._context is None:
            self.__class__._context = await browser.new_context()
        context = self._context
        assert context is not None

        if self._page is None or self._page.is_closed():
            page = await context.new_page()
            page.on("crash", self._on_page_crash)
            self.__class__._page = page

    async def get_page(self, headless: bool | None = None) -> Page:
        """Get a browser page, creating if necessary.

        Reuses existing page if available and not closed.
        Uses lock for thread-safe access.

        Args:
            headless: If True, run in headless mode. If False, show browser window.
                     If None, use the default from config (NOTE_MCP_TEST_HEADLESS env var).

                     IMPORTANT: This parameter is only used when launching a NEW browser.
                     If a browser already exists, this parameter is SILENTLY IGNORED.
                     Call close() first if you need to change the headless mode.

        Returns:
            Playwright Page instance

        Raises:
            NoteAPIError: LOGIN_IN_PROGRESS if another task is logging in
            Exception: If what is left of a crashed browser cannot be closed; the next call
                launches a new browser (see _async_cleanup)
        """
        if self._lock is None:
            self.__class__._lock = asyncio.Lock()
        lock = self._lock
        assert lock is not None

        async with lock:
            # Checked with the lock held: a preview waiting for it could otherwise open the browser the login gets
            self.require_no_login()

            # A crashed browser opens no page any more, so it is dropped with its context. After a crash
            # of the page only, it is replaced as well, so that the crashed page is not left open in it
            if self._browser is not None and (self._page_crashed or not self._browser.is_connected()):
                await self._async_cleanup()

            # Check if existing page is still valid
            if self._page is not None and not self._page.is_closed():
                return self._page

            # Create new browser/page if needed
            await self._ensure_browser(headless=headless)
            assert self._page is not None
            return self._page

    async def close(self) -> None:
        """Close browser and cleanup resources.

        Raises:
            Exception: If closing the browser or stopping Playwright fails; the
                references are dropped anyway (see _async_cleanup).
        """
        if self._lock is None:
            self.__class__._lock = asyncio.Lock()
        lock = self._lock
        assert lock is not None

        async with lock:
            await self._async_cleanup()
