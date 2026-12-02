"""The version is the one in pyproject.toml wherever it is shown (Issue #464).

The server runs in a child process (tests/integration/investigator_flag_server.py)
that blocks the network, the keyring and Playwright; no tool is called.
"""

from __future__ import annotations

import os
import sys
import tomllib
from pathlib import Path

import pytest
from fastmcp import Client
from fastmcp.client.transports import StdioTransport

import note_mcp
from tests.integration.investigator_flag_server import NO_FILE_SESSION_MODE

REPO_ROOT = Path(__file__).resolve().parents[2]
CHILD_MODULE = "tests.integration.investigator_flag_server"
# An editable install keeps the version it was installed with
STALE_INSTALL_HINT = "differs from pyproject.toml; if the version there was just changed, run `uv sync` and try again"


@pytest.fixture
def pyproject_version() -> str:
    with (REPO_ROOT / "pyproject.toml").open("rb") as file:
        version = tomllib.load(file)["project"]["version"]
    assert isinstance(version, str)
    return version


def test_package_version_is_the_one_in_pyproject(pyproject_version: str) -> None:
    assert note_mcp.__version__ == pyproject_version, f"note_mcp.__version__ {STALE_INSTALL_HINT}"


async def test_initialize_answers_the_version_in_pyproject(pyproject_version: str) -> None:
    transport = StdioTransport(
        command=sys.executable,
        args=["-m", CHILD_MODULE, NO_FILE_SESSION_MODE],
        env={**os.environ, "FASTMCP_SHOW_SERVER_BANNER": "false"},
        cwd=str(REPO_ROOT),
    )

    # The default mode connects with server/discover and sends no initialize
    async with Client(transport, mode="legacy") as client:
        initialize_result = client.initialize_result

    assert initialize_result is not None
    assert initialize_result.server_info.version == pyproject_version, f"serverInfo.version {STALE_INSTALL_HINT}"
