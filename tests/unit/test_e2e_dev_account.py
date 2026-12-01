"""e2e runs only on the file session of the dev account named by NOTE_MCP_E2E_DEV_USER (Issue #304)."""

from __future__ import annotations

import time

import pytest

from note_mcp.models import Session
from tests.e2e.helpers.dev_account import DevAccountError, require_dev_environment, require_dev_session

DEV_USER = "dev_user"
SESSION_LIFETIME_SECONDS = 3600


def _session(username: str) -> Session:
    now = int(time.time())
    return Session(
        cookies={"note_gql_auth_token": "token"},
        user_id="1",
        username=username,
        expires_at=now + SESSION_LIFETIME_SECONDS,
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
