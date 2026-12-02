"""Articles are converted and saved whatever module of note_mcp is imported first (Issue #451).

Each check runs in a child process (tests/integration/conversion_child.py),
because the modules are already imported in this one.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from fastmcp import Client
from fastmcp.client.transports import StdioTransport

from tests.integration.conversion_child import IMPORT_MODE, MARKDOWN_BODY, NUMERIC_ID, SERVE_MODE, TITLE

REPO_ROOT = Path(__file__).resolve().parents[2]
SRC = REPO_ROOT / "src"
CHILD_MODULE = "tests.integration.conversion_child"
CHILD_TIMEOUT_SEC = 60.0
CONVERTED = "<strong>bold</strong>"


def _module_name(path: Path) -> str:
    parts = path.relative_to(SRC).with_suffix("").parts
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


# From the files, not pkgutil.walk_packages, which imports the packages
ALL_MODULES = sorted(_module_name(path) for path in (SRC / "note_mcp").rglob("*.py"))


def _sent_bodies(sent: Path) -> list[str]:
    return [json.loads(line) for line in sent.read_text(encoding="utf-8").splitlines()]


@pytest.mark.parametrize("first_module", ALL_MODULES)
def test_create_and_update_convert_whatever_is_imported_first(first_module: str, tmp_path: Path) -> None:
    sent = tmp_path / "sent"

    completed = subprocess.run(
        [sys.executable, "-m", CHILD_MODULE, str(sent), IMPORT_MODE, first_module],
        cwd=REPO_ROOT,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=CHILD_TIMEOUT_SEC,
        check=False,
    )

    assert completed.returncode == 0, completed.stderr
    created, updated = _sent_bodies(sent)
    assert CONVERTED in created
    assert CONVERTED in updated


@pytest.mark.parametrize(
    ("tool", "arguments"),
    [
        pytest.param("note_create_draft", {}, id="create"),
        pytest.param("note_update_article", {"article_id": NUMERIC_ID}, id="update"),
    ],
)
async def test_server_started_with_python_m_converts(tool: str, arguments: dict[str, str], tmp_path: Path) -> None:
    sent = tmp_path / "sent"
    transport = StdioTransport(
        command=sys.executable,
        args=["-m", CHILD_MODULE, str(sent), SERVE_MODE],
        env={**os.environ, "FASTMCP_SHOW_SERVER_BANNER": "false"},
        cwd=str(REPO_ROOT),
    )

    async with Client(transport) as client:
        await client.call_tool(tool, {"title": TITLE, "body": MARKDOWN_BODY, **arguments})

    (body,) = _sent_bodies(sent)
    assert CONVERTED in body
