"""Unit tests cannot reach the network through the HTTP client that src uses."""

import ast
from pathlib import Path

import httpx2
import pytest

# If the block is missing, the request fails with ConnectError instead of reaching a real host
UNREACHABLE_URL = "http://127.0.0.1:9/"

TESTS_DIR = Path(__file__).resolve().parents[1]
E2E_DIR = TESTS_DIR / "e2e"


async def test_httpx2_async_client_send_is_blocked() -> None:
    async with httpx2.AsyncClient() as client:
        with pytest.raises(RuntimeError, match="must not use the real network"):
            await client.get(UNREACHABLE_URL)


def test_httpx2_client_send_is_blocked() -> None:
    with httpx2.Client() as client, pytest.raises(RuntimeError, match="must not use the real network"):
        client.get(UNREACHABLE_URL)


def _conftest_imports_block(conftest: Path) -> bool:
    tree = ast.parse(conftest.read_text(encoding="utf-8"))
    return any(
        isinstance(node, ast.ImportFrom)
        and node.module == "tests.isolation"
        and any(alias.name == "_isolate_external_access" for alias in node.names)
        for node in ast.walk(tree)
    )


def _is_isolated(test_file: Path) -> bool:
    directory = test_file.parent
    while directory != TESTS_DIR:
        conftest = directory / "conftest.py"
        if conftest.exists() and _conftest_imports_block(conftest):
            return True
        directory = directory.parent
    return False


def test_every_test_file_outside_e2e_is_isolated() -> None:
    test_files = [path for path in TESTS_DIR.rglob("test_*.py") if E2E_DIR not in path.parents]
    assert test_files

    unisolated = sorted(str(path.relative_to(TESTS_DIR)) for path in test_files if not _is_isolated(path))

    assert unisolated == []


def test_tests_root_conftest_does_not_import_block() -> None:
    # Importing tests/isolation.py rewrites NOTE_MCP_DATA_DIR for the whole pytest run,
    # so a block in the root conftest would break the e2e environment in the same run
    assert not _conftest_imports_block(TESTS_DIR / "conftest.py")
