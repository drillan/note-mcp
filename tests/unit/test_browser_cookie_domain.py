"""The login reads only the cookies the browser holds for note.com (Issue #476).

The browser page is a fake; no browser is started and nothing is sent to note.com.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from note_mcp.api.responses import CurrentUser
from note_mcp.auth.browser import login_with_browser
from note_mcp.models import Session

Cookie = dict[str, str]


def _cookie(name: str, value: str, domain: str) -> Cookie:
    return {"name": name, "value": value, "domain": domain, "path": "/"}


async def _login(cookies: list[Cookie]) -> tuple[Session, AsyncMock]:
    page = AsyncMock()
    page.url = "https://note.com/"
    page.context.cookies = AsyncMock(return_value=cookies)
    manager = MagicMock()
    manager.close = AsyncMock()
    manager.get_page = AsyncMock(return_value=page)
    session_manager = MagicMock()
    session_manager.load.return_value = None
    get_current_user = AsyncMock(return_value=CurrentUser(id=1, urlname="u"))
    with (
        patch("note_mcp.auth.browser.BrowserManager.get_instance", return_value=manager),
        patch("note_mcp.auth.browser.SessionManager", return_value=session_manager),
        patch("note_mcp.auth.browser.get_current_user", get_current_user),
        patch("asyncio.sleep", AsyncMock()),
    ):
        return await login_with_browser(timeout=1), get_current_user


class TestCookieDomain:
    @pytest.mark.asyncio
    @pytest.mark.parametrize("domain", ["note.com", ".note.com"])
    async def test_note_com_cookies_are_read(self, domain: str) -> None:
        session, _ = await _login([_cookie("_note_session_v5", "note", domain)])

        assert session.cookies == {"_note_session_v5": "note"}

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "domain", ["accounts.example.com", ".example.com", "evilnote.com", ".note.com.example.com", "x.note.com"]
    )
    async def test_same_names_of_other_hosts_are_neither_sent_nor_kept(self, domain: str) -> None:
        session, get_current_user = await _login(
            [
                _cookie("_note_session_v5", "note", ".note.com"),
                _cookie("_note_session_v5", "other", domain),
                _cookie("XSRF-TOKEN", "other", domain),
            ]
        )

        assert session.cookies == {"_note_session_v5": "note"}
        for call in get_current_user.await_args_list:
            assert call.args == ({"_note_session_v5": "note"},)
            assert call.kwargs == {"xsrf_token": None}
