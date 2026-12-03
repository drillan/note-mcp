"""Unit tests for auth/browser.py.

Tests for Article 6 compliance in browser-based authentication.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import httpx2
import pytest

from note_mcp.api.responses import CurrentUser
from note_mcp.models import NoteAPIError, Session
from tests.fixtures import load_note_response


class TestLoginArticle6Compliance:
    """Tests for Article 6 compliance in login function.

    Article 6 (Data Accuracy Mandate) requires:
    - No placeholder values like "unknown"
    - Missing required data must raise an error
    """

    def test_no_unknown_placeholder_in_source_code(self) -> None:
        """Verify that 'unknown' placeholder is not used in browser.py.

        Article 6: Placeholder values violate data accuracy requirements.
        This test ensures the code doesn't fall back to 'unknown' for user info.
        """
        from pathlib import Path

        browser_py = Path(__file__).parent.parent.parent / "src" / "note_mcp" / "auth" / "browser.py"
        content = browser_py.read_text()

        # Check that "unknown" placeholder pattern is not present
        # The old pattern was: user_id = "unknown" / username = "unknown"
        assert 'user_id = "unknown"' not in content, "Article 6 violation: 'user_id = \"unknown\"' placeholder found"
        assert 'username = "unknown"' not in content, "Article 6 violation: 'username = \"unknown\"' placeholder found"


class TestLoginWithCorruptedSession:
    """壊れたセッションでログインは止まり、復旧の手順を示す（Issue #282、FR-009）."""

    @pytest.mark.asyncio
    async def test_login_raises_session_corrupted(self) -> None:
        from unittest.mock import AsyncMock, MagicMock, patch

        from note_mcp.auth.browser import login_with_browser
        from note_mcp.models import ErrorCode, NoteAPIError

        error = NoteAPIError(code=ErrorCode.SESSION_CORRUPTED, message="壊れています。note_logout で削除してください")
        browser_manager = MagicMock()
        browser_manager.close = AsyncMock()
        browser_manager.get_page = AsyncMock(return_value=MagicMock())
        session_manager = MagicMock()
        session_manager.load.side_effect = error

        with (
            patch("note_mcp.auth.browser.BrowserManager.get_instance", return_value=browser_manager),
            patch("note_mcp.auth.browser.SessionManager", return_value=session_manager),
            pytest.raises(NoteAPIError) as exc_info,
        ):
            await login_with_browser(timeout=1)

        assert exc_info.value.code is ErrorCode.SESSION_CORRUPTED


def _json_response(status: int, body: object) -> httpx2.Response:
    return httpx2.Response(status, content=json.dumps(body).encode(), headers={"Content-Type": "application/json"})


