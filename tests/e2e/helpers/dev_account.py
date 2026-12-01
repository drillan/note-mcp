"""Checks that e2e runs on the file session of the dev account (Issue #304).

scripts/run_e2e_dev.sh checks the session owner before starting pytest. These
checks repeat it inside the e2e run, so that e2e started any other way stops
before it creates drafts on the production account.
"""

from __future__ import annotations

from collections.abc import Mapping

from playwright.async_api import Error as PlaywrightError

from note_mcp.auth.browser import login_with_browser
from note_mcp.auth.session import SessionManager
from note_mcp.models import LoginError, Session
from tests.e2e.helpers.constants import LOGIN_TIMEOUT_SECONDS

# Same code as scripts/run_e2e_dev.sh uses when it refuses to run
E2E_REFUSED_EXIT_CODE = 2

FILE_SESSION_ENABLED = "1"
DEV_USER_ENV = "NOTE_MCP_E2E_DEV_USER"


class DevAccountError(Exception):
    """e2e is about to run outside the dev account's file session."""


class DevSessionError(Exception):
    """The dev account's session could not be obtained, so e2e cannot run."""


def require_dev_environment(environ: Mapping[str, str]) -> str:
    """Return the dev account's urlname after checking the session backend.

    Args:
        environ: The process environment.

    Returns:
        The urlname in NOTE_MCP_E2E_DEV_USER.

    Raises:
        DevAccountError: If the file session is not enabled or the dev account is not named.
    """
    if environ.get("USE_FILE_SESSION") != FILE_SESSION_ENABLED:
        raise DevAccountError(
            "e2e は開発用アカウントのファイルのセッションでだけ走らせます。"
            f"USE_FILE_SESSION={FILE_SESSION_ENABLED} がありません。scripts/run_e2e_dev.sh から走らせてください"
        )
    dev_user = environ.get(DEV_USER_ENV)
    if not dev_user:
        raise DevAccountError(
            f"開発用アカウントのユーザー名を {DEV_USER_ENV} で指定してください。"
            "scripts/run_e2e_dev.sh から走らせてください"
        )
    return dev_user


def require_dev_session(session: Session, dev_user: str) -> None:
    """Check that the session belongs to the dev account.

    Args:
        session: The session e2e is about to use.
        dev_user: The dev account's urlname.

    Raises:
        DevAccountError: If the session belongs to another account.
    """
    if session.username != dev_user:
        raise DevAccountError(
            f"セッションのユーザー（{session.username}）が {DEV_USER_ENV}（{dev_user}）と違うため、走らせません"
        )


async def login_dev_session(
    dev_user: str,
    credentials: tuple[str, str] | None,
    session_manager: SessionManager,
) -> Session:
    """Log in through the browser and save the session only if it is the dev account's.

    Args:
        dev_user: The dev account's urlname.
        credentials: (username, password) for automatic login, or None for manual login.
        session_manager: Where the checked session is saved.

    Returns:
        The saved session.

    Raises:
        DevAccountError: If the logged-in session belongs to another account. Nothing is saved.
    """
    session = await login_with_browser(timeout=LOGIN_TIMEOUT_SECONDS, credentials=credentials)
    require_dev_session(session, dev_user)
    session_manager.save(session)
    return session


def _login_guidance(dev_user: str) -> str:
    return (
        f"NOTE_USERNAME と NOTE_PASSWORD を外して `{DEV_USER_ENV}={dev_user} scripts/run_e2e_dev.sh "
        "<開発用のデータディレクトリ>` を走らせ直し、開いたブラウザで "
        f"{dev_user} にログインしてください（{LOGIN_TIMEOUT_SECONDS} 秒以内）。"
        "持ち主を確かめてから、データディレクトリにセッションを保存します"
    )


async def acquire_dev_session(
    dev_user: str,
    credentials: tuple[str, str] | None,
    session_manager: SessionManager,
) -> Session:
    """Return the saved dev session, or log in for a new one when it is missing or expired.

    Args:
        dev_user: The dev account's urlname.
        credentials: (username, password) for automatic login, or None for manual login.
        session_manager: Where the session is loaded from and saved to.

    Returns:
        A session of the dev account that has not expired.

    Raises:
        DevAccountError: If the logged-in session belongs to another account. Nothing is saved.
        DevSessionError: If logging in fails. Raised instead of skipping, so that a run
            without a session does not end with exit code 0 (Issue #306).
    """
    session = session_manager.load()
    if session is not None and not session.is_expired():
        return session

    try:
        return await login_dev_session(dev_user, credentials, session_manager)
    except LoginError as e:
        raise DevSessionError(
            f"開発用アカウント（{dev_user}）のセッションを取れませんでした: {e.code}: {e.message}。"
            f"{_login_guidance(dev_user)}"
        ) from e
    except (PlaywrightError, TimeoutError) as e:
        raise DevSessionError(
            f"開発用アカウント（{dev_user}）のセッションを取れませんでした: "
            f"{type(e).__name__}: {e}。{_login_guidance(dev_user)}"
        ) from e
