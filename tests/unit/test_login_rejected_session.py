"""Login decides by what note.com answers for the browser's cookies, not by the URL (Issue #469).

The browser page is a scripted fake, and the requests of get_current_user are answered with
the recorded responses. No browser is started and nothing is sent to note.com.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import httpx2
import pytest
from playwright.async_api import TimeoutError as PlaywrightTimeout

from note_mcp.auth.browser import SAME_PAGE_RECHECK_SEC, get_current_user, login_with_browser
from note_mcp.models import ErrorCode, NoteAPIError, Session
from tests.fixtures import load_note_response

_HOME = "https://note.com/"
_LOGIN = "https://note.com/login"
_SETTINGS = "https://note.com/settings/account"

# Cookie values that must never reach a log record (Issue #344)
_REJECTED = "rejected-469-must-not-be-logged"
_ACCEPTED = "accepted-469-must-not-be-logged"
_EMAIL = "dev-469@example.com"
_PASSWORD = "pw-469-must-not-be-logged"

_TIMEOUT_SEC = 300


@dataclass
class _Clock:
    """Stands in for the time module of auth/browser.py; only the fake page moves it."""

    now: float = 1000.0

    def monotonic(self) -> float:
        return self.now

    def time(self) -> float:
        return time.time()


@dataclass
class _Step:
    """Where the user goes next, and the session cookie the browser then has (None: unchanged)."""

    url: str
    session_cookie: str | None = None


@dataclass
class _Browser:
    """A page whose URL changes only by goto and by the user's scripted steps."""

    steps: list[_Step]
    clock: _Clock = field(default_factory=_Clock)
    url: str = "about:blank"
    cookies: dict[str, str] = field(default_factory=dict)
    visited: list[str] = field(default_factory=list)
    cleared: int = 0

    def _follow(self, step: _Step) -> None:
        self.url = step.url
        if step.session_cookie is not None:
            self.cookies["_note_session_v5"] = step.session_cookie

    async def _goto(self, url: str, **_: object) -> None:
        self.visited.append(url)
        self.url = url

    async def _wait_for_url(self, matches: Callable[[str], bool], *, timeout: float) -> None:
        # Playwright reads a timeout of 0 as no timeout
        assert timeout > 0
        while not matches(self.url):
            if not self.steps:
                self.clock.now += timeout / 1000
                raise PlaywrightTimeout(f"Timeout {timeout}ms exceeded.")
            self._follow(self.steps.pop(0))

    async def _submit(self, *_: object, **__: object) -> None:
        self._follow(self.steps.pop(0))

    async def _add_cookies(self, cookies: list[dict[str, str]]) -> None:
        self.cookies.update({cookie["name"]: cookie["value"] for cookie in cookies})

    async def _clear_cookies(self) -> None:
        self.cleared += 1
        self.cookies.clear()

    async def _read_cookies(self) -> list[dict[str, str]]:
        return [{"name": name, "value": value, "domain": ".note.com"} for name, value in self.cookies.items()]

    def page(self) -> MagicMock:
        browser = self

        class Page(MagicMock):
            @property
            def url(self) -> str:
                return browser.url

        def locator(_selector: str) -> MagicMock:
            found = MagicMock()
            found.wait_for = AsyncMock()
            found.fill = AsyncMock()
            found.click = AsyncMock()
            found.count = AsyncMock(return_value=0)
            return found

        page = Page()
        page.goto = self._goto
        page.wait_for_url = self._wait_for_url
        page.wait_for_load_state = self._submit
        page.locator = locator
        page.context.add_cookies = self._add_cookies
        page.context.clear_cookies = self._clear_cookies
        page.context.cookies = self._read_cookies
        return page


def _response(status_code: int, body: object) -> httpx2.Response:
    return httpx2.Response(status_code, json=body, request=httpx2.Request("GET", "https://note.com/"))


def _unauthenticated() -> httpx2.Response:
    return _response(200, load_note_response("current_user_unauthenticated.json"))


async def _answer_by_cookie(*_: object, headers: dict[str, str], **__: object) -> httpx2.Response:
    if _ACCEPTED in headers["Cookie"]:
        return _response(200, load_note_response("current_user.json"))
    return _unauthenticated()


def _saved_session(value: str) -> Session:
    return Session(cookies={"_note_session_v5": value}, user_id="1", username="u", expires_at=None, created_at=1)


