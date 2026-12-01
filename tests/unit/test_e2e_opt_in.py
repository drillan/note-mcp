"""e2e runs only when pytest is given --run-e2e, as scripts/run_e2e_dev.sh does (Issue #304)."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from note_mcp.auth.file_session import FileBasedSessionManager
from note_mcp.models import Session
from tests.e2e.helpers.dev_account import DEV_USER_ENV, E2E_REFUSED_EXIT_CODE, FILE_SESSION_ENABLED

ROOT = Path(__file__).resolve().parents[2]
# Needs neither the network nor a session, so a broken guard cannot reach note.com through it
E2E_LOCAL_FILE = "tests/e2e/test_headless_config.py"
UNIT_FILE = "tests/unit/test_isolation.py"
DEV_USER = "dev_user"
SESSION_LIFETIME_SECONDS = 3600


def _pytest(*args: str, extra_env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    # The environment is the one tests/isolation.py left: no USE_FILE_SESSION, a temporary NOTE_MCP_DATA_DIR
    env = {key: value for key, value in os.environ.items() if key != DEV_USER_ENV}
    env.update(extra_env or {})
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *args],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def _collect(*args: str) -> subprocess.CompletedProcess[str]:
    return _pytest("--collect-only", *args)


def _collected_e2e_items(output: str) -> list[str]:
    return [line for line in output.splitlines() if line.startswith("tests/e2e/")]


class TestWithoutRunE2e:
    def test_default_run_deselects_every_e2e_test(self) -> None:
        result = _collect()

        assert result.returncode == pytest.ExitCode.OK, result.stdout + result.stderr
        assert _collected_e2e_items(result.stdout) == []
        assert "deselected" in result.stdout

    def test_explicit_e2e_path_collects_nothing(self) -> None:
        result = _collect(E2E_LOCAL_FILE)

        assert result.returncode == pytest.ExitCode.NO_TESTS_COLLECTED, result.stdout + result.stderr
        assert _collected_e2e_items(result.stdout) == []

    def test_explicit_e2e_test_id_collects_nothing(self) -> None:
        result = _collect(f"{E2E_LOCAL_FILE}::TestIsHeadlessTest::test_default_returns_true")

        assert result.returncode == pytest.ExitCode.NO_TESTS_COLLECTED, result.stdout + result.stderr
        assert _collected_e2e_items(result.stdout) == []


class TestWithRunE2e:
    def test_collects_e2e(self) -> None:
        result = _collect("--run-e2e", E2E_LOCAL_FILE)

        assert result.returncode == pytest.ExitCode.OK, result.stdout + result.stderr
        assert _collected_e2e_items(result.stdout) != []

    def test_refuses_to_mix_e2e_with_isolated_tests(self) -> None:
        result = _collect("--run-e2e", E2E_LOCAL_FILE, UNIT_FILE)

        assert result.returncode == pytest.ExitCode.USAGE_ERROR, result.stdout + result.stderr
        assert "tests/isolation.py" in result.stderr

    def test_stops_before_any_test_outside_the_dev_file_session(self) -> None:
        result = _pytest("--run-e2e", E2E_LOCAL_FILE)

        assert result.returncode == E2E_REFUSED_EXIT_CODE, result.stdout + result.stderr
        assert "USE_FILE_SESSION" in result.stdout + result.stderr
        assert " passed" not in result.stdout


class TestWithRunE2eOnFileSession:
    """The child pytest reads the session file in tmp_path; the file backend never touches the keyring."""

    @staticmethod
    def _file_session_env(data_dir: Path, owner: str) -> dict[str, str]:
        now = int(time.time())
        session = Session(
            cookies={"note_gql_auth_token": "token"},
            user_id="1",
            username=owner,
            expires_at=now + SESSION_LIFETIME_SECONDS,
            created_at=now,
        )
        FileBasedSessionManager(data_dir=data_dir).save(session)
        return {
            "USE_FILE_SESSION": FILE_SESSION_ENABLED,
            "NOTE_MCP_DATA_DIR": str(data_dir),
            DEV_USER_ENV: DEV_USER,
        }

    def test_stops_on_session_of_another_account(self, tmp_path: Path) -> None:
        env = self._file_session_env(tmp_path, owner="production_user")

        result = _pytest("--run-e2e", E2E_LOCAL_FILE, extra_env=env)

        assert result.returncode == E2E_REFUSED_EXIT_CODE, result.stdout + result.stderr
        assert "production_user" in result.stdout + result.stderr
        assert " passed" not in result.stdout

    def test_runs_on_session_of_dev_user(self, tmp_path: Path) -> None:
        env = self._file_session_env(tmp_path, owner=DEV_USER)

        result = _pytest("--run-e2e", E2E_LOCAL_FILE, extra_env=env)

        assert result.returncode == pytest.ExitCode.OK, result.stdout + result.stderr
