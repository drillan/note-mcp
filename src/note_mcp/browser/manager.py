"""Browser manager for Playwright automation.

Provides singleton browser instance management with page reuse.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, ClassVar

from playwright.async_api import Page, async_playwright

from note_mcp.utils.cleanup import CloseStep, close_all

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