class TestGetCurrentUser:
    """Login reads the user from GET /api/v1/current_user only (data-model.md, Article 6 #8)."""

    @staticmethod
    def _recorded() -> dict[str, Any]:
        return load_note_response("current_user.json")

    @pytest.mark.asyncio
    async def test_reads_id_and_urlname_from_current_user(self) -> None:
        from note_mcp.auth.browser import get_current_user

        body = self._recorded()
        mock_get = AsyncMock(return_value=_json_response(200, body))
        with patch.object(httpx2.AsyncClient, "get", mock_get):
            user = await get_current_user({"_note_session_v5": "s"}, xsrf_token="x")

        assert user.id == body["data"]["id"]
        assert user.urlname == body["data"]["urlname"]
        mock_get.assert_awaited_once()
        assert mock_get.await_args is not None
        assert mock_get.await_args.args[0] == "https://note.com/api/v1/current_user"

    @pytest.mark.asyncio
    @pytest.mark.parametrize("missing", ["id", "urlname"])
    async def test_missing_field_raises(self, missing: str) -> None:
        from note_mcp.auth.browser import get_current_user

        body = self._recorded()
        del body["data"][missing]
        with (
            patch.object(httpx2.AsyncClient, "get", AsyncMock(return_value=_json_response(200, body))),
            pytest.raises(NoteAPIError) as exc_info,
        ):
            await get_current_user({"_note_session_v5": "s"})

        assert f"data.{missing}" in exc_info.value.message

    @pytest.mark.asyncio
    async def test_not_logged_in_error_is_reported(self) -> None:
        from note_mcp.auth.browser import get_current_user

        body = load_note_response("current_user_unauthenticated.json")
        with (
            patch.object(httpx2.AsyncClient, "get", AsyncMock(return_value=_json_response(200, body))),
            pytest.raises(NoteAPIError) as exc_info,
        ):
            await get_current_user({"_note_session_v5": "s"})

        assert "ユーザーが見つかりません" in exc_info.value.message

    @pytest.mark.asyncio
    async def test_http_error_raises(self) -> None:
        from note_mcp.auth.browser import get_current_user

        with (
            patch.object(httpx2.AsyncClient, "get", AsyncMock(return_value=_json_response(500, {}))),
            pytest.raises(NoteAPIError) as exc_info,
        ):
            await get_current_user({"_note_session_v5": "s"})

        assert exc_info.value.details["status_code"] == 500

    def test_no_other_user_info_methods_remain(self) -> None:
        browser_py = Path(__file__).parent.parent.parent / "src" / "note_mcp" / "auth" / "browser.py"
        content = browser_py.read_text(encoding="utf-8")

        for removed in ("get_user_from_browser", "/api/v1/stats/pv", "/api/v2/self", "except Exception"):
            assert removed not in content


# Values that must never reach a log record (Issue #344)
_EMAIL = "dev-344@example.com"
_PASSWORD = "pw-344-must-not-be-logged"
_SESSION_VALUE = "session-344-must-not-be-logged"
_XSRF_VALUE = "xsrf-344-must-not-be-logged"
_QUERY_VALUE = "code-344-must-not-be-logged"
_LOGGED_IN_USER = CurrentUser(id=344, urlname="user344")


def _login_page() -> MagicMock:
    """A page whose URLs carry a query, going through automatic login."""
    page = MagicMock()
    page.url = ""

    async def goto(url: str, **_: object) -> None:
        page.url = f"{url}?code={_QUERY_VALUE}"

    async def wait_for_load_state(*_: object, **__: object) -> None:
        page.url = f"https://note.com/?code={_QUERY_VALUE}"

    def locator(_selector: str) -> MagicMock:
        found = MagicMock()
        found.wait_for = AsyncMock()
        found.fill = AsyncMock()
        found.click = AsyncMock()
        found.count = AsyncMock(return_value=0)
        return found

    page.goto = AsyncMock(side_effect=goto)
    page.wait_for_load_state = AsyncMock(side_effect=wait_for_load_state)
    page.wait_for_url = AsyncMock()
    page.locator = MagicMock(side_effect=locator)
    page.context.add_cookies = AsyncMock()
    page.context.cookies = AsyncMock(
        return_value=[
            {"name": "_note_session_v5", "value": _SESSION_VALUE, "domain": ".note.com"},
            {"name": "XSRF-TOKEN", "value": _XSRF_VALUE, "domain": ".note.com"},
        ]
    )
    return page


async def _login_with_credentials() -> None:
    from note_mcp.auth.browser import login_with_browser

    browser_manager = MagicMock()
    browser_manager.close = AsyncMock()
    browser_manager.get_page = AsyncMock(return_value=_login_page())
    session_manager = MagicMock()
    session_manager.load.return_value = None

    with (
        patch("note_mcp.auth.browser.BrowserManager.get_instance", return_value=browser_manager),
        patch("note_mcp.auth.browser.SessionManager", return_value=session_manager),
        patch("note_mcp.auth.browser.get_current_user", AsyncMock(return_value=_LOGGED_IN_USER)),
        patch("asyncio.sleep", AsyncMock()),
    ):
        await login_with_browser(timeout=1, credentials=(_EMAIL, _PASSWORD))


