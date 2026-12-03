"""note_check_auth asks note.com whether the saved session is accepted (Issue #476).

httpx2 is answered with recorded or made-up responses; nothing is sent to note.com.
"""

from __future__ import annotations

import time
from collections.abc import Generator
from unittest.mock import AsyncMock, MagicMock, patch

import httpx2
import pytest

from note_mcp.api.client import DEFAULT_TIMEOUT
from note_mcp.auth.browser import NOTE_CURRENT_USER_URL, get_current_user
from note_mcp.models import Session
from note_mcp.server import note_check_auth
from tests.fixtures import load_note_response
from tests.tool_error import tool_error

_USER = load_note_response("current_user.json")


def _response(status: int, body: object) -> httpx2.Response:
    return httpx2.Response(status, json=body, request=httpx2.Request("GET", NOTE_CURRENT_USER_URL))


@pytest.fixture
def manager() -> Generator[MagicMock]:
    with patch("note_mcp.server._session_manager") as mock:
        mock.has_session.return_value = True
        mock.load.return_value = Session(
            cookies={"_note_session_v5": "s"}, user_id="1", username="saved_name", created_at=1
        )
        yield mock


async def _check(get: AsyncMock) -> str:
    with patch.object(httpx2.AsyncClient, "get", get):
        return await note_check_auth()


class TestCheckAuth:
    @pytest.mark.asyncio
    async def test_accepted_session_shows_the_user_note_com_answers(self, manager: MagicMock) -> None:
        result = await _check(AsyncMock(return_value=_response(200, _USER)))

        # The saved name may have been changed by note_set_username
        assert result == f"認証済みです。ユーザー名: {_USER['data']['urlname']}"

    @pytest.mark.asyncio
    async def test_rejected_session_is_not_authenticated(self, manager: MagicMock) -> None:
        answer = _response(200, load_note_response("current_user_unauthenticated.json"))

        result = await _check(AsyncMock(return_value=answer))

        assert (
            result == "保存済みのセッションは、note.comに受け付けられませんでした。note_loginで再ログインしてください。"
        )

    @pytest.mark.asyncio
    async def test_http_error_is_an_error(self, manager: MagicMock) -> None:
        result = await tool_error(_check(AsyncMock(return_value=_response(503, {}))))

        assert result.startswith("エラー [api_error]: ")
        assert "503" in result

    @pytest.mark.asyncio
    async def test_failed_transfer_is_an_error(self, manager: MagicMock) -> None:
        result = await tool_error(_check(AsyncMock(side_effect=httpx2.ConnectTimeout("slow"))))

        assert result == "エラー [api_error]: 認証状態をnote.comに確認できませんでした: ConnectTimeout: slow"

    @pytest.mark.asyncio
    async def test_nothing_is_asked_without_a_usable_session(self, manager: MagicMock) -> None:
        get = AsyncMock()
        manager.load.return_value = manager.load.return_value.model_copy(update={"expires_at": int(time.time()) - 1})
        assert await _check(get) == "セッションの有効期限が切れています。note_loginで再ログインしてください。"

        manager.has_session.return_value = False
        assert await _check(get) == "未認証です。note_loginを使用してログインしてください。"
        get.assert_not_awaited()


class TestCurrentUserTimeout:
    @pytest.mark.asyncio
    async def test_same_limit_as_the_api_client(self) -> None:
        with (
            patch("note_mcp.auth.browser.httpx2.AsyncClient", side_effect=RuntimeError("stop")) as client,
            pytest.raises(RuntimeError, match="stop"),
        ):
            await get_current_user({"_note_session_v5": "s"})

        assert client.call_args.kwargs == {"timeout": httpx2.Timeout(DEFAULT_TIMEOUT)}
