"""A crashed browser is replaced, and a login in progress keeps the browser to itself (Issue #476).

Playwright is a fake; no browser is started and nothing is sent to note.com.
"""

from __future__ import annotations

import asyncio
from collections.abc import Generator
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from playwright.async_api import Error as PlaywrightError

from note_mcp.api.responses import CurrentUser
from note_mcp.auth.browser import login_with_browser
from note_mcp.browser.manager import BrowserManager
from note_mcp.browser.preview import show_preview
from note_mcp.models import ErrorCode, NoteAPIError, Session
from note_mcp.server import note_logout
from tests.tool_error import tool_error

# The same for the preview, the second login and the logout, which uses no browser
_LOGIN_IN_PROGRESS = "ログイン中のため、実行できません。ログインが終わってから、もう一度実行してください。"

_SESSION = Session(cookies={"_note_session_v5": "s"}, user_id="1", username="u", created_at=1)


class _Chromium:
    """Launches browsers that can crash, as Playwright reports it."""

    def __init__(self) -> None:
        self.browsers: list[MagicMock] = []
        self.pages: list[MagicMock] = []
        self.wait_for_url = AsyncMock()

    async def launch(self, **_: object) -> MagicMock:
        page = MagicMock()
        page.url = "https://note.com/login"
        page.is_closed.return_value = False
        page.goto = AsyncMock(return_value=MagicMock(ok=True, status=200))
        page.wait_for_load_state = AsyncMock()
        page.wait_for_url = self.wait_for_url
        page.context.add_cookies = AsyncMock()
        page.context.cookies = AsyncMock(
            return_value=[{"name": "_note_session_v5", "value": "s", "domain": ".note.com"}]
        )
        browser = MagicMock()
        browser.is_connected.return_value = True
        browser.close = AsyncMock()
        browser.new_context = AsyncMock(return_value=MagicMock(new_page=AsyncMock(return_value=page)))
        self.browsers.append(browser)
        self.pages.append(page)
        return browser

    def crash_page(self, index: int) -> None:
        """Crash a page as Playwright reports it: an event, with the page still open."""
        page = self.pages[index]
        page.goto.side_effect = PlaywrightError("Page.goto: Page crashed")
        for event, handler in (call.args for call in page.on.call_args_list):
            if event == "crash":
                handler(page)

    def crash(self) -> None:
        self.browsers[-1].is_connected.return_value = False
        self.pages[-1].is_closed.return_value = True
        context = self.browsers[-1].new_context.return_value
        context.new_page.side_effect = PlaywrightError("Target page, context or browser has been closed")


@pytest.fixture
def chromium() -> Generator[_Chromium]:
    def reset() -> None:
        BrowserManager._instance = None
        BrowserManager._playwright = None
        BrowserManager._browser = None
        BrowserManager._context = None
        BrowserManager._page = None
        BrowserManager._lock = None
        BrowserManager._login_task = None
        BrowserManager._page_crashed = False

    reset()
    launcher = _Chromium()
    session_manager = MagicMock()
    session_manager.load.return_value = None

    async def start() -> MagicMock:
        playwright = MagicMock()
        playwright.chromium.launch = launcher.launch
        playwright.stop = AsyncMock()
        return playwright

    with (
        patch("note_mcp.browser.manager.async_playwright") as async_playwright,
        patch("note_mcp.browser.preview.get_preview_access_token", AsyncMock(return_value="t")),
        patch("note_mcp.auth.browser.SessionManager", return_value=session_manager),
        patch("note_mcp.auth.browser.get_current_user", AsyncMock(return_value=CurrentUser(id=1, urlname="u"))),
    ):
        async_playwright.return_value.start = start
        yield launcher
    reset()