async def _login(
    browser: _Browser,
    *,
    saved: Session | None,
    current_user: AsyncMock,
    credentials: tuple[str, str] | None = None,
) -> Session:
    browser_manager = MagicMock()
    browser_manager.close = AsyncMock()
    browser_manager.get_page = AsyncMock(return_value=browser.page())
    session_manager = MagicMock()
    session_manager.load.return_value = saved
    with (
        patch("note_mcp.auth.browser.BrowserManager.get_instance", return_value=browser_manager),
        patch("note_mcp.auth.browser.SessionManager", return_value=session_manager),
        patch("note_mcp.auth.browser.time", browser.clock),
        patch("asyncio.sleep", AsyncMock()),
        patch.object(httpx2.AsyncClient, "get", current_user),
    ):
        return await login_with_browser(timeout=_TIMEOUT_SEC, credentials=credentials)


class TestCurrentUserErrorCode:
    """Only the recorded answer for a logged-out client is NOT_AUTHENTICATED."""

    @pytest.mark.asyncio
    async def test_recorded_logged_out_answer(self) -> None:
        with (
            patch.object(httpx2.AsyncClient, "get", AsyncMock(return_value=_unauthenticated())),
            pytest.raises(NoteAPIError) as exc_info,
        ):
            await get_current_user({"_note_session_v5": "s"})

        assert exc_info.value.code == ErrorCode.NOT_AUTHENTICATED
        assert exc_info.value.message == "ユーザー情報の取得に失敗しました: ユーザーが見つかりません"


_OTHER_FAILURES = [
    pytest.param(_response(500, {}), id="http-500"),
    pytest.param(_response(503, load_note_response("current_user_unauthenticated.json")), id="http-503-same-body"),
    pytest.param(_response(404, load_note_response("current_user_unauthenticated.json")), id="http-404-same-body"),
    pytest.param(
        _response(200, {"error": {"code": "other", "message": "ユーザーが見つかりません"}}), id="other-code-same-text"
    ),
    pytest.param(_response(200, {"error": "ユーザーが見つかりません"}), id="text-without-code"),
    pytest.param(_response(200, {"data": {}}), id="other-shape"),
    pytest.param(
        httpx2.Response(200, text="<html>", request=httpx2.Request("GET", "https://note.com/")), id="not-json"
    ),
]


