"""Browser manager for Playwright automation.

Provides singleton browser instance management with page reuse.
"""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, ClassVar

from playwright.async_api import Page, async_playwright

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from playwright.async_api import Browser, BrowserContext, Playwright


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
    """

    _instance: ClassVar[BrowserManager | None] = None
    _playwright: Playwright | None = None
    _browser: Browser | None = None
    _context: BrowserContext | None = None
    _page: Page | None = None
    _lock: asyncio.Lock | None = None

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

        try:
            if browser is not None:
                await browser.close()
        except Exception as close_error:
            await _stop_after_failure(playwright, close_error)
            raise
        if playwright is not None:
            await playwright.stop()

    async def _ensure_browser(self, headless: bool | None = None) -> None:
        """Ensure browser is started.

        Args:
            headless: If True, run in headless mode. If False, show browser window.
                     If None, use the default from config (NOTE_MCP_TEST_HEADLESS env var).
        """
        if self._playwright is None:
            self.__class__._playwright = await async_playwright().start()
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
            self.__class__._page = await context.new_page()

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
        """
        if self._lock is None:
            self.__class__._lock = asyncio.Lock()
        lock = self._lock
        assert lock is not None

        async with lock:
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


async def close_browser_after_failure(manager: BrowserManager, error: BaseException) -> None:
    """Close the browser after error was raised, keeping error as the exception to raise.

    Args:
        manager: The browser manager to close.
        error: The exception the caller is about to re-raise.
    """
    try:
        await manager.close()
    except Exception as close_error:
        # Not raised in place of error: the caller needs why its operation failed, so the close failure is attached
        logger.exception("Failed to close the browser after an error")
        error.add_note(f"Closing the browser also failed: {type(close_error).__name__}: {close_error}")


async def _stop_after_failure(playwright: Playwright | None, error: BaseException) -> None:
    """Stop Playwright after closing the browser failed, keeping error as the exception to raise.

    Args:
        playwright: The Playwright instance to stop, if one was started.
        error: The browser close failure the caller is about to re-raise.
    """
    if playwright is None:
        return
    try:
        await playwright.stop()
    except Exception as stop_error:
        # Not raised in place of error: the browser failure happened first
        logger.exception("Stopping Playwright also failed after closing the browser failed")
        error.add_note(f"Stopping Playwright also failed: {type(stop_error).__name__}: {stop_error}")
