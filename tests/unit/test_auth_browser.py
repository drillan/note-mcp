"""Unit tests for auth/browser.py.

Tests for Article 6 compliance in browser-based authentication.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

import httpx2
import pytest

from note_mcp.models import NoteAPIError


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


_FIXTURES = Path(__file__).parent.parent / "fixtures" / "note_responses"


def _json_response(status: int, body: object) -> httpx2.Response:
    return httpx2.Response(status, content=json.dumps(body).encode(), headers={"Content-Type": "application/json"})


class TestGetCurrentUser:
    """Login reads the user from GET /api/v1/current_user only (data-model.md, Article 6 #8)."""

    @staticmethod
    def _recorded() -> dict[str, Any]:
        body: dict[str, Any] = json.loads((_FIXTURES / "current_user.json").read_text(encoding="utf-8"))
        return body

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

        body = json.loads((_FIXTURES / "current_user_unauthenticated.json").read_text(encoding="utf-8"))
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
