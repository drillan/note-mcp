"""scripts/run_e2e_dev.sh runs e2e only against the dev account's file session (FR-022)."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parent.parent.parent / "scripts" / "run_e2e_dev.sh"
DEV_USER = "dev_user"

# Stands in for uv: "run python" prints the session user, "run pytest" records
# its environment and exits with FAKE_PYTEST_EXIT.
_FAKE_UV = """#!/usr/bin/env bash
case " $* " in
  *" pytest "*)
    {
      echo "args=$*"
      echo "USE_FILE_SESSION=${USE_FILE_SESSION:-}"
      echo "NOTE_MCP_DATA_DIR=${NOTE_MCP_DATA_DIR:-}"
    } > "$FAKE_RECORD"
    echo "fake pytest output"
    exit "${FAKE_PYTEST_EXIT:-0}"
    ;;
  *" python "*)
    if [ -n "${FAKE_SESSION_ERROR:-}" ]; then echo "no session" >&2; exit 1; fi
    echo "$FAKE_SESSION_USER"
    ;;
esac
"""


@pytest.fixture
def env(tmp_path: Path) -> dict[str, str]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake_uv = bin_dir / "uv"
    fake_uv.write_text(_FAKE_UV)
    fake_uv.chmod(0o755)
    data_dir = tmp_path / "dev-data"
    data_dir.mkdir()
    return {
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "HOME": str(tmp_path),
        "FAKE_RECORD": str(tmp_path / "pytest-call.txt"),
        "FAKE_SESSION_USER": DEV_USER,
        "NOTE_MCP_E2E_DEV_USER": DEV_USER,
        "NOTE_MCP_DATA_DIR": str(data_dir),
    }


def _run(env: dict[str, str], *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([str(SCRIPT), *args], env=env, capture_output=True, text=True, check=False)


def _pytest_ran(env: dict[str, str]) -> bool:
    return Path(env["FAKE_RECORD"]).exists()


class TestRefusesToRun:
    def test_without_data_dir(self, env: dict[str, str]) -> None:
        del env["NOTE_MCP_DATA_DIR"]

        result = _run(env)

        assert result.returncode != 0
        assert "NOTE_MCP_DATA_DIR" in result.stderr
        assert not _pytest_ran(env)

    def test_data_dir_that_does_not_exist(self, env: dict[str, str], tmp_path: Path) -> None:
        env["NOTE_MCP_DATA_DIR"] = str(tmp_path / "missing")

        result = _run(env)

        assert result.returncode != 0
        assert not _pytest_ran(env)

    def test_without_expected_dev_user(self, env: dict[str, str]) -> None:
        del env["NOTE_MCP_E2E_DEV_USER"]

        result = _run(env)

        assert result.returncode != 0
        assert "NOTE_MCP_E2E_DEV_USER" in result.stderr
        assert not _pytest_ran(env)

    def test_session_of_another_account(self, env: dict[str, str]) -> None:
        env["FAKE_SESSION_USER"] = "production_user"

        result = _run(env)

        assert result.returncode != 0
        assert "production_user" in result.stderr
        assert not _pytest_ran(env)

    def test_unreadable_session(self, env: dict[str, str]) -> None:
        env["FAKE_SESSION_ERROR"] = "1"

        result = _run(env)

        assert result.returncode != 0
        assert not _pytest_ran(env)


class TestRunsE2e:
    def test_runs_e2e_on_the_file_session_of_the_data_dir(self, env: dict[str, str]) -> None:
        result = _run(env)

        assert result.returncode == 0, result.stderr
        record = Path(env["FAKE_RECORD"]).read_text()
        assert "tests/e2e" in record
        assert "--run-e2e" in record
        assert "USE_FILE_SESSION=1" in record
        assert f"NOTE_MCP_DATA_DIR={env['NOTE_MCP_DATA_DIR']}" in record
        assert DEV_USER in result.stdout

    def test_data_dir_argument_overrides_environment(self, env: dict[str, str], tmp_path: Path) -> None:
        other = tmp_path / "other-dev-data"
        other.mkdir()

        result = _run(env, str(other))

        assert result.returncode == 0, result.stderr
        assert f"NOTE_MCP_DATA_DIR={other}" in Path(env["FAKE_RECORD"]).read_text()

    def test_writes_timestamped_log(self, env: dict[str, str]) -> None:
        _run(env)

        logs = list((Path(env["NOTE_MCP_DATA_DIR"]) / "e2e-logs").glob("e2e-*.log"))
        assert len(logs) == 1
        assert "fake pytest output" in logs[0].read_text()

    def test_exit_code_of_pytest_is_returned(self, env: dict[str, str]) -> None:
        env["FAKE_PYTEST_EXIT"] = "3"

        result = _run(env)

        assert result.returncode == 3

    def test_no_e2e_collected_is_not_success(self, env: dict[str, str]) -> None:
        env["FAKE_PYTEST_EXIT"] = str(int(pytest.ExitCode.NO_TESTS_COLLECTED))

        result = _run(env)

        assert result.returncode == pytest.ExitCode.NO_TESTS_COLLECTED
