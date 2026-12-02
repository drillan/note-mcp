"""e2e runs only on the file session of the dev account named by NOTE_MCP_E2E_DEV_USER (Issue #304)."""

from __future__ import annotations

import time
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from playwright.async_api import Error as PlaywrightError

from note_mcp.models import LoginError, Session
from tests.e2e.helpers.dev_account import (
    DevAccountError,
    DevSessionError,
    acquire_dev_session,
    login_dev_session,
    require_dev_environment,
    require_dev_session,
)

DEV_USER = "dev_user"
SESSION_LIFETIME_SECONDS = 3600
REPO_ROOT = Path(__file__).resolve().parents[2]
GUIDANCE_DOC = "docs/development/testing.md"
GUIDANCE_SECTION = "開発用アカウントのセッションの作成"


def _session(username: str, lifetime: int = SESSION_LIFETIME_SECONDS) -> Session:
    now = int(time.time())
    return Session(
        cookies={"note_gql_auth_token": "token"},
        user_id="1",
        username=username,
        expires_at=now + lifetime,
        created_at=now,
    )


class TestRequireDevEnvironment:
    def test_returns_dev_user_on_file_session(self) -> None:
        env = {"USE_FILE_SESSION": "1", "NOTE_MCP_E2E_DEV_USER": DEV_USER}

        assert require_dev_environment(env) == DEV_USER

    def test_refuses_keyring_session(self) -> None:
        with pytest.raises(DevAccountError, match="USE_FILE_SESSION"):
            require_dev_environment({"NOTE_MCP_E2E_DEV_USER": DEV_USER})

    def test_refuses_file_session_flag_other_than_1(self) -> None:
        with pytest.raises(DevAccountError, match="USE_FILE_SESSION"):
            require_dev_environment({"USE_FILE_SESSION": "true", "NOTE_MCP_E2E_DEV_USER": DEV_USER})

    def test_refuses_without_dev_user(self) -> None:
        with pytest.raises(DevAccountError, match="NOTE_MCP_E2E_DEV_USER"):
            require_dev_environment({"USE_FILE_SESSION": "1"})

    def test_refuses_empty_dev_user(self) -> None:
        with pytest.raises(DevAccountError, match="NOTE_MCP_E2E_DEV_USER"):
            require_dev_environment({"USE_FILE_SESSION": "1", "NOTE_MCP_E2E_DEV_USER": ""})


class TestRequireDevSession:
    def test_accepts_session_of_dev_user(self) -> None:
        require_dev_session(_session(DEV_USER), DEV_USER)

    def test_refuses_session_of_another_account(self) -> None:
        with pytest.raises(DevAccountError, match="production_user"):
            require_dev_session(_session("production_user"), DEV_USER)


class TestLoginDevSession:
    """real_session saves a new login only after checking its owner (Issue #311)."""

    @pytest.mark.asyncio
    async def test_saves_session_of_dev_user(self) -> None:
        session = _session(DEV_USER)
        session_manager = MagicMock()
        with patch("tests.e2e.helpers.dev_account.login_with_browser", AsyncMock(return_value=session)):
            result = await login_dev_session(DEV_USER, None, session_manager)

        assert result is session
        session_manager.save.assert_called_once_with(session)

    @pytest.mark.asyncio
    async def test_refuses_and_does_not_save_session_of_another_account(self) -> None:
        session_manager = MagicMock()
        login = AsyncMock(return_value=_session("production_user"))
        with (
            patch("tests.e2e.helpers.dev_account.login_with_browser", login),
            pytest.raises(DevAccountError, match="production_user"),
        ):
            await login_dev_session(DEV_USER, None, session_manager)

        session_manager.save.assert_not_called()

    @pytest.mark.asyncio
    async def test_passes_credentials_to_login(self) -> None:
        credentials = ("dev@example.com", "password")
        login = AsyncMock(return_value=_session(DEV_USER))
        with patch("tests.e2e.helpers.dev_account.login_with_browser", login):
            await login_dev_session(DEV_USER, credentials, MagicMock())

        assert login.call_args.kwargs["credentials"] == credentials


def _session_manager(saved: Session | None) -> MagicMock:
    session_manager = MagicMock()
    session_manager.load.return_value = saved
    return session_manager


class TestAcquireDevSession:
    """real_session raises instead of skipping when it cannot get the dev session (Issue #306)."""

    @pytest.mark.asyncio
    async def test_returns_saved_session_without_login(self) -> None:
        saved = _session(DEV_USER)
        login = AsyncMock()
        with patch("tests.e2e.helpers.dev_account.login_with_browser", login):
            result = await acquire_dev_session(DEV_USER, None, _session_manager(saved))

        assert result is saved
        login.assert_not_called()

    @pytest.mark.parametrize("saved", [None, _session(DEV_USER, lifetime=-SESSION_LIFETIME_SECONDS)])
    @pytest.mark.asyncio
    async def test_logs_in_and_saves_when_no_valid_session(self, saved: Session | None) -> None:
        new_session = _session(DEV_USER)
        session_manager = _session_manager(saved)
        with patch("tests.e2e.helpers.dev_account.login_with_browser", AsyncMock(return_value=new_session)):
            result = await acquire_dev_session(DEV_USER, None, session_manager)

        assert result is new_session
        session_manager.save.assert_called_once_with(new_session)

    @pytest.mark.parametrize(
        "error",
        [
            LoginError(code="RECAPTCHA_DETECTED", message="reCAPTCHAが検出されました", resolution="手動で"),
            PlaywrightError("browser closed"),
            TimeoutError("login timed out"),
        ],
    )
    @pytest.mark.asyncio
    async def test_raises_with_guidance_when_login_fails(self, error: Exception) -> None:
        session_manager = _session_manager(None)
        with (
            patch("tests.e2e.helpers.dev_account.login_with_browser", AsyncMock(side_effect=error)),
            pytest.raises(DevSessionError) as raised,
        ):
            await acquire_dev_session(DEV_USER, None, session_manager)

        message = str(raised.value)
        assert raised.value.__cause__ is error
        assert DEV_USER in message
        assert "note_login" in message
        # The document and its section must exist, or the message points nowhere
        assert GUIDANCE_DOC in message
        assert GUIDANCE_SECTION in message
        assert f"# {GUIDANCE_SECTION}\n" in (REPO_ROOT / GUIDANCE_DOC).read_text(encoding="utf-8")
        # The script exits 2 before opening a browser when there is no session file (Issue #428)
        assert "scripts/run_e2e_dev.sh" not in message
        # login_with_browser no longer saves the session (Issue #311)
        assert "login_with_browser" not in message
        session_manager.save.assert_not_called()

    @pytest.mark.asyncio
    async def test_login_error_message_includes_code_and_message(self) -> None:
        error = LoginError(code="TWO_FACTOR_REQUIRED", message="二段階認証が要求されました")
        with (
            patch("tests.e2e.helpers.dev_account.login_with_browser", AsyncMock(side_effect=error)),
            pytest.raises(DevSessionError, match="TWO_FACTOR_REQUIRED.*二段階認証が要求されました"),
        ):
            await acquire_dev_session(DEV_USER, None, _session_manager(None))

    @pytest.mark.asyncio
    async def test_refuses_session_of_another_account(self) -> None:
        session_manager = _session_manager(None)
        login = AsyncMock(return_value=_session("production_user"))
        with (
            patch("tests.e2e.helpers.dev_account.login_with_browser", login),
            pytest.raises(DevAccountError, match="production_user"),
        ):
            await acquire_dev_session(DEV_USER, None, session_manager)

        session_manager.save.assert_not_called()
