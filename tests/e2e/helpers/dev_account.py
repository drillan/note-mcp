"""Checks that e2e runs on the file session of the dev account (Issue #304).

scripts/run_e2e_dev.sh checks the session owner before starting pytest. These
checks repeat it inside the e2e run, so that e2e started any other way stops
before it creates drafts on the production account.
"""

from __future__ import annotations

from collections.abc import Mapping

from note_mcp.models import Session

# Same code as scripts/run_e2e_dev.sh uses when it refuses to run
E2E_REFUSED_EXIT_CODE = 2

FILE_SESSION_ENABLED = "1"
DEV_USER_ENV = "NOTE_MCP_E2E_DEV_USER"


class DevAccountError(Exception):
    """e2e is about to run outside the dev account's file session."""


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