class TestLoginLogging:
    """ログインはログの設定を変えず、認証に関わる値をログに出さない（Issue #344）."""

    @pytest.mark.asyncio
    async def test_root_logger_is_left_unconfigured(self, monkeypatch: pytest.MonkeyPatch) -> None:
        root = logging.getLogger()
        # pytest attaches its own handlers to the root logger, which would make basicConfig a no-op
        saved_handlers = root.handlers[:]
        saved_level = root.level
        opened_files: list[object] = []

        def file_handler(*args: object, **_: object) -> logging.Handler:
            opened_files.append(args)
            return logging.NullHandler()

        monkeypatch.setattr(logging, "FileHandler", file_handler)
        for handler in saved_handlers:
            root.removeHandler(handler)
        try:
            await _login_with_credentials()
            handlers_after = root.handlers[:]
            level_after = root.level
        finally:
            for handler in root.handlers[:]:
                root.removeHandler(handler)
            for handler in saved_handlers:
                root.addHandler(handler)
            root.setLevel(saved_level)

        assert handlers_after == []
        assert level_after == saved_level
        assert opened_files == []

    @pytest.mark.asyncio
    async def test_no_credential_reaches_the_log(self, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level(logging.DEBUG)

        await _login_with_credentials()

        for secret in (_EMAIL, _PASSWORD, _SESSION_VALUE, _XSRF_VALUE, _QUERY_VALUE):
            assert secret not in caplog.text
        # Cookie names, URL paths and the public user name stay for investigating a login
        assert "_note_session_v5" in caplog.text
        assert "https://note.com/settings/account" in caplog.text
        assert "user344" in caplog.text


class TestLoginClosesBrowser:
    """ログインは成功しても失敗しても、終わりにブラウザを閉じる（Issue #343）."""

    @staticmethod
    def _browser_manager(page: MagicMock, events: list[str]) -> MagicMock:
        async def close() -> None:
            events.append("close")

        async def get_page(headless: bool | None = None) -> MagicMock:
            events.append("get_page")
            return page

        manager = MagicMock()
        manager.close = AsyncMock(side_effect=close)
        manager.get_page = AsyncMock(side_effect=get_page)
        return manager

    @staticmethod
    async def _login(
        page: MagicMock,
        events: list[str],
        *,
        credentials: tuple[str, str] | None,
        get_current_user: AsyncMock,
    ) -> None:
        from note_mcp.auth.browser import login_with_browser

        session_manager = MagicMock()
        session_manager.load.return_value = None
        with (
            patch(
                "note_mcp.auth.browser.BrowserManager.get_instance",
                return_value=TestLoginClosesBrowser._browser_manager(page, events),
            ),
            patch("note_mcp.auth.browser.SessionManager", return_value=session_manager),
            patch("note_mcp.auth.browser.get_current_user", get_current_user),
            patch("asyncio.sleep", AsyncMock()),
        ):
            await login_with_browser(timeout=1, credentials=credentials)

    @pytest.mark.asyncio
    async def test_closes_after_the_last_page_operation_on_success(self) -> None:
        events: list[str] = []
        page = _login_page()
        cookies: list[dict[str, str]] = page.context.cookies.return_value

        async def record_cookies() -> list[dict[str, str]]:
            events.append("cookies")
            return cookies

        page.context.cookies = AsyncMock(side_effect=record_cookies)

        await self._login(
            page, events, credentials=(_EMAIL, _PASSWORD), get_current_user=AsyncMock(return_value=_LOGGED_IN_USER)
        )

        assert events == ["close", "get_page", "cookies", "close"]

    @pytest.mark.asyncio
    async def test_closes_when_manual_login_times_out(self) -> None:
        from playwright.async_api import TimeoutError as PlaywrightTimeout

        events: list[str] = []
        page = MagicMock()
        page.url = "https://note.com/login"
        page.goto = AsyncMock()
        page.wait_for_url = AsyncMock(side_effect=PlaywrightTimeout("timed out"))

        with pytest.raises(TimeoutError, match="Login not completed within 1 seconds"):
            await self._login(page, events, credentials=None, get_current_user=AsyncMock())

        assert events == ["close", "get_page", "close"]

    @pytest.mark.asyncio
    async def test_closes_when_automatic_login_fails(self) -> None:
        from playwright.async_api import TimeoutError as PlaywrightTimeout

        from note_mcp.models import LoginError

        events: list[str] = []
        page = MagicMock()
        page.url = "https://note.com/login"
        page.goto = AsyncMock()
        form = MagicMock()
        form.wait_for = AsyncMock(side_effect=PlaywrightTimeout("no form"))
        page.locator = MagicMock(return_value=form)

        with pytest.raises(LoginError) as exc_info:
            await self._login(page, events, credentials=(_EMAIL, _PASSWORD), get_current_user=AsyncMock())

        assert exc_info.value.code == "FORM_NOT_FOUND"
        assert events == ["close", "get_page", "close"]

    @pytest.mark.asyncio
    async def test_closes_when_reading_the_user_fails(self) -> None:
        from note_mcp.models import ErrorCode

        events: list[str] = []
        error = NoteAPIError(code=ErrorCode.API_ERROR, message="ユーザー情報の取得に失敗しました（HTTP 500）")

        with pytest.raises(NoteAPIError) as exc_info:
            await self._login(
                _login_page(), events, credentials=(_EMAIL, _PASSWORD), get_current_user=AsyncMock(side_effect=error)
            )

        assert exc_info.value is error
        assert events == ["close", "get_page", "close"]


class TestLoginCloseFailure:
    """ログインの後に閉じる処理が失敗したときの例外（Issue #351）."""

    @staticmethod
    async def _login(page: MagicMock, close: AsyncMock, get_current_user: AsyncMock) -> None:
        from note_mcp.auth.browser import login_with_browser

        manager = MagicMock()
        manager.close = close
        manager.get_page = AsyncMock(return_value=page)
        session_manager = MagicMock()
        session_manager.load.return_value = None
        with (
            patch("note_mcp.auth.browser.BrowserManager.get_instance", return_value=manager),
            patch("note_mcp.auth.browser.SessionManager", return_value=session_manager),
            patch("note_mcp.auth.browser.get_current_user", get_current_user),
            patch("asyncio.sleep", AsyncMock()),
        ):
            await login_with_browser(timeout=1, credentials=(_EMAIL, _PASSWORD))

    @pytest.mark.asyncio
    async def test_failed_login_keeps_its_error_and_notes_the_close_failure(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        from note_mcp.models import ErrorCode

        login_error = NoteAPIError(code=ErrorCode.API_ERROR, message="ユーザー情報の取得に失敗しました（HTTP 500）")
        # The close before the login succeeds; the close after the failed login fails
        close = AsyncMock(side_effect=[None, RuntimeError("browser close failed")])

        with pytest.raises(NoteAPIError) as exc_info:
            await self._login(_login_page(), close, AsyncMock(side_effect=login_error))

        assert exc_info.value is login_error
        assert any("RuntimeError: browser close failed" in note for note in exc_info.value.__notes__)
        assert exc_info.value.__notes__ == ["Closing the browser also failed: RuntimeError: browser close failed"]
        assert "RuntimeError: browser close failed" in caplog.text

    @pytest.mark.asyncio
    async def test_successful_login_raises_the_close_failure(self) -> None:
        close_error = RuntimeError("browser close failed")
        close = AsyncMock(side_effect=[None, close_error])

        with pytest.raises(RuntimeError) as exc_info:
            await self._login(_login_page(), close, AsyncMock(return_value=_LOGGED_IN_USER))

        assert exc_info.value is close_error


class TestLoginXsrfToken:
    """ログインは XSRF-TOKEN の cookie が無くても通り、あれば get_current_user に渡す（Issue #392）."""

    @staticmethod
    async def _login(browser_cookies: list[dict[str, str]], get_current_user: AsyncMock, events: list[str]) -> Session:
        from note_mcp.auth.browser import login_with_browser

        page = _login_page()
        page.context.cookies = AsyncMock(return_value=browser_cookies)
        session_manager = MagicMock()
        session_manager.load.return_value = None
        with (
            patch(
                "note_mcp.auth.browser.BrowserManager.get_instance",
                return_value=TestLoginClosesBrowser._browser_manager(page, events),
            ),
            patch("note_mcp.auth.browser.SessionManager", return_value=session_manager),
            patch("note_mcp.auth.browser.get_current_user", get_current_user),
            patch("asyncio.sleep", AsyncMock()),
        ):
            return await login_with_browser(timeout=1, credentials=(_EMAIL, _PASSWORD))

    @pytest.mark.asyncio
    async def test_login_without_the_cookie_reads_the_user_without_a_token(self) -> None:
        events: list[str] = []
        get_current_user = AsyncMock(return_value=_LOGGED_IN_USER)

        session = await self._login(
            [{"name": "_note_session_v5", "value": _SESSION_VALUE, "domain": ".note.com"}],
            get_current_user,
            events,
        )

        get_current_user.assert_awaited_once_with({"_note_session_v5": _SESSION_VALUE}, xsrf_token=None)
        assert session.cookies == {"_note_session_v5": _SESSION_VALUE}
        assert session.user_id == str(_LOGGED_IN_USER.id)
        assert events == ["close", "get_page", "close"]

    @pytest.mark.asyncio
    async def test_token_is_passed_to_current_user_and_kept_in_the_session(self) -> None:
        events: list[str] = []
        get_current_user = AsyncMock(return_value=_LOGGED_IN_USER)

        session = await self._login(
            [
                {"name": "_note_session_v5", "value": _SESSION_VALUE, "domain": ".note.com"},
                {"name": "XSRF-TOKEN", "value": _XSRF_VALUE, "domain": ".note.com"},
            ],
            get_current_user,
            events,
        )

        get_current_user.assert_awaited_once_with(
            {"_note_session_v5": _SESSION_VALUE, "XSRF-TOKEN": _XSRF_VALUE}, xsrf_token=_XSRF_VALUE
        )
        assert session.cookies["XSRF-TOKEN"] == _XSRF_VALUE


class TestGetCurrentUserXsrfHeader:
    """get_current_user は トークンがあるときだけ X-XSRF-TOKEN を付ける（Issue #392）."""

    @pytest.mark.asyncio
    async def test_header_carries_the_token(self) -> None:
        from note_mcp.auth.browser import get_current_user

        mock_get = AsyncMock(return_value=_json_response(200, load_note_response("current_user.json")))
        with patch.object(httpx2.AsyncClient, "get", mock_get):
            await get_current_user({"_note_session_v5": "s"}, xsrf_token="token-392")

        assert mock_get.await_args is not None
        assert mock_get.await_args.kwargs["headers"]["X-XSRF-TOKEN"] == "token-392"

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "token_kwargs",
        [pytest.param({}, id="omitted"), pytest.param({"xsrf_token": None}, id="none")],
    )
    async def test_no_header_without_a_token(self, token_kwargs: dict[str, None]) -> None:
        from note_mcp.auth.browser import get_current_user

        mock_get = AsyncMock(return_value=_json_response(200, load_note_response("current_user.json")))
        with patch.object(httpx2.AsyncClient, "get", mock_get):
            await get_current_user({"_note_session_v5": "s"}, **token_kwargs)

        assert mock_get.await_args is not None
        assert "X-XSRF-TOKEN" not in mock_get.await_args.kwargs["headers"]
