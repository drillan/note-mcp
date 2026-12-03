"""show_preview fails without showing the preview token, and fails for an error page (Issue #476).

The browser page is a fake; no browser is started and nothing is sent to note.com.
"""

from __future__ import annotations

import traceback
from collections.abc import Generator
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from playwright.async_api import Error as PlaywrightError
from playwright.async_api import TimeoutError as PlaywrightTimeoutError

from note_mcp.browser.preview import show_preview
from note_mcp.models import ErrorCode, NoteAPIError, Session

_TOKEN = "a1b2c3d4e5f607081920304050600a0b"
_KEY = "n1234567890ab"
_PAGE_URL = f"https://note.com/preview/{_KEY}"
_FULL_URL = f"{_PAGE_URL}?prev_access_key={_TOKEN}"
_SESSION = Session(cookies={"_note_session_v5": "s"}, user_id="1", username="u", created_at=1)


@pytest.fixture
def page() -> Generator[MagicMock]:
    """The page the preview opens, answering 200 unless a test changes it."""
    page = MagicMock()
    page.context.add_cookies = AsyncMock()
    page.goto = AsyncMock(return_value=MagicMock(ok=True, status=200))
    page.wait_for_load_state = AsyncMock()
    manager = MagicMock()
    manager.get_page = AsyncMock(return_value=page)
    with (
        patch("note_mcp.browser.preview.get_preview_access_token", AsyncMock(return_value=_TOKEN)),
        patch("note_mcp.browser.preview.BrowserManager.get_instance", return_value=manager),
    ):
        yield page


def _assert_token_hidden(error: BaseException) -> None:
    # What the log shows, then what is still reachable through a suppressed context
    assert _TOKEN not in "".join(traceback.format_exception(error))
    current: BaseException | None = error
    while current is not None:
        assert _TOKEN not in repr(current)
        current = current.__cause__ or current.__context__


class TestTokenIsNotShown:
    @pytest.mark.asyncio
    async def test_failed_navigation(self, page: MagicMock) -> None:
        page.goto.side_effect = PlaywrightError(
            f'Page.goto: net::ERR_FAILED at {_FULL_URL}#top\nCall log:\n  - navigating to "{_FULL_URL}", waiting until'
        )

        with pytest.raises(RuntimeError) as exc_info:
            await show_preview(_SESSION, _KEY)

        assert str(exc_info.value) == (
            f"Browser navigation failed: Page.goto: net::ERR_FAILED at {_PAGE_URL}\n"
            f'Call log:\n  - navigating to "{_PAGE_URL}", waiting until'
        )
        _assert_token_hidden(exc_info.value)

    @pytest.mark.asyncio
    @pytest.mark.parametrize("step", ["goto", "wait_for_load_state"])
    async def test_timeout(self, page: MagicMock, step: str) -> None:
        getattr(page, step).side_effect = PlaywrightTimeoutError(
            f'Page.goto: Timeout 30000ms exceeded.\nCall log:\n  - navigating to "{_FULL_URL}", waiting until'
        )

        with pytest.raises(RuntimeError) as exc_info:
            await show_preview(_SESSION, _KEY)

        assert str(exc_info.value) == f"Preview page load timed out: {_PAGE_URL}"
        _assert_token_hidden(exc_info.value)


class TestErrorPage:
    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("status", "code"),
        [(401, ErrorCode.NOT_AUTHENTICATED), (404, ErrorCode.API_ERROR), (500, ErrorCode.API_ERROR)],
    )
    async def test_http_error_is_not_a_shown_preview(self, page: MagicMock, status: int, code: ErrorCode) -> None:
        page.goto.return_value = MagicMock(ok=False, status=status)

        with pytest.raises(NoteAPIError) as exc_info:
            await show_preview(_SESSION, _KEY)

        assert exc_info.value.code is code
        assert exc_info.value.message == f"プレビューのページを表示できませんでした（HTTP {status}）。記事キー: {_KEY}"
        _assert_token_hidden(exc_info.value)

    @pytest.mark.asyncio
    async def test_navigation_without_a_response_is_not_a_shown_preview(self, page: MagicMock) -> None:
        page.goto.return_value = None

        with pytest.raises(RuntimeError, match="no response"):
            await show_preview(_SESSION, _KEY)