class TestCrashedBrowser:
    @pytest.mark.asyncio
    async def test_preview_after_a_crash_opens_a_new_browser(self, chromium: _Chromium) -> None:
        await show_preview(_SESSION, "n1")
        chromium.crash()

        await show_preview(_SESSION, "n2")

        assert len(chromium.browsers) == 2
        assert "n2" in chromium.pages[1].goto.await_args.args[0]

    @pytest.mark.asyncio
    async def test_crash_seen_before_the_page_is_closed(self, chromium: _Chromium) -> None:
        await show_preview(_SESSION, "n1")
        chromium.crash()
        chromium.pages[0].is_closed.return_value = False

        await show_preview(_SESSION, "n2")

        assert len(chromium.browsers) == 2

    @pytest.mark.asyncio
    async def test_preview_after_only_the_page_crashed_opens_a_new_browser(self, chromium: _Chromium) -> None:
        """A crashed page is neither closed nor disconnected, but every navigation on it fails."""
        await show_preview(_SESSION, "n1")
        chromium.crash_page(0)

        await show_preview(_SESSION, "n2")

        assert "n2" in chromium.pages[1].goto.await_args.args[0]
        chromium.browsers[0].close.assert_awaited_once()

        # The notice was for the first page only
        await show_preview(_SESSION, "n3")
        assert len(chromium.browsers) == 2

    @pytest.mark.asyncio
    async def test_crash_of_a_replaced_page_is_ignored(self, chromium: _Chromium) -> None:
        await show_preview(_SESSION, "n1")
        await BrowserManager.get_instance().close()
        await show_preview(_SESSION, "n2")
        chromium.crash_page(0)

        await show_preview(_SESSION, "n3")

        assert len(chromium.browsers) == 2

    @pytest.mark.asyncio
    async def test_connected_browser_is_reused(self, chromium: _Chromium) -> None:
        await show_preview(_SESSION, "n1")
        await show_preview(_SESSION, "n2")

        assert len(chromium.browsers) == 1


class TestLoginInProgress:
    @staticmethod
    async def _start_login(chromium: _Chromium) -> tuple[asyncio.Task[Session], asyncio.Event]:
        """Start a login that waits for the user until the returned event is set."""
        done = asyncio.Event()
        waiting = asyncio.Event()

        async def wait_for_url(*_: object, **__: object) -> None:
            waiting.set()
            await done.wait()

        chromium.wait_for_url.side_effect = wait_for_url
        task = asyncio.create_task(login_with_browser(timeout=300))
        async with asyncio.timeout(5):
            await waiting.wait()
        return task, done

    @pytest.mark.asyncio
    async def test_preview_is_refused_and_the_login_goes_on(self, chromium: _Chromium) -> None:
        login, done = await self._start_login(chromium)

        with pytest.raises(NoteAPIError) as exc_info:
            await show_preview(_SESSION, "n1")

        assert exc_info.value.code is ErrorCode.LOGIN_IN_PROGRESS
        assert exc_info.value.message == _LOGIN_IN_PROGRESS
        chromium.pages[0].context.add_cookies.assert_not_awaited()
        done.set()
        assert (await login).username == "u"

    @pytest.mark.asyncio
    async def test_second_login_is_refused_and_the_first_goes_on(self, chromium: _Chromium) -> None:
        login, done = await self._start_login(chromium)

        with pytest.raises(NoteAPIError) as exc_info:
            # Not refused, it would wait for the user too
            async with asyncio.timeout(5):
                await login_with_browser(timeout=300)

        assert exc_info.value.code is ErrorCode.LOGIN_IN_PROGRESS
        assert exc_info.value.message == _LOGIN_IN_PROGRESS
        chromium.browsers[0].close.assert_not_awaited()
        done.set()
        assert (await login).username == "u"

    @pytest.mark.asyncio
    async def test_logout_is_refused_and_deletes_nothing(self, chromium: _Chromium) -> None:
        """Logged out meanwhile, the login would save a session right after."""
        login, done = await self._start_login(chromium)

        with patch("note_mcp.server._session_manager") as manager:
            result = await tool_error(note_logout())

            assert result == f"エラー [login_in_progress]: {_LOGIN_IN_PROGRESS}"
            manager.clear.assert_not_called()

            done.set()
            await login
            assert await note_logout() == "ログアウトしました。"
            manager.clear.assert_called_once()

    @pytest.mark.asyncio
    async def test_preview_works_after_a_failed_login(self, chromium: _Chromium) -> None:
        login, _ = await self._start_login(chromium)
        login.cancel()
        with pytest.raises(asyncio.CancelledError):
            await login

        await show_preview(_SESSION, "n1")

        assert "n1" in chromium.pages[1].goto.await_args.args[0]