class TestSavedSession:
    """The saved cookies are used only when note.com accepts them."""

    @pytest.mark.asyncio
    async def test_rejected_session_opens_the_login_page_for_manual_login(self) -> None:
        browser = _Browser([_Step(_HOME, _ACCEPTED)])

        session = await _login(
            browser, saved=_saved_session(_REJECTED), current_user=AsyncMock(side_effect=_answer_by_cookie)
        )

        assert browser.visited == [_HOME, _LOGIN, _SETTINGS]
        assert browser.cleared == 1
        assert session.cookies == {"_note_session_v5": _ACCEPTED}
        assert session.username == load_note_response("current_user.json")["data"]["urlname"]

    @pytest.mark.asyncio
    async def test_rejected_session_goes_on_with_automatic_login(self) -> None:
        browser = _Browser([_Step(_HOME, _ACCEPTED)])

        session = await _login(
            browser,
            saved=_saved_session(_REJECTED),
            current_user=AsyncMock(side_effect=_answer_by_cookie),
            credentials=(_EMAIL, _PASSWORD),
        )

        assert browser.visited == [_HOME, _LOGIN, _SETTINGS]
        assert browser.cleared == 1
        assert session.cookies == {"_note_session_v5": _ACCEPTED}

    @pytest.mark.asyncio
    async def test_session_cookie_removed_by_the_home_page_is_a_logged_out_browser(self) -> None:
        browser = _Browser([_Step(_HOME, _ACCEPTED)])
        # What is left when the saved cookies do not include the session cookie
        saved = Session(cookies={"note_gql_auth_token": "t"}, user_id="1", username="u", expires_at=None, created_at=1)

        session = await _login(browser, saved=saved, current_user=AsyncMock(side_effect=_answer_by_cookie))

        assert browser.visited == [_HOME, _LOGIN, _SETTINGS]
        assert session.cookies == {"_note_session_v5": _ACCEPTED}

    @pytest.mark.asyncio
    async def test_accepted_session_is_kept_without_the_login_page(self) -> None:
        browser = _Browser([])

        session = await _login(
            browser, saved=_saved_session(_ACCEPTED), current_user=AsyncMock(side_effect=_answer_by_cookie)
        )

        assert browser.visited == [_HOME, _SETTINGS]
        assert browser.cleared == 0
        assert session.cookies == {"_note_session_v5": _ACCEPTED}

    @pytest.mark.asyncio
    @pytest.mark.parametrize("response", _OTHER_FAILURES)
    async def test_other_failure_is_raised_and_keeps_the_cookies(self, response: httpx2.Response) -> None:
        browser = _Browser([_Step(_HOME, _ACCEPTED)])

        with pytest.raises(NoteAPIError) as exc_info:
            await _login(browser, saved=_saved_session(_REJECTED), current_user=AsyncMock(return_value=response))

        assert exc_info.value.code == ErrorCode.API_ERROR
        assert browser.visited == [_HOME]
        assert browser.cleared == 0

    @pytest.mark.asyncio
    async def test_failed_transfer_is_raised_and_keeps_the_cookies(self) -> None:
        browser = _Browser([_Step(_HOME, _ACCEPTED)])
        error = httpx2.ConnectTimeout("no connection")

        with pytest.raises(httpx2.ConnectTimeout) as exc_info:
            await _login(browser, saved=_saved_session(_REJECTED), current_user=AsyncMock(side_effect=error))

        assert exc_info.value is error
        assert browser.visited == [_HOME]
        assert browser.cleared == 0

    @pytest.mark.asyncio
    async def test_no_cookie_value_reaches_the_log(self, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level(logging.DEBUG)

        await _login(
            _Browser([_Step(f"{_HOME}?code={_PASSWORD}"), _Step(_LOGIN), _Step(_HOME, _ACCEPTED)]),
            saved=_saved_session(_REJECTED),
            current_user=AsyncMock(side_effect=_answer_by_cookie),
        )

        for secret in (_REJECTED, _ACCEPTED, _PASSWORD):
            assert secret not in caplog.text


class TestManualLoginWait:
    """Leaving the login page ends the wait only when note.com accepts the cookies."""

    @pytest.mark.asyncio
    async def test_going_to_the_home_page_without_logging_in_keeps_waiting(self) -> None:
        browser = _Browser([_Step(_HOME, "anonymous"), _Step(_LOGIN), _Step(_HOME, _ACCEPTED)])
        current_user = AsyncMock(side_effect=_answer_by_cookie)

        session = await _login(browser, saved=None, current_user=current_user)

        assert session.cookies == {"_note_session_v5": _ACCEPTED}
        # The account settings page, which redirects a logged-out browser, is opened only once logged in
        assert browser.visited == [_LOGIN, _SETTINGS]
        # The first home page, the second one, and the cookies that go into the session
        assert current_user.await_count == 3

    @pytest.mark.asyncio
    async def test_browser_without_the_session_cookie_is_not_asked_about(self) -> None:
        browser = _Browser([_Step(_HOME), _Step(_LOGIN), _Step(_HOME, _ACCEPTED)])
        current_user = AsyncMock(side_effect=_answer_by_cookie)

        await _login(browser, saved=None, current_user=current_user)

        assert current_user.await_count == 2

    @pytest.mark.asyncio
    async def test_login_that_does_not_change_the_url_is_noticed(self) -> None:
        browser = _Browser([_Step(_HOME, _REJECTED)])
        answers = [_unauthenticated(), _unauthenticated()]

        async def answer(*_: Any, **__: Any) -> httpx2.Response:
            return answers.pop(0) if answers else _response(200, load_note_response("current_user.json"))

        started = browser.clock.now
        session = await _login(browser, saved=None, current_user=AsyncMock(side_effect=answer))

        assert session.username == load_note_response("current_user.json")["data"]["urlname"]
        assert browser.clock.now - started == 2 * SAME_PAGE_RECHECK_SEC

    @pytest.mark.asyncio
    async def test_staying_logged_out_times_out_within_the_limit_with_few_requests(self) -> None:
        browser = _Browser([_Step(_HOME, _REJECTED)])
        current_user = AsyncMock(side_effect=_answer_by_cookie)
        started = browser.clock.now

        with pytest.raises(TimeoutError, match=f"Login not completed within {_TIMEOUT_SEC} seconds"):
            await _login(browser, saved=None, current_user=current_user)

        assert browser.clock.now - started == _TIMEOUT_SEC
        assert current_user.await_count == _TIMEOUT_SEC / SAME_PAGE_RECHECK_SEC

    @pytest.mark.asyncio
    async def test_no_request_is_sent_while_on_the_login_page(self) -> None:
        browser = _Browser([])
        current_user = AsyncMock(side_effect=_answer_by_cookie)
        started = browser.clock.now

        with pytest.raises(TimeoutError):
            await _login(browser, saved=None, current_user=current_user)

        assert browser.clock.now - started == _TIMEOUT_SEC
        assert current_user.await_count == 0

    @pytest.mark.asyncio
    @pytest.mark.parametrize("response", _OTHER_FAILURES)
    async def test_other_failure_ends_the_wait(self, response: httpx2.Response) -> None:
        browser = _Browser([_Step(_HOME, _REJECTED), _Step(_LOGIN), _Step(_HOME, _ACCEPTED)])
        current_user = AsyncMock(return_value=response)

        with pytest.raises(NoteAPIError) as exc_info:
            await _login(browser, saved=None, current_user=current_user)

        assert exc_info.value.code == ErrorCode.API_ERROR
        assert current_user.await_count == 1
